"""Tests for the FastAPI application."""

from unittest.mock import patch

import pytest
from starlette.testclient import TestClient

from app.config import settings
from main import app

client = TestClient(app)


@pytest.fixture
def mock_answer():
    """Return a mock answer_question result."""
    return {
        "answer": "RAG stands for Retrieval Augmented Generation.",
        "sources": [
            {
                "content": "RAG is a technique that augments LLMs with external knowledge.",
                "source": "doc1.pdf",
                "score": 0.95,
            }
        ],
    }


@pytest.fixture
def api_key_header():
    """Fixture to set the RAG_API_KEY for tests."""
    original = settings.rag_api_key
    settings.rag_api_key = "test-secret-key"
    yield {"X-API-Key": "test-secret-key"}
    settings.rag_api_key = original


def test_health_check():
    """Health check should return 200."""
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"


def test_chat_success(mock_answer, api_key_header):
    """POST /chat should return answer and sources with valid API key."""
    with patch("app.api.routes.answer_question") as mock_fn:
        mock_fn.return_value = mock_answer

        resp = client.post(
            "/api/v1/chat",
            json={"message": "What is RAG?"},
            headers=api_key_header,
        )

        assert resp.status_code == 200
        data = resp.json()
        assert "answer" in data
        assert "sources" in data
        assert len(data["sources"]) == 1
        assert data["sources"][0]["source"] == "doc1.pdf"


def test_chat_unauthorized_without_api_key(mock_answer, api_key_header):
    """POST /chat with wrong API key should return 401."""
    with patch("app.api.routes.answer_question") as mock_fn:
        mock_fn.return_value = mock_answer
        resp = client.post(
            "/api/v1/chat",
            json={"message": "What is RAG?"},
            headers={"X-API-Key": "wrong-key"},
        )
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Unauthorized"


def test_chat_empty_message(api_key_header):
    """POST /chat with empty message should return 422."""
    resp = client.post(
        "/api/v1/chat",
        json={"message": ""},
        headers=api_key_header,
    )
    assert resp.status_code == 422


def test_chat_missing_message(api_key_header):
    """POST /chat with missing message should return 422."""
    resp = client.post(
        "/api/v1/chat",
        json={},
        headers=api_key_header,
    )
    assert resp.status_code == 422


def test_chat_internal_error(mock_answer):
    """POST /chat that raises an exception should return 500 with generic message."""
    with patch("app.api.routes.answer_question") as mock_fn:
        mock_fn.side_effect = Exception("DB connection failed")

        resp = client.post(
            "/api/v1/chat",
            json={"message": "What is RAG?"},
            headers={"X-API-Key": "test-secret-key"},
        )

        assert resp.status_code == 500
        assert resp.json()["detail"] == "An internal error occurred."


def test_chat_api_key_not_set(mock_answer):
    """POST /chat without RAG_API_KEY set should allow all requests (no auth)."""
    original = settings.rag_api_key
    settings.rag_api_key = ""
    try:
        with patch("app.api.routes.answer_question") as mock_fn:
            mock_fn.return_value = mock_answer

            resp = client.post(
                "/api/v1/chat",
                json={"message": "What is RAG?"},
                headers={},
            )

            assert resp.status_code == 200
    finally:
        settings.rag_api_key = original


def test_chat_rate_limit_exceeded():
    """POST /chat should return 429 when rate limit is exceeded."""
    original_limit = settings.rate_limit_per_minute
    settings.rate_limit_per_minute = 5
    try:
        with patch("app.api.routes.answer_question") as mock_fn:
            mock_fn.return_value = mock_answer

            responses = []
            for _ in range(6):
                resp = client.post(
                    "/api/v1/chat",
                    json={"message": "What is RAG?"},
                    headers={"X-API-Key": "test-secret-key"},
                )
                responses.append(resp)

            last_resp = responses[-1]
            assert last_resp.status_code == 429
            assert "detail" in last_resp.json()
    finally:
        settings.rate_limit_per_minute = original_limit
