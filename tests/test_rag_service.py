"""Tests for the RAG service layer."""

from unittest.mock import MagicMock, patch

from app.services.rag_service import answer_question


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
