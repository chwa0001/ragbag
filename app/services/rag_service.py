"""Service layer: a Deep Agents agent (via ``create_deep_agent``) the model drives.

The agent answers using its own general knowledge by default. RAG is a tool
(``search_knowledge_base``) that retrieves passages from the user's uploaded
documents and emits a ``sources`` stream event with what it found.

Skills are loaded natively (no custom ``load_skill`` tool): the space's saved
skills on disk are exposed through Deep Agents' ``SkillsMiddleware`` and read on
demand via the agent's built-in read-only file tools.

RAG remains a tool (not a forced pre-step): the model decides when retrieval is
needed.
"""

import asyncio
import hashlib
import logging
import os
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, cast

from langchain_core.documents import Document
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.tools import StructuredTool
from langgraph.config import get_stream_writer
from sqlalchemy import select

from app.config import settings
from app.db.models import Document as DbDocument
from app.db.models import Transaction, TransactionChange
from app.db.session import get_session_factory
from app.models.chat import ChatMessage
from app.rag.chain import create_assistant
from app.rag.pipeline import (
    chunk_documents,
    get_vector_store,
    ingest_file,
    list_knowledge_base,
    load_documents,
    persist_vector_store,
    search_vector_store,
)
from app.services.calculation_service import evaluate_expression
from app.services.firecrawl_service import (
    HitList,
    get_markdown_text,
    get_title,
    get_url,
    search,
)
from app.services.guardrail_service import check_input, check_output
from app.services.skill_service import space_skills_dir

logger = logging.getLogger(__name__)

_TOOL_RAG = "search_knowledge_base"
_TOOL_CALCULATE = "calculate"
_TOOL_SEARCH_WEB = "search_web"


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
    history: list[ChatMessage] | None = None,
) -> dict[str, Any]:
    """Answer a question with the agent (blocking).

    The agent answers directly by default and only invokes its tools
    (``search_knowledge_base`` / the read-only skill file tools) when a question
    needs them. Returns a dict with ``answer`` and ``sources`` (sources is empty
    unless the RAG tool was used). ``history`` supplies prior conversation turns
    as context.
    """
    return asyncio.run(aggregate_stream(query, k=k, space_id=space_id, history=history))


async def aggregate_stream(
    query: str,
    k: int = 4,
    space_id: int | None = None,
    history: list[ChatMessage] | None = None,
) -> dict[str, Any]:
    """Run the streaming answer and fold its events into a final result dict."""
    parts: list[str] = []
    sources: list[dict[str, object]] = []
    async for event in answer_question_stream(
        query, k=k, space_id=space_id, history=history
    ):
        etype = event["type"]
        if etype == "token":
            parts.append(event["content"])
        elif etype == "sources":
            sources = list(event["sources"])
        elif etype in ("blocked", "replace", "error"):
            parts = [event["message"]]
    return {"answer": "".join(parts).strip(), "sources": sources}


async def answer_question_stream(
    query: str,
    k: int = 4,
    space_id: int | None = None,
    history: list[ChatMessage] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Stream an agent answer as NDJSON event dicts.

    The agent answers directly by default and invokes its tools only when a
    question needs them: ``search_knowledge_base`` (RAG) for document content and
    the read-only skill file tools for a configured skill's full instructions.
    ``history`` supplies prior conversation turns (excludes the current query) as
    context so the agent is aware of the conversation.
    Events (in order, as they occur):

     * ``sources`` - emitted in-band by the RAG tool (the retrieved docs).
     * ``thinking`` - one event per chunk of the model's reasoning (if the model
                     supports thinking; only emitted when reasoning is enabled).
     * ``token``     - one event per LLM chunk of the final answer.
     * ``blocked`` - input or output guardrail block.
     * ``replace`` - output was PII-masked by the output guardrail.
     * ``error``     - a stream-level failure (vector store, model, etc.).
     * ``done``      - terminal; always last.

    Invariants preserved from the original implementation:
    - Input guardrail runs before any token is emitted.
    - Output guardrail runs on the accumulated answer, after all tokens.
    - ``space_id`` scopes both the RAG retrieval and the loaded skills."""
    # ---- input guardrail (unchanged) ----
    input_guard = check_input(query)
    if not input_guard.allowed:
        logger.warning("Input blocked by guardrail for query: %s", query[:80])
        yield {"type": "blocked", "message": input_guard.message}
        yield {"type": "done"}
        return

    # check_input may return a PII-masked copy of the query; use it downstream.
    query = input_guard.message

          # ---- assemble the agent's tools (RAG + calculate + search_web) ----
    tools = [_make_rag_tool(space_id=space_id, k=k)]
    if settings.calculate_enabled:
        tools.append(_make_calculate_tool())
    if settings.firecrawl_enabled:
        tools.append(_make_search_web_tool(space_id=space_id))
    skills_dir = space_skills_dir(space_id) if space_id is not None else None

    try:
        agent = create_assistant(tools=tools, skills_dir=skills_dir)
    except Exception as exc:  # noqa: BLE001 - surface a generic safe message
        logger.error("Failed to create agent: %s", exc, exc_info=True)
        yield {
            "type": "error",
            "message": "Sorry, something went wrong while setting up the assistant.",
        }
        yield {"type": "done"}
        return

     # ---- run the agent, streaming messages (tokens) and custom (tool) events ----
    answer_parts: list[str] = []
    conversation = _build_conversation_messages(history, query)
    try:
        async for chunk in agent.astream(
            {"messages": conversation},
            stream_mode=["messages", "custom"],
            version="v2",
        ):
            etype = chunk.get("type")

            # In-band data a tool emitted (e.g. RAG `sources`).
            if etype == "custom":
                data = chunk.get("data")
                if isinstance(data, dict) and "type" in data:
                    yield data
                continue

            if etype != "messages":
                continue

            data = chunk.get("data")
            if not isinstance(data, tuple) or len(data) != 2:
                continue
            token, metadata = data
            node = (metadata or {}).get("langgraph_node", "")

            # Only the model node emits the answer tokens; the tools node emits
            # ToolMessages (already consumed by the loop) and must not leak.
            if node == "tools":
                continue

            thinking = _extract_thinking(token)
            if thinking:
                yield {"type": "thinking", "content": thinking}

            text = _extract_text(token)
            if text:
                answer_parts.append(text)
                yield {"type": "token", "content": text}
    except Exception as exc:  # noqa: BLE001 - report in-band, never raw
        logger.error("Stream generation failed: %s", exc, exc_info=True)
        yield {
            "type": "error",
            "message": "Sorry, something went wrong while generating the answer.",
        }
        yield {"type": "done"}
        return

    # ---- output guardrail (unchanged) ----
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


# ---------------------------------------------------------------------------
# Tool builders
# ---------------------------------------------------------------------------


def _make_rag_tool(space_id: int | None, k: int) -> Any:
    """Build a space-scoped ``search_knowledge_base`` RAG tool.

    The tool returns the retrieved context (fed to the model as a ToolMessage)
    and, in-band, emits a ``sources`` stream event with the matched documents so
    the client can show citations while the model continues.
    """

    def _func(query: str, k: int = 4) -> str:
        logger.info("RAG Tool is called with query: %s", query)
        docs = _run_rag_retrieval(query, k=k, space_id=space_id)
        sources = _format_sources(docs)
        # Emit the sources in-band via the agent's custom stream channel.
        get_stream_writer()({"type": "sources", "sources": sources})
        return _build_context(docs)

    return StructuredTool.from_function(
        func=_func,
        name=_TOOL_RAG,
        description=(
            "Search the user's knowledge base (uploaded documents) for relevant "
            "passages. Call this only when the question genuinely requires the "
             "user's own documents; do not call it for general knowledge."
          ),
      )


def _make_calculate_tool() -> StructuredTool:
    """Build a ``calculate`` tool that safely evaluates a numeric expression.

    The model supplies a numeric expression string (for example
    ``(3 + 4) * sqrt(9) / 100``); ``evaluate_expression`` evaluates it via the
    sandboxed ``numexpr`` engine and we return a short, model-readable string.
    Errors return a safe message (no traceback) so a malformed expression never
    crashes the agent turn.
    """

    def _func(expression: str) -> str:
        logger.info("Calculate Tool is called with expression: %s",expression)
        result = evaluate_expression(expression)
        if result["status"] == "success":
            return f"{expression} = {result['value']}"
        return f"Could not calculate '{expression}': {result['error']}"

    return StructuredTool.from_function(
        func=_func,
        name=_TOOL_CALCULATE,
        description=(
             "Evaluate a numeric/math expression (addition, multiplication, "
             "powers, square roots, trigonometry, etc.) and return the result. "
             "Call this only for genuine arithmetic/numeric computation; do not "
             "call it for general knowledge."
         ),
     )


def _make_search_web_tool(space_id: int | None) -> StructuredTool:
    """Build a ``search_web`` tool that searches the web via Firecrawl.

    The tool calls the local Firecrawl server (``/v1/search``) for up-to-date
    information, returns a concise, model-readable summary of the top hits (title
    + URL + a content snippet), and - when a ``space_id`` is given - saves the
    top hit's full Markdown page into the space's documents folder and ingests it
    into the vector store so it becomes retrievable by ``search_knowledge_base``
    later. Blocking HTTP/inventory work runs in a thread (``asyncio.to_thread``)
    so the event loop is not stalled during the call.
    """

    async def _func(query: str, limit: int = 5) -> str:
        logger.info("Search Web Tool is called with query: %s", query)
        q = (query or "").strip()
        if not q:
            return "Could not search the web: the query is empty."
        if len(q) > settings.firecrawl_max_query_length:
            return "Could not search the web: the query is too long."

        result = await asyncio.to_thread(search, q, limit)
        if result["status"] != "success":
            return f"Could not search the web: {result.get('error', 'the search failed.')}"

        hits: HitList = cast(HitList, result["hits"])
        if not hits:
            return "The web search returned no results for the query."

         # Build a concise, model-readable summary from the top hits.
        lines: list[str] = []
        for i, hit in enumerate(hits, 1):
            title = get_title(hit) or "Untitled"
            url = get_url(hit)
            snippet = get_markdown_text(hit)[:1000].strip()
            lines.append(
                 f"[{i}] {title}\n"
                 f"URL: {url}\n"
                 f"Content:\n{snippet if snippet else '(no content available)'}"
             )
        summary = "\n\n".join(lines)

         # Persist the top hit's full page into the space KB (best-effort).
        if space_id is not None:
            saved = await _persist_top_hit(hits[0], space_id)
            if saved:
                summary += (
                     f"\n\n(Note: the top result was saved to the knowledge base as "
                     f"'{saved}' so it can be retrieved later.)"
                 )
        return summary

    return StructuredTool.from_function(
        coroutine=_func,
        name=_TOOL_SEARCH_WEB,
        description=(
             "Search the web (via the local Firecrawl service) for current or "
             "external information and, for the top result, save the page into "
             "the knowledge base. Call this only when the answer needs up-to-date "
             "or external information not contained in the user's own documents."
         ),
     )


def _slugify(text: str) -> str:
    """Turn arbitrary text into a filesystem-safe, URL-stable slug.

    Lowercases the text, replaces runs of non-alphanumeric characters with a
    single hyphen, strips leading/trailing hyphens, and caps the length. Any
    path-traversal characters (``/``, ``.``) are removed, and an empty result
    falls back to ``"web"`` so a filename is always produced.
    """
    normalized = re.sub(r"[^a-z0-9]+", "-", text.lower().strip())
    slug = normalized.strip("-")[:60].strip("-")
    return slug or "web"


async def _persist_top_hit(hit: dict[str, object], space_id: int) -> str:
    """Save the top search hit's Markdown into the space KB; return its name.

    Writes the cleaned Markdown to
    ``<DATA_DIRECTORY>/spaces/<space_id>/documents/web-<slug>.md`` (with a
    path-traversal guard mirroring the ``/ingest`` route), ingests it into the
    vector store via ``ingest_file`` (idempotent per source), and records a
    ``Document`` row plus a ``transactions`` audit entry. Returns the saved
    filename, or ``""`` on any failure (the failure is logged, never raised).
     """
    markdown = get_markdown_text(hit)
    if not markdown.strip():
        return ""

    url = get_url(hit)
    title = get_title(hit) or "web"
    filename = f"web-{_slugify(title or url or 'web')}.md"

    space_documents_dir = (
        Path(settings.data_directory).resolve() / "spaces" / str(space_id) / "documents"
      )
    try:
        space_documents_dir.mkdir(parents=True, exist_ok=True)
        destination = (space_documents_dir / filename).resolve()
         # Keep the resolved destination inside the space documents dir.
        if not str(destination).startswith(str(space_documents_dir) + os.sep):
            logger.warning("Refusing to write outside space documents dir: %s", filename)
            return ""
        destination.write_text(markdown, encoding="utf-8")
    except Exception as exc:    # noqa: BLE001 - never leak a raw traceback
        logger.warning("Failed to write saved web doc %s: %s", filename, type(exc).__name__)
        return ""

    try:
        ing = await asyncio.to_thread(ingest_file, destination, space_id)
    except Exception as exc:    # noqa: BLE001 - never leak a raw traceback
        logger.warning("Ingest of saved web doc failed: %s", type(exc).__name__)
        return ""
    if ing.get("status") != "success":
        logger.info("Saved web doc produced no chunks: %s", filename)
        return ""

    try:
        await _record_web_document(space_id, filename, destination, markdown, url, title)
    except Exception as exc:    # noqa: BLE001 - never leak a raw traceback
        logger.warning("Audit/DB record for web doc failed: %s", type(exc).__name__)
    return filename


async def _record_web_document(
    space_id: int,
    filename: str,
    destination: Path,
    markdown: str,
    url: str,
    title: str,
) -> None:
    """Record a saved web document as a ``Document`` row + audit transaction.

    Mirrors the ``/ingest`` route's persistence: a ``Document`` row keyed by
    ``(space_id, filename)`` and an append-only ``transactions`` entry (with
    per-field changes) so the saved web page is tracked and survives in the
    audit log. The session is committed on success and rolled back on error.
     """
    session_factory = get_session_factory()
    session = session_factory()
    try:
        content = markdown.encode("utf-8")
        existing = (
            await session.execute(
                select(DbDocument).where(
                    DbDocument.space_id == space_id,
                    DbDocument.filename == filename,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            doc = DbDocument(
                space_id=space_id,
                filename=filename,
                file_path=str(destination),
                size_bytes=len(content),
                mime_type="text/markdown",
                content_hash=hashlib.sha256(content).hexdigest(),
                chroma_source=f"sp_{space_id}/{filename}",
            )
            session.add(doc)
            await session.flush()    # populate doc.id for the audit transaction
        else:
            doc = existing
            doc.file_path = str(destination)
            doc.size_bytes = len(content)
            doc.mime_type = "text/markdown"
            doc.content_hash = hashlib.sha256(content).hexdigest()
            doc.chroma_source = f"sp_{space_id}/{filename}"
            await session.flush()
        action = "create" if existing is None else "update"
        transaction = Transaction(
            space_id=space_id,
            action=action,
            entity_type="document",
            entity_id=doc.id,
            actor="agent",
         )
        session.add(transaction)
        await session.flush()   # populate transaction.id
        for field, value in (
            ("filename", filename),
            ("title", title),
            ("url", url),
        ):
            session.add(
                TransactionChange(
                    transaction_id=transaction.id,
                    field=field,
                    old_value=None,
                    new_value=str(value),
                )
            )
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


def _run_rag_retrieval(
    query: str,
    k: int,
    space_id: int | None,
) -> list[Document]:
    """Run the vector-store retrieval and return the matched documents."""
    vector_store = get_vector_store()
    return search_vector_store(
        vector_store,
        query,
        k=k,
        filter=_space_filter(space_id),
    )


def _space_filter(
    space_id: int | None,
) -> dict[str, Any] | None:
    """Build a ChromaDB where-filter scoping retrieval to a single space."""
    if space_id is None:
        return None
    return {"space_id": str(space_id)}


def _build_context(docs: list[Document]) -> str:
    """Build a delimited context string fed back to the model as a ToolMessage."""
    if not docs:
        return "No relevant documents found in the knowledge base."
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
    """Format retrieved documents into source references for the NDJSON stream."""
    sources: list[dict[str, object]] = []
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


def _extract_text(token: Any) -> str:
    """Extract answer text from a streamed ``messages`` event token.

    ``token`` is an ``AIMessageChunk`` whose ``content`` is either a string or a
    list of content blocks. Only ``text`` blocks are answer tokens; tool-call
    blocks and empty strings return ``""`` so they are not streamed to the client.
    """
    if token is None:
        return ""

    content = getattr(token, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if _is_text_block(part))
    return ""


def _is_text_block(block: Any) -> bool:
    """Return True for a ``{"type": "text", "text": ...}`` content block."""
    if not isinstance(block, dict):
        return False
    return block.get("type") == "text" and isinstance(block.get("text"), str)


def _build_conversation_messages(
    history: list[ChatMessage] | None,
    query: str,
) -> list[BaseMessage]:
    """Build the LangChain message list: prior turns followed by the current query.

    Each prior ``ChatMessage`` becomes an ``AIMessage`` (assistant) or
    ``HumanMessage`` (user); the current query is always appended last as a
    ``HumanMessage``. With no history this is just ``[HumanMessage(query)]``.
      """
    conversation: list[BaseMessage] = []
    for turn in history or []:
        if turn.role == "assistant":
            conversation.append(AIMessage(content=turn.content))
        else:
            conversation.append(HumanMessage(content=turn.content))
    conversation.append(HumanMessage(content=query))
    return conversation


def _extract_thinking(token: Any) -> str:
    """Extract reasoning/thinking text from a streamed ``messages`` event token.

    When reasoning mode is enabled on the model, Ollama returns the thinking
    process on each chunk under ``additional_kwargs["reasoning_content"]``. It is
    surfaced to the client as a ``thinking`` event. Returns ``""`` when the token
    carries no reasoning (e.g. non-thinking models).
    """
    if token is None:
        return ""
    additional = getattr(token, "additional_kwargs", None)
    if not isinstance(additional, dict):
        return ""
    thinking = additional.get("reasoning_content")
    return thinking if isinstance(thinking, str) else ""
