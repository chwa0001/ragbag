"""Tests for the tool-aware, ``create_agent``-based RAG service layer.

The service builds a LangGraph agent (via ``create_agent``) whose ``astream`` is
driven with ``stream_mode=["messages", "custom"]`` and ``version="v2"``:

* ``{"type": "messages", "data": (AIMessageChunk, {"langgraph_node": ...})}``
  carries the model's answer tokens (node ``"model"``) and tool-call decisions.
* ``{"type": "custom", "data": {...}}`` carries in-band data emitted by a tool
  (e.g. the RAG tool's ``sources``).

Tests patch ``create_assistant`` to return a fake agent whose ``astream`` yields a
pre-built list of v2 chunks, so no real model, vector store, or DB is touched.
"""

import asyncio
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage

from app.config import settings
from app.db import models
from app.models.chat import ChatMessage
from app.services.rag_service import (
     _record_web_document,
    answer_question,
    answer_question_stream,
)


def _make_agent(chunks):
    """Build a fake agent whose ``astream`` yields the given v2 chunks in order.

    ``chunks`` is a list of v2 stream parts (``{"type": "messages", ...}`` or
    ``{"type": "custom", ...}``). The fake accepts the same call signature the
    service uses (``astream(input, *, stream_mode, version)``) and records the
    input it was called with on ``agent.calls`` (a list).
    """

    calls: list = []

    async def _astream(*args, **_kwargs):
        for arg in args:
            calls.append(arg)
        for chunk in chunks:
            yield chunk

    agent = MagicMock()
    agent.astream = _astream
    agent.calls = calls
    return agent


def _msg_chunk(node: str, content: str) -> dict:
    """A v2 ``messages`` chunk carrying an ``AIMessageChunk`` under ``node``."""
    return {"type": "messages", "data": (AIMessageChunk(content=content), {"langgraph_node": node})}


def _thinking_chunk(node: str, thinking: str, content: str = "") -> dict:
    """A v2 ``messages`` chunk whose chunk carries ``reasoning_content``."""
    chunk = AIMessageChunk(
        content=content,
        additional_kwargs={"reasoning_content": thinking},
     )
    return {"type": "messages", "data": (chunk, {"langgraph_node": node})}


def _custom(payload: dict) -> dict:
    """A v2 ``custom`` chunk carrying an in-band tool payload."""
    return {"type": "custom", "data": payload}


async def _drain(query, space_id=None, history=None):
    return [
        e async for e in answer_question_stream(
            query, space_id=space_id, history=history
        )
    ]


def _collect(query, space_id=None, history=None):
    return asyncio.run(_drain(query, space_id=space_id, history=history))


def test_answer_question_stream_direct_answer():
    """Direct answer (no tool call) emits only token + done events."""
    chunks = [
        _msg_chunk("model", "RAG "),
        _msg_chunk("model", "combines retrieval and generation."),
    ]
    agent = _make_agent(chunks)

    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(
                allowed=True,
                message="RAG combines retrieval and generation.",
            ),
        ),
        patch(
            "app.services.rag_service.create_assistant",
            return_value=agent,
        ),
        patch("app.services.rag_service.get_vector_store") as mock_vs,
    ):
        collected = _collect("What is RAG?")

    types = [e["type"] for e in collected]
    assert types == ["token", "token", "done"]
    assert "sources" not in types
    token_texts = [e["content"] for e in collected if e["type"] == "token"]
    assert "".join(token_texts) == "RAG combines retrieval and generation."
    mock_vs.assert_not_called()


def test_answer_question_stream_tool_call_then_answer():
    """A RAG tool call emits a custom `sources` event before the final answer."""
    chunks = [
        # The model decides to call a tool: a tool-call decision chunk with no
        # answer text, so nothing is streamed as a token.
        _msg_chunk("model", ""),
        # The RAG tool emits its matched documents in-band via the custom channel.
        _custom({"type": "sources", "sources": [{"content": "Retrieved.", "source": "doc1.md"}]}),
        # The model then emits the final answer.
        _msg_chunk("model", "Based on your notes, "),
        _msg_chunk("model", "retrieval means fetching."),
    ]
    agent = _make_agent(chunks)

    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(
                allowed=True,
                message="Based on your notes, retrieval means fetching.",
            ),
        ),
        patch(
            "app.services.rag_service.create_assistant",
            return_value=agent,
        ),
    ):
        collected = _collect("What does retrieval mean in my notes?")

    types = [e["type"] for e in collected]
    assert types[0] == "sources"
    assert types[-1] == "done"
    sources_event = collected[0]
    assert len(sources_event["sources"]) == 1
    assert sources_event["sources"][0]["source"] == "doc1.md"
    token_texts = [e["content"] for e in collected if e["type"] == "token"]
    assert "".join(token_texts) == "Based on your notes, retrieval means fetching."


def test_answer_question_stream_input_blocked():
    """Input guardrail short-circuits before the agent is created."""
    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=False, message="blocked msg"),
        ),
        patch("app.services.rag_service.create_assistant") as mock_create,
    ):
        collected = _collect("bad input")

    types = [e["type"] for e in collected]
    assert types == ["blocked", "done"]
    assert collected[0]["message"] == "blocked msg"
    mock_create.assert_not_called()


def test_answer_question_stream_assistant_creation_fails():
    """If create_assistant raises, emit a safe error event and terminate."""
    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.create_assistant",
            side_effect=RuntimeError("boom"),
        ),
    ):
        collected = _collect("What is RAG?")

    types = [e["type"] for e in collected]
    assert types == ["error", "done"]
    assert "went wrong" in collected[0]["message"].lower()


def test_answer_question_stream_output_replaced_by_pii_mask():
    """A replace event is emitted when the output guard masks the answer."""
    chunks = [_msg_chunk("model", "my phone is 555-1234")]
    agent = _make_agent(chunks)

    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=True, message="my phone is [PII]"),
        ),
        patch(
            "app.services.rag_service.create_assistant",
            return_value=agent,
        ),
    ):
        collected = _collect("What is my number?")

    types = [e["type"] for e in collected]
    assert "replace" in types
    replace = [e for e in collected if e["type"] == "replace"][0]
    assert replace["message"] == "my phone is [PII]"


def test_answer_question_stream_output_blocked():
    """A blocked event is emitted when the output guard blocks the answer."""
    chunks = [_msg_chunk("model", "the secret is 42")]
    agent = _make_agent(chunks)

    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=False, message="blocked output"),
        ),
        patch(
            "app.services.rag_service.create_assistant",
            return_value=agent,
        ),
    ):
        collected = _collect("What is the secret?")

    types = [e["type"] for e in collected]
    assert types[-2] == "blocked"
    assert types[-1] == "done"
    assert collected[-2]["message"] == "blocked output"


def test_answer_question_success():
    """Blocking answer_question returns the streamed text as the answer."""
    chunks = [
        _msg_chunk("model", "RAG "),
        _msg_chunk("model", "combines retrieval and generation."),
    ]
    agent = _make_agent(chunks)

    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(
                allowed=True,
                message="RAG combines retrieval and generation.",
            ),
        ),
        patch(
            "app.services.rag_service.create_assistant",
            return_value=agent,
        ),
    ):
        result = answer_question("What is RAG?")

    assert "answer" in result
    assert "sources" in result
    assert result["answer"] == "RAG combines retrieval and generation."


def test_answer_question_input_blocked():
    """Input guardrail short-circuits before the agent is created."""
    with (
        patch("app.services.rag_service.check_input") as mock_check_input,
        patch("app.services.rag_service.create_assistant") as mock_create,
    ):
        mock_check_input.return_value = MagicMock(allowed=False, message="blocked msg")
        result = answer_question("malicious input")
        assert result["answer"] == "blocked msg"
        assert result["sources"] == []
        mock_create.assert_not_called()


def test_answer_question_output_blocked():
    """Output guardrail replaces the streamed text with the blocked message."""
    chunks = [_msg_chunk("model", "the secret is 42")]
    agent = _make_agent(chunks)
    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=False, message="blocked output"),
        ),
        patch(
            "app.services.rag_service.create_assistant",
            return_value=agent,
        ),
    ):
        result = answer_question("What is the secret?")
        assert result["answer"] == "blocked output"
        assert result["sources"] == []


def test_answer_question_stream_emits_thinking_event():
    """A reasoning delta streams as a ``thinking`` event before the answer."""
    chunks = [
         _thinking_chunk("model", "let me ", content=""),
         _thinking_chunk("model", "reason", content=""),
         _msg_chunk("model", "The answer is 42."),
     ]
    agent = _make_agent(chunks)

    with (
        patch(
             "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
         ),
        patch(
             "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=True, message="The answer is 42."),
         ),
        patch(
             "app.services.rag_service.create_assistant",
            return_value=agent,
         ),
    ):
        collected = _collect("What is 6 times 7?")

    types = [e["type"] for e in collected]
    assert types == ["thinking", "thinking", "token", "done"]
    thinking_text = "".join(e["content"] for e in collected if e["type"] == "thinking")
    assert thinking_text == "let me reason"


def test_answer_question_stream_passes_history_to_agent():
    """Prior turns are forwarded to the agent as conversation messages."""
    chunks = [_msg_chunk("model", "Hi there.")]
    agent = _make_agent(chunks)
    history = [
        ChatMessage(role="user", content="Hello"),
        ChatMessage(role="assistant", content="Hi! How can I help?"),
    ]

    with (
        patch(
             "app.services.rag_service.check_input",
            side_effect=lambda q: MagicMock(allowed=True, message=q),
          ),
        patch(
             "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=True, message="Hi there."),
          ),
        patch(
             "app.services.rag_service.create_assistant",
            return_value=agent,
          ),
     ):
        collected = _collect("What's your name?", history=history)

    assert [e["type"] for e in collected][-1] == "done"
    assert agent.calls, "astream was not called with a messages payload"
    messages = agent.calls[0]["messages"]
    assert len(messages) == 3
    assert isinstance(messages[0], HumanMessage) and messages[0].content == "Hello"
    assert isinstance(messages[1], AIMessage) and messages[1].content == "Hi! How can I help?"
    assert isinstance(messages[2], HumanMessage) and messages[2].content == "What's your name?"


def test_search_web_tool_is_added_when_firecrawl_enabled():
    """The `search_web` tool is wired into the agent when Firecrawl is enabled."""
    chunks = [_msg_chunk("model", "ok")]
    agent = _make_agent(chunks)

    with (
        patch.object(settings, "firecrawl_enabled", True),
        patch.object(settings, "calculate_enabled", True),
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=True, message="ok"),
        ),
        patch(
            "app.services.rag_service.create_assistant",
            return_value=agent,
        ) as mock_create,
    ):
        _collect("latest news")

    tools = mock_create.call_args.kwargs["tools"]
    names = {t.name for t in tools}
    assert "search_web" in names
    assert "search_knowledge_base" in names
    assert "calculate" in names


def test_search_web_tool_omitted_when_firecrawl_disabled():
    """The `search_web` tool is not added when Firecrawl is disabled."""
    chunks = [_msg_chunk("model", "ok")]
    agent = _make_agent(chunks)

    with (
        patch.object(settings, "firecrawl_enabled", False),
        patch.object(settings, "calculate_enabled", False),
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=True, message="ok"),
        ),
        patch(
            "app.services.rag_service.create_assistant",
            return_value=agent,
        ) as mock_create,
    ):
        _collect("hello")

    tools = mock_create.call_args.kwargs["tools"]
    names = {t.name for t in tools}
    assert "search_web" not in names
    assert "calculate" not in names
    assert names == {"search_knowledge_base"}


async def test_record_web_document_upserts_on_re_save(db_engine):
    """Re-saving the same (space_id, filename) must update, not raise IntegrityError.

    The ``documents`` table has ``UniqueConstraint(space_id, filename)``; a second
    save of a same-titled web page must upsert the existing row (recorded as an
    ``update`` transaction) instead of inserting a duplicate, which previously
    raised ``IntegrityError``.
    """
    from pathlib import Path

    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    factory = async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)

    space = models.Space(name="web-test", description="re-save test")
    async with factory() as seed:
        seed.add(space)
        await seed.flush()
    sid = space.id

    destination = Path("/tmp/web-amd-stock.md")
    with patch(
        "app.services.rag_service.get_session_factory",
        return_value=factory,
     ):
        await _record_web_document(
            sid, "web-amd-stock.md", destination, "# AMD\nc1", "http://x", "AMD stock"
        )
        # Second save of the same (space, filename): must upsert, never raise.
        await _record_web_document(
            sid, "web-amd-stock.md", destination, "# AMD\nc2", "http://y", "AMD stock"
        )

    async with factory() as s:
        docs = (
            await s.execute(
                select(models.Document).where(models.Document.space_id == sid)
            )
        ).scalars().all()
        assert len(docs) == 1
        assert docs[0].filename == "web-amd-stock.md"
        txns = (
            await s.execute(
                select(models.Transaction).where(models.Transaction.space_id == sid)
            )
        ).scalars().all()
        assert sorted(t.action for t in txns) == ["create", "update"]
