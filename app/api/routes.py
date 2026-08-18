"""FastAPI routes for the RAG chatbot API."""

import logging
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, UploadFile

from app.api.rate_limit import limiter
from app.config import settings
from app.models.chat import (
    ChatRequest,
    ChatResponse,
    IngestResponse,
    KnowledgeBaseResponse,
    SourceDoc,
    SourceSummary,
)
from app.services.rag_service import (
    answer_question,
    ingest_single_file,
    knowledge_base_summary,
)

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
    response_model=ChatResponse,
    summary="Chat with the RAG-powered assistant",
    dependencies=[Depends(verify_api_key)],
    tags=["chat"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def chat(request: Request, body: ChatRequest) -> ChatResponse:
    """Handle a user query and return the generated answer with source documents.

    The service retrieves relevant context from the ChromaDB vector store,
    injects it into the prompt, and generates a response via the local LLM.
    """
    try:
        result: dict[str, Any] = answer_question(body.message)
        sources: list[SourceDoc] = [
            SourceDoc(
                content=src["content"],
                source=src["source"],
                score=src["score"],
                page=src.get("page"),
             )
            for src in result.get("sources", [])
        ]
        return ChatResponse(
            answer=str(result["answer"]),
            sources=sources,
        )
    except Exception:
        logger.error("Error processing query", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred.")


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
