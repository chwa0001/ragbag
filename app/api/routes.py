"""FastAPI routes for the RAG chatbot API."""

import asyncio
import contextlib
import hashlib
import json
import logging
import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.rate_limit import limiter
from app.config import settings
from app.db.models import Document
from app.db.session import get_session
from app.models.chat import (
    ChatMessage,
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
from app.models.space import (
    SpaceCreate,
    SpaceDetail,
    SpaceListResponse,
)
from app.services.rag_service import (
    answer_question_stream,
    ingest_single_file,
    knowledge_base_summary,
)
from app.services.skill_service import get_skill, list_skills, save_skill
from app.services.space_service import (
    create_space,
    delete_space,
    get_space,
    list_spaces,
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
    summary="Chat with the RAG-powered assistant (streaming)",
    dependencies=[Depends(verify_api_key)],
    tags=["chat"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def chat(
    request: Request,
    body: ChatRequest,
    space_id: int = Query(..., gt=0),
) -> StreamingResponse:
    """Handle a user query and stream the generated answer as NDJSON events.

    The service retrieves relevant context from the ChromaDB vector store,
    injects it into the prompt, and streams tokens via the local LLM. The first
    event carries the source documents (known before generation), followed by one
    event per token, then a terminal ``done`` event. Guardrail blocks and stream
    errors are surfaced in-band as ``blocked``/``error`` events rather than HTTP
    500s, since the 200 response has already begun streaming.
    """
    return StreamingResponse(
           _iter_with_disconnect(
               request,
               lambda: _stream_response(body.message, space_id, body.history),
           ),
         media_type="application/x-ndjson",
        )


async def _stream_response(
    query: str,
    space_id: int,
    history: list[ChatMessage] | None = None,
) -> AsyncIterator[str]:
    """Yield NDJSON event lines (one JSON object per line) for a query."""
    try:
        async for event in answer_question_stream(
            query, space_id=space_id, history=history
        ):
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


async def _iter_with_disconnect(
    request: Request,
    factory: Callable[[], AsyncIterator[Any]],
) -> AsyncIterator[Any]:
    """Wrap an upstream async iterator so a client disconnect cancels generation.

    Starlette's ``StreamingResponse`` does not cancel the underlying generator when
    the client hangs up, so a long model call keeps running (and keeping "thinking"
    tokens) after the user stops. This runs a disconnect watchdog concurrently with
    pulling each chunk: the moment ``request.is_disconnected()`` returns true, the
    in-flight pull is cancelled and the upstream generator is ``aclose``d, which
    tears down the LLM call.
    """
    upstream = factory()
    puller = upstream.__aiter__()
    try:
        while True:
            pending = asyncio.ensure_future(puller.__anext__())
            while not pending.done():
                if await request.is_disconnected():
                    pending.cancel()
                    with contextlib.suppress(Exception, asyncio.CancelledError):
                        await pending
                    return
                await asyncio.sleep(0.05)
            try:
                value = pending.result()
            except StopAsyncIteration:
                return
            yield value
    finally:
        aclose = getattr(upstream, "aclose", None)
        if aclose is not None:
            with contextlib.suppress(Exception, asyncio.CancelledError):
                await aclose()


@router.post(
    "/ingest",
    response_model=IngestResponse,
    summary="Ingest an uploaded document (PDF or Markdown) into the knowledge base",
    dependencies=[Depends(verify_api_key)],
    tags=["ingest"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def ingest(
    request: Request,
    file: UploadFile = File(...),
    space_id: int = Form(...),
    session: AsyncSession = Depends(get_session),
) -> IngestResponse:
    """Receive an uploaded document, store it in the data directory, and ingest only it.

    The file is validated for extension, its name is sanitized to block path
    traversal, and it is written into the configured ``data_directory``. Only the
    uploaded file is ingested, and re-uploading the same file replaces its
    previous chunks instead of duplicating them. ``space_id`` scopes the
    ingested ChromaDB ``source`` as ``sp_<space_id>/<filename>``.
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

    space = await get_space(space_id, session)
    if space is None or space.is_deleted:
        raise HTTPException(status_code=404, detail="Space not found.")

    space_documents_dir = (
        Path(settings.data_directory).resolve() / "spaces" / str(space_id) / "documents"
    )
    space_documents_dir.mkdir(parents=True, exist_ok=True)
    destination = (space_documents_dir / filename).resolve()

    # Re-verify the resolved destination is still inside the space documents dir.
    if not str(destination).startswith(str(space_documents_dir) + os.sep):
        raise HTTPException(status_code=400, detail="Invalid file path.")

    contents = await file.read()
    destination.write_bytes(contents)

    try:
        result: dict[str, Any] = ingest_single_file(destination, space_id)
    except ValueError as exc:
        logger.warning("Unsupported file during ingestion: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.error("Error during ingestion", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred.")

    if result["status"] == "success":
        session.add(
            Document(
                space_id=space_id,
                filename=filename,
                file_path=str(destination),
                size_bytes=len(contents),
                mime_type=file.content_type,
                content_hash=hashlib.sha256(contents).hexdigest(),
                chroma_source=f"sp_{space_id}/{filename}",
            )
        )
        await session.flush()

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
async def knowledge_base(
    request: Request,
    space_id: int = Query(..., gt=0),
) -> KnowledgeBaseResponse:
    """Return the total chunk count and a per-source (file) breakdown."""
    summary = knowledge_base_summary(space_id=space_id)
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
async def create_skill(
    request: Request,
    payload: SkillCreate,
    space_id: int = Query(..., gt=0),
    session: AsyncSession = Depends(get_session),
) -> SkillDetail:
    """Validate the payload and persist the skill as ``<name>/SKILL.md`` in a space.

    The skill name must follow the Agent Skills spec (1-64 lowercase alnum +
    single hyphens). ``space_id`` scopes the skill to a space; an existing skill
    with the same name in that space is overwritten (a new version row + audit
    entry is recorded).
    """
    try:
        return await save_skill(space_id, payload, session)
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
async def list_skills_route(
    request: Request,
    space_id: int = Query(..., gt=0),
    session: AsyncSession = Depends(get_session),
) -> SkillListResponse:
    """Return the metadata (name + description) of every skill in a space."""
    return await list_skills(space_id, session)


@router.get(
    "/skills/{name}",
    response_model=SkillDetail,
    summary="Get a saved Agent Skill by name (frontmatter + body)",
    dependencies=[Depends(verify_api_key)],
    tags=["skills"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def get_skill_route(
    request: Request,
    name: str,
    space_id: int = Query(..., gt=0),
    session: AsyncSession = Depends(get_session),
) -> SkillDetail:
    """Return the full detail of a saved skill, or 404 if it does not exist."""
    skill = await get_skill(space_id, name, session)
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found.")
    return skill


@router.post(
    "/spaces",
    response_model=SpaceDetail,
    status_code=201,
    summary="Create a new space (tenant) for documents and skills",
    dependencies=[Depends(verify_api_key)],
    tags=["spaces"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def create_space_route(
    request: Request,
    payload: SpaceCreate,
    session: AsyncSession = Depends(get_session),
) -> SpaceDetail:
    """Create a new space and record a ``create`` audit transaction.

    Raises 400 if the name is blank, out of range, or already in use.
    """
    try:
        return await create_space(payload, session)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.error("Error creating space", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred.")


@router.get(
    "/spaces",
    response_model=SpaceListResponse,
    summary="List all non-deleted spaces",
    dependencies=[Depends(verify_api_key)],
    tags=["spaces"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def list_spaces_route(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> SpaceListResponse:
    """Return the metadata of every non-deleted space, ordered by id."""
    spaces = await list_spaces(session)
    return SpaceListResponse(total=len(spaces), spaces=spaces)


@router.get(
    "/spaces/{space_id}",
    response_model=SpaceDetail,
    summary="Get a single space by id",
    dependencies=[Depends(verify_api_key)],
    tags=["spaces"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def get_space_route(
    request: Request,
    space_id: int,
    session: AsyncSession = Depends(get_session),
) -> SpaceDetail:
    """Return a single space, or 404 if it does not exist or is deleted."""
    space = await get_space(space_id, session)
    if space is None or space.is_deleted:
        raise HTTPException(status_code=404, detail="Space not found.")
    return SpaceDetail(
        id=space.id,
        name=space.name,
        description=space.description,
        created_at=space.created_at,
        updated_at=space.updated_at,
    )


@router.delete(
    "/spaces/{space_id}",
    status_code=204,
    summary="Hard-delete a space (files + ChromaDB chunks; audit log kept)",
    dependencies=[Depends(verify_api_key)],
    tags=["spaces"],
)
@limiter.limit(lambda: f"{settings.rate_limit_per_minute}/minute")
async def delete_space_route(
    request: Request,
    space_id: int,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Hard-delete a space: files, ChromaDB chunks, and child rows; keep the
    ``transactions`` audit log. Raises 404 if the space is unknown or deleted.
    """
    try:
        await delete_space(space_id, session)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception:
        logger.error("Error deleting space %s", space_id, exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred.")
