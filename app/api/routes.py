"""FastAPI routes for the RAG chatbot API."""

import json
import logging
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse

from app.api.rate_limit import limiter
from app.config import settings
from app.models.chat import (
    ChatRequest,
    IngestResponse,
    KnowledgeBaseResponse,
    SourceSummary,
)
from app.models.skill import (
    SkillCreate,
    SkillDetail,
    SkillListResponse,
)
from app.services.rag_service import (
    answer_question_stream,
    ingest_single_file,
    knowledge_base_summary,
)
from app.services.skill_service import get_skill, list_skills, save_skill

logger = logging.getLogger(__name__)

router = APIRouter()


def verify_api_key(x_api_key: str = Header(default=None)) -> bool:
    """Verify the API key header against the configured RAG_API_KEY."""
    api_key = settings.rag_api_key
    if not api_key:
        return True
    if x_api_key == api_key:
        return True
    raise HTTPException(status_code=401, detail="Unauthorized")


@router.post(
    "/chat",
    summary="Chat with the RAG-powered assistant (streaming)",
    dependencies=[Depends(verify_api_key)],
    tags=["chat"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def chat(request: Request, body: ChatRequest) -> StreamingResponse:
    """Handle a user query and stream the generated answer as NDJSON events.

    The service retrieves relevant context from the ChromaDB vector store,
    injects it into the prompt, and streams tokens via the local LLM. The first
    event carries the source documents (known before generation), followed by one
    event per token, then a terminal ``done`` event. Guardrail blocks and stream
    errors are surfaced in-band as ``blocked``/``error`` events rather than HTTP
    500s, since the 200 response has already begun streaming.
    """
    return StreamingResponse(
        _stream_response(body.message),
        media_type="application/x-ndjson",
    )


async def _stream_response(query: str) -> AsyncIterator[str]:
    """Yield NDJSON event lines (one JSON object per line) for a query."""
    try:
        async for event in answer_question_stream(query):
            line = json.dumps(event, ensure_ascii=False)
            logger.debug("Stream event: %s", line)
            yield f"{line}\n"
    except Exception:
        # The 200 response has started, so report the failure in-band instead of
        # raising (which would surface as a 500 / truncated stream).
        logger.error("Error streaming query", exc_info=True)
        yield (
            json.dumps(
                {"type": "error", "message": "An internal error occurred."},
                ensure_ascii=False,
            )
            + "\n"
        )
        yield json.dumps({"type": "done"}, ensure_ascii=False) + "\n"


@router.post(
    "/ingest",
    response_model=IngestResponse,
    summary="Ingest an uploaded document (PDF or Markdown) into the knowledge base",
    dependencies=[Depends(verify_api_key)],
    tags=["ingest"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def ingest(request: Request, file: UploadFile = File(...)) -> IngestResponse:
    """Receive an uploaded document, store it in the data directory, and ingest only it.

    The file is validated for extension, its name is sanitized to block path
    traversal, and it is written into the configured ``data_directory``. Only the
    uploaded file is ingested, and re-uploading the same file replaces its
    previous chunks instead of duplicating them.
    """
    allowed_extensions = {".pdf", ".md"}
    filename = Path(file.filename or "").name
    if not filename:
        raise HTTPException(status_code=400, detail="Uploaded file has no name.")

    if Path(filename).suffix.lower() not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail="Only .pdf and .md files are supported.",
        )

    data_dir = Path(settings.data_directory).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    destination = (data_dir / filename).resolve()

    # Re-verify the resolved destination is still inside the data directory.
    if not str(destination).startswith(str(data_dir) + os.sep):
        raise HTTPException(status_code=400, detail="Invalid file path.")

    destination.write_bytes(await file.read())

    try:
        result: dict[str, Any] = ingest_single_file(destination)
    except ValueError as exc:
        logger.warning("Unsupported file during ingestion: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.error("Error during ingestion", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred.")

    return IngestResponse(
        status=result["status"],
        documents_loaded=int(result.get("documents_loaded", 0)),
        chunks_created=int(result.get("chunks_created", 0)),
        message=str(result.get("message", "")),
    )


@router.get(
    "/knowledge-base",
    response_model=KnowledgeBaseResponse,
    summary="Inspect what is stored in the knowledge base",
    dependencies=[Depends(verify_api_key)],
    tags=["ingest"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def knowledge_base(request: Request) -> KnowledgeBaseResponse:
    """Return the total chunk count and a per-source (file) breakdown."""
    summary = knowledge_base_summary()
    sources = [
        SourceSummary(source=src["source"], chunks=int(src["chunks"]))
        for src in summary.get("sources", [])
    ]
    return KnowledgeBaseResponse(
        total_chunks=int(summary.get("total_chunks", 0)),
        source_count=int(summary.get("source_count", 0)),
        sources=sources,
    )


@router.post(
    "/skills",
    response_model=SkillDetail,
    status_code=201,
    summary="Save an Agent Skill (stored as SKILL.md under the skills directory)",
    dependencies=[Depends(verify_api_key)],
    tags=["skills"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def create_skill(request: Request, payload: SkillCreate) -> SkillDetail:
    """Validate the payload and persist the skill as ``<name>/SKILL.md``.

    The skill name must follow the Agent Skills spec (1-64 lowercase alnum +
    single hyphens). An existing skill with the same name is overwritten.
    """
    try:
        return save_skill(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.error("Error saving skill", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred.")


@router.get(
    "/skills",
    response_model=SkillListResponse,
    summary="List all saved Agent Skills",
    dependencies=[Depends(verify_api_key)],
    tags=["skills"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def list_skills_route(request: Request) -> SkillListResponse:
    """Return the metadata (name + description) of every saved skill."""
    return list_skills()


@router.get(
    "/skills/{name}",
    response_model=SkillDetail,
    summary="Get a saved Agent Skill by name (frontmatter + body)",
    dependencies=[Depends(verify_api_key)],
    tags=["skills"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def get_skill_route(request: Request, name: str) -> SkillDetail:
    """Return the full detail of a saved skill, or 404 if it does not exist."""
    skill = get_skill(name)
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found.")
    return skill
