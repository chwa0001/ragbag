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

from langchain_core.messages import AIMessageChunk

from app.services.rag_service import answer_question, answer_question_stream


def _make_agent(chunks):
    """Build a fake agent whose ``astream`` yields the given v2 chunks in order.

    ``chunks`` is a list of v2 stream parts (``{"type": "messages", ...}`` or
    ``{"type": "custom", ...}``). The fake accepts the same call signature the
    service uses (``astream(input, *, stream_mode, version)``) and ignores it.
    """

    async def _astream(*_args, **_kwargs):
        for chunk in chunks:
            yield chunk

    agent = MagicMock()
    agent.astream = _astream
    return agent


def _msg_chunk(node: str, content: str) -> dict:
    """A v2 ``messages`` chunk carrying an ``AIMessageChunk`` under ``node``."""
    return {"type": "messages", "data": (AIMessageChunk(content=content), {"langgraph_node": node})}


def _custom(payload: dict) -> dict:
    """A v2 ``custom`` chunk carrying an in-band tool payload."""
    return {"type": "custom", "data": payload}


async def _drain(query, space_id=None):
    return [e async for e in answer_question_stream(query, space_id=space_id)]


def _collect(query, space_id=None):
    return asyncio.run(_drain(query, space_id=space_id))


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
