"""Service layer: a Deep Agents agent (via ``create_deep_agent``) the model drives.

The agent answers using its own general knowledge by default. Two tools are wired
in:

* ``search_knowledge_base`` (RAG) - retrieves passages from the user's uploaded
  documents and emits a ``sources`` stream event with what it found.
* ``load_skill`` - progressive-disclosure loader for the space's configured Agent
  Skills; the model sees each skill's name/description and loads full instructions
  on demand.

RAG remains a tool (not a forced pre-step): the model decides when retrieval is
needed.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_core.messages import HumanMessage
from langchain_core.tools import StructuredTool
from langgraph.config import get_stream_writer
from sqlalchemy import select

from app.db.models import Skill
from app.db.session import get_session_factory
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
from app.services.guardrail_service import check_input, check_output

logger = logging.getLogger(__name__)

_TOOL_RAG = "search_knowledge_base"
_TOOL_LOAD_SKILL = "load_skill"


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
    """Answer a question with the agent (blocking).

    The agent answers directly by default and only invokes its tools
    (``search_knowledge_base`` / ``load_skill``) when a question needs them.
    Returns a dict with ``answer`` and ``sources`` (sources is empty unless the
    RAG tool was used).
    """
    return asyncio.run(aggregate_stream(query, k=k, space_id=space_id))


async def aggregate_stream(
    query: str,
    k: int = 4,
    space_id: int | None = None,
) -> dict[str, Any]:
    """Run the streaming answer and fold its events into a final result dict."""
    parts: list[str] = []
    sources: list[dict[str, object]] = []
    async for event in answer_question_stream(query, k=k, space_id=space_id):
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
) -> AsyncIterator[dict[str, Any]]:
    """Stream an agent answer as NDJSON event dicts.

    The agent answers directly by default and invokes its tools only when a
    question needs them: ``search_knowledge_base`` (RAG) for document content and
    ``load_skill`` for a configured skill's full instructions. Events (in order,
    as they occur):

    * ``sources`` - emitted in-band by the RAG tool (the retrieved docs).
    * ``token``    - one event per LLM chunk of the final answer.
    * ``blocked`` - input or output guardrail block.
    * ``replace`` - output was PII-masked by the output guardrail.
    * ``error``    - a stream-level failure (vector store, model, etc.).
    * ``done``     - terminal; always last.

    Invariants preserved from the original implementation:
    - Input guardrail runs before any token is emitted.
    - Output guardrail runs on the accumulated answer, after all tokens.
    - ``space_id`` scopes both the RAG retrieval and the loaded skills.
    """
    # ---- input guardrail (unchanged) ----
    input_guard = check_input(query)
    if not input_guard.allowed:
        logger.warning("Input blocked by guardrail for query: %s", query[:80])
        yield {"type": "blocked", "message": input_guard.message}
        yield {"type": "done"}
        return

    # check_input may return a PII-masked copy of the query; use it downstream.
    query = input_guard.message

    # ---- assemble the agent's tools (RAG + skill loader) and the agent ----
    rag_tool = _make_rag_tool(space_id=space_id, k=k)
    skill_catalogue = await _load_skill_catalogue(space_id)
    skills_tool = _make_load_skill_tool(skill_catalogue)

    try:
        agent = create_assistant(tools=[rag_tool, skills_tool])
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
    try:
        async for chunk in agent.astream(
            {"messages": [HumanMessage(content=query)]},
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


def _make_load_skill_tool(catalogue: dict[str, tuple[str, str]]) -> Any:
    """Build a ``load_skill`` tool backed by the space's configured skills.

    Progressive disclosure: the tool *description* lists every skill as
    ``name: description`` so the model can discover what is available, and the
    tool body returns the full ``body`` of the requested skill on demand.
    """
    available = "; ".join(f"{name}: {desc}" for name, (desc, _body) in catalogue.items())
    description = (
        "Load the full instructions for one of the user's saved skills when the "
        "current request matches a skill's purpose. Load only the skill(s) you "
        "actually need."
    )
    if available:
        description += f"\n\nAvailable skills:\n{available}"

    def _func(skill_name: str) -> str:
        entry = catalogue.get(skill_name.strip().lower())
        if entry is None:
            names = ", ".join(catalogue) or "none"
            return f"Skill '{skill_name}' not found. Available skills: {names}"
        _desc, body = entry
        return f"Loaded skill: {skill_name.strip().lower()}\n\n{body}"

    return StructuredTool.from_function(
        func=_func,
        name=_TOOL_LOAD_SKILL,
        description=description,
    )


# ---------------------------------------------------------------------------
# Retrieval / helpers
# ---------------------------------------------------------------------------


async def _load_skill_catalogue(space_id: int | None) -> dict[str, tuple[str, str]]:
    """Return ``{name: (description, body)}`` for the space's saved skills.

    Uses the shared async session factory because the streaming response outlives
    the request-scoped session. A read failure (e.g. no DB) yields an empty
    catalogue so the RAG path still works.
    """
    if space_id is None:
        return {}

    try:
        session_factory = get_session_factory()
        async with session_factory() as session:
            rows = (
                (
                    await session.execute(
                        select(Skill).where(Skill.space_id == space_id).order_by(Skill.name)
                    )
                )
                .scalars()
                .all()
            )
    except Exception:  # noqa: BLE001 - skills are an enhancement; never fatal
        logger.warning("Failed to load skill catalogue for space %s", space_id, exc_info=True)
        return {}

    return {row.name.strip().lower(): (row.description, row.body) for row in rows}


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
