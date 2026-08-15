"""Tests for the RAG service layer."""

from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage

from app.services.rag_service import answer_question


def test_answer_question_success():
    """Answer should return structured response on success."""
    mock_chain = MagicMock()
    mock_chain.invoke.return_value = {
        "messages": [AIMessage(content="RAG combines retrieval and generation.")],
    }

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
