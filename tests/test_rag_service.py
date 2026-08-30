"""Tests for the RAG service layer."""

import asyncio
from collections.abc import AsyncIterator
from unittest.mock import MagicMock, patch

from app.services.rag_service import answer_question, answer_question_stream


def test_answer_question_stream_success():
    """answer_question_stream should emit sources, token, and done events in order."""
    mock_chain = MagicMock()

    async def _astream(_payload: dict) -> AsyncIterator[str]:
        yield "RAG "
        yield "combines retrieval and generation."

    mock_chain.astream = _astream

    async def _collect() -> list[dict]:
        events = []
        async for event in answer_question_stream("What is RAG?"):
            events.append(event)
        return events

    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=True, message="RAG combines retrieval and generation."),
        ),
        patch("app.services.rag_service.get_vector_store", return_value=MagicMock()),
        patch("app.services.rag_service.search_vector_store", return_value=[]),
        patch("app.services.rag_service.create_chat_chain", return_value=mock_chain),
    ):
        collected = asyncio.run(_collect())

    types = [e["type"] for e in collected]
    assert types[0] == "sources"
    assert "token" in types
    assert types[-1] == "done"
    token_texts = [e["content"] for e in collected if e["type"] == "token"]
    assert "".join(token_texts) == "RAG combines retrieval and generation."


def test_answer_question_stream_input_blocked():
    """answer_question_stream should short-circuit on input guard without yielding sources."""
    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=False, message="blocked msg"),
        ),
        patch("app.services.rag_service.get_vector_store") as _mock_vs,
    ):

        async def _collect() -> list[dict]:
            return [e async for e in answer_question_stream("bad input")]

        collected = asyncio.run(_collect())

    types = [e["type"] for e in collected]
    assert types == ["blocked", "done"]
    assert collected[0]["message"] == "blocked msg"
    _mock_vs.assert_not_called()


def test_answer_question_stream_no_vector_store():
    """answer_question_stream should emit an error and terminate without a vector store."""
    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.get_vector_store",
            side_effect=FileNotFoundError("missing"),
        ),
    ):

        async def _collect() -> list[dict]:
            return [e async for e in answer_question_stream("What is RAG?")]

        collected = asyncio.run(_collect())

    types = [e["type"] for e in collected]
    assert types == ["error", "done"]
    assert "could not load" in collected[0]["message"].lower()


def test_answer_question_stream_output_replaced_by_pii_mask():
    """answer_question_stream should emit a 'replace' event when the guard masks output text."""
    mock_chain = MagicMock()

    async def _astream(_payload: dict) -> AsyncIterator[str]:
        yield "my phone is "
        yield "555-1234"

    mock_chain.astream = _astream

    async def _collect() -> list[dict]:
        return [e async for e in answer_question_stream("What is my number?")]

    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=True, message="my phone is [PII]"),
        ),
        patch("app.services.rag_service.get_vector_store", return_value=MagicMock()),
        patch("app.services.rag_service.search_vector_store", return_value=[]),
        patch("app.services.rag_service.create_chat_chain", return_value=mock_chain),
    ):
        collected = asyncio.run(_collect())

    types = [e["type"] for e in collected]
    assert "replace" in types
    replace = [e for e in collected if e["type"] == "replace"][0]
    assert replace["message"] == "my phone is [PII]"


def test_answer_question_stream_output_blocked():
    """answer_question_stream should emit a 'blocked' event when the guard blocks output."""
    mock_chain = MagicMock()

    async def _astream(_payload: dict) -> AsyncIterator[str]:
        yield "the secret is 42"

    mock_chain.astream = _astream

    async def _collect() -> list[dict]:
        return [e async for e in answer_question_stream("What is the secret?")]

    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=False, message="blocked output"),
        ),
        patch("app.services.rag_service.get_vector_store", return_value=MagicMock()),
        patch("app.services.rag_service.search_vector_store", return_value=[]),
        patch("app.services.rag_service.create_chat_chain", return_value=mock_chain),
    ):
        collected = asyncio.run(_collect())

    types = [e["type"] for e in collected]
    assert types[-2] == "blocked"
    assert types[-1] == "done"
    assert collected[-2]["message"] == "blocked output"


def test_answer_question_success():
    """Answer should return structured response on success."""
    mock_chain = MagicMock()
    mock_chain.invoke.return_value = "RAG combines retrieval and generation."

    with (
        patch("app.services.rag_service.get_vector_store") as mock_vs,
        patch("app.services.rag_service.search_vector_store") as mock_search,
        patch("app.services.rag_service.create_chat_chain") as mock_chain_fn,
    ):
        mock_vs.return_value = MagicMock()
        mock_search.return_value = []
        mock_chain_fn.return_value = mock_chain

        result = answer_question("What is RAG?")

        assert "answer" in result
        assert "sources" in result
        assert result["answer"] == "RAG combines retrieval and generation."
        mock_chain.invoke.assert_called_once()


def test_answer_question_no_vector_store():
    """Answer with missing vector store should return fallback message."""
    with patch("app.services.rag_service.get_vector_store") as mock_vs:
        mock_vs.side_effect = FileNotFoundError("Directory not found")

        result = answer_question("What is RAG?")

        assert result["sources"] == []
        assert "could not load" in result["answer"].lower()


def test_answer_question_input_blocked():
    """Input guardrail should short-circuit before retrieval."""
    with (
        patch("app.services.rag_service.check_input") as mock_check_input,
        patch("app.services.rag_service.get_vector_store") as mock_vs,
    ):
        mock_check_input.return_value = MagicMock(allowed=False, message="blocked msg")
        result = answer_question("malicious input")
        assert result["answer"] == "blocked msg"
        assert result["sources"] == []
        mock_vs.assert_not_called()


def test_answer_question_output_blocked():
    """Output guardrail should replace the chain output with the blocked message."""
    mock_chain = MagicMock()
    mock_chain.invoke.return_value = "the secret is 42"
    with (
        patch(
            "app.services.rag_service.check_input",
            return_value=MagicMock(allowed=True, message="q"),
        ),
        patch(
            "app.services.rag_service.check_output",
            return_value=MagicMock(allowed=False, message="blocked output"),
        ),
        patch("app.services.rag_service.get_vector_store"),
        patch("app.services.rag_service.search_vector_store", return_value=[]),
        patch("app.services.rag_service.create_chat_chain", return_value=mock_chain),
    ):
        result = answer_question("What is the secret?")
        assert result["answer"] == "blocked output"
        assert result["sources"] == []
        mock_chain.invoke.assert_called_once()
