"""Services layer: orchestrates RAG pipeline and LLM chain to answer user queries."""

import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from langchain_core.documents import Document

from app.rag.chain import create_chat_chain
from app.rag.pipeline import (
    chunk_documents,
    get_vector_store,
    ingest_file,
    list_knowledge_base,
    load_documents,
    persist_vector_store,
    search_vector_store,
)
from app.services.guardrail_service import check_input, check_output

logger = logging.getLogger(__name__)


def ingest_documents(
    data_dir: str = "data",
) -> dict[str, str | int]:
    """Ingest documents from the data directory into the vector store.

    Returns metadata about the ingestion process.
    """
    docs = load_documents(data_dir)
    if not docs:
        return {"status": "error", "message": "No documents found to ingest"}

    chunks = chunk_documents(docs)
    persist_vector_store(chunks)

    logger.info("Ingestion complete: %d chunks from %d documents", len(chunks), len(docs))
    return {
        "status": "success",
        "documents_loaded": len(docs),
        "chunks_created": len(chunks),
    }


def ingest_single_file(path: Path, space_id: int) -> dict[str, str | int]:
    """Ingest a single uploaded file idempotently.

    Re-ingesting the same file replaces its previous chunks instead of
    duplicating them, so the knowledge base reflects the latest version.
    """
    return ingest_file(path, space_id)


def knowledge_base_summary(space_id: int | None = None) -> dict[str, Any]:
    """Return a summary of what is stored in the vector database.

    When ``space_id`` is given, only that space's chunks are summarized.
    """
    return list_knowledge_base(space_id)


def answer_question(
    query: str,
    k: int = 4,
    space_id: int | None = None,
) -> dict[str, Any]:
    """Answer a question using the RAG pipeline.

    Returns a dict with 'answer' and 'sources'.
    """
    input_guard = check_input(query)
    if not input_guard.allowed:
        logger.warning("Input blocked by guardrail for query: %s", query[:80])
        return {"answer": input_guard.message, "sources": []}

    # check_input may return a PII-masked copy of the query; use that for
    # retrieval and generation so PII does not leak downstream.
    query = input_guard.message

    try:
        vector_store = get_vector_store()
    except Exception as exc:  # noqa: BLE001 - surface a generic safe message
        logger.error("Failed to load vector store: %s", exc, exc_info=True)
        return {"answer": _store_error_message(exc), "sources": []}

    # Search for relevant documents (scores are attached to metadata)
    docs = search_vector_store(vector_store, query, k=k, filter=_space_filter(space_id))
    sources = _format_sources(docs)
    context = _build_context(docs)

    # Generate response using the RAG chain with the retrieved context injected
    chat_chain = create_chat_chain()
    result = chat_chain.invoke({"input": query, "context": context})
    answer = _extract_answer(result)

    output_guard = check_output(query, answer)
    if not output_guard.allowed:
        logger.warning("Output blocked by guardrail for query: %s", query[:80])
        return {"answer": output_guard.message, "sources": []}

    # check_output may return a PII-masked copy of the answer; use that.
    return {
        "answer": output_guard.message,
        "sources": sources,
    }


async def answer_question_stream(
    query: str,
    k: int = 4,
    space_id: int | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Stream a RAG answer as NDJSON event dicts.

    Yields a "sources" event first (known before generation), then one "token"
    event per LLM chunk, then a terminal "done" event. An output/input guardrail
    that blocks emits a "blocked" event whose message overwrites the streamed
    content. A stream failure emits an "error" event (streaming has no HTTP 500
    after 200). The input guardrail runs (full) before any token is emitted; the
    output guardrail runs on the fully accumulated answer and, when it blocks,
    replaces the already-streamed text with the safe message.
    """
    input_guard = check_input(query)
    if not input_guard.allowed:
        logger.warning("Input blocked by guardrail for query: %s", query[:80])
        yield {"type": "blocked", "message": input_guard.message}
        yield {"type": "done"}
        return

    # check_input may return a PII-masked copy of the query; use it downstream.
    query = input_guard.message

    try:
        vector_store = get_vector_store()
    except Exception as exc:  # noqa: BLE001 - surface a generic safe message
        logger.error("Failed to load vector store: %s", exc, exc_info=True)
        yield {"type": "error", "message": _store_error_message(exc)}
        yield {"type": "done"}
        return

    docs = search_vector_store(vector_store, query, k=k, filter=_space_filter(space_id))
    sources = _format_sources(docs)
    context = _build_context(docs)

    yield {"type": "sources", "sources": sources}

    chat_chain = create_chat_chain()
    answer_parts: list[str] = []
    try:
        async for chunk in chat_chain.astream({"input": query, "context": context}):
            token = _extract_chunk(chunk)
            if not token:
                continue
            answer_parts.append(token)
            yield {"type": "token", "content": token}
    except Exception as exc:  # noqa: BLE001 - report in-band, never raw
        logger.error("Stream generation failed: %s", exc, exc_info=True)
        yield {
            "type": "error",
            "message": "Sorry, something went wrong while generating the answer.",
        }
        yield {"type": "done"}
        return

    answer = "".join(answer_parts)
    output_guard = check_output(query, answer)
    if not output_guard.allowed:
        logger.warning("Output blocked by guardrail for query: %s", query[:80])
        yield {"type": "blocked", "message": output_guard.message}
    else:
        # check_output may return a PII-masked copy of the answer; surface it so
        # the client's final display matches the guarded text.
        if output_guard.message != answer:
            yield {"type": "replace", "message": output_guard.message}

    yield {"type": "done"}


def _space_filter(
    space_id: int | None,
) -> dict[str, Any] | None:
    """Build a ChromaDB where-filter scoping retrieval to a single space.

    ChromaDB 1.5.x only supports exact-match where-filters, so the scalar
    ``space_id`` metadata (stamped as a string on every chunk) is matched
    directly. Returns ``None`` to leave retrieval unscoped.
    """
    if space_id is None:
        return None
    return {"space_id": str(space_id)}


def _extract_chunk(chunk: Any) -> str:
    """Return the raw text of a single streamed chunk, or "" if none."""
    if isinstance(chunk, str):
        return chunk
    content = getattr(chunk, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        ]
        return "".join(parts)
    return ""


def _extract_answer(result: Any) -> str:
    """Extract the answer string from a chain result."""
    if isinstance(result, str):
        return result.strip() or "No answer generated."
    if hasattr(result, "content"):
        content = result.content
        if isinstance(content, str) and content.strip():
            return content.strip()
    return "No answer generated."


def _store_error_message(exc: Exception) -> str:
    """Map a vector-store load failure to a safe, user-facing message."""
    if isinstance(exc, FileNotFoundError):
        return (
            "I'm sorry, I could not load the knowledge base. "
            "Please ensure documents have been ingested."
        )
    if isinstance(exc, ValueError):
        return (
            "I'm sorry, the knowledge base configuration is invalid. "
            "Please check the application settings."
        )
    return "I'm sorry, an unexpected error occurred while loading the knowledge base."


def _build_context(docs: list[Document]) -> str:
    """Build a delimited context string for prompt injection."""
    parts: list[str] = []
    for i, doc in enumerate(docs, 1):
        parts.append(
            f'<document index="{i}">\n'
            f"<source>{doc.metadata.get('source', 'unknown')}</source>\n"
            f"<content>{doc.page_content}</content>\n"
            f"</document>"
        )
    return "\n\n".join(parts)


def _format_sources(
    docs: list[Document],
) -> list[dict[str, object]]:
    """Format retrieved documents into source references."""
    sources = []
    for doc in docs:
        source_name = doc.metadata.get("source", "unknown")
        content = doc.page_content[:500]
        sources.append(
            {
                "content": content,
                "source": source_name,
                "score": float(doc.metadata.get("score", 0.0)),
                "page": doc.metadata.get("page"),
            }
        )
    return sources
