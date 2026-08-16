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


@pytest.fixture
def temp_data_dir(tmp_path):
    """Point the app at a temporary data directory for file uploads."""
    original = settings.data_directory
    settings.data_directory = str(tmp_path)
    yield tmp_path
    settings.data_directory = original


def test_ingest_success(api_key_header, temp_data_dir):
    """POST /ingest with a valid markdown file should ingest and return success."""
    with patch("app.api.routes.ingest_single_file") as mock_fn:
        mock_fn.return_value = {
            "status": "success",
            "documents_loaded": 1,
            "chunks_created": 3,
        }

        resp = client.post(
            "/api/v1/ingest",
            files={"file": ("note.md", b"# Hello\n\nWorld", "text/markdown")},
            headers=api_key_header,
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "success"
        assert data["documents_loaded"] == 1
        assert data["chunks_created"] == 3
        assert (temp_data_dir / "note.md").read_text() == "# Hello\n\nWorld"


def test_ingest_rejects_unsupported_extension(api_key_header, temp_data_dir):
    """POST /ingest with a non-PDF/Markdown file should return 400."""
    resp = client.post(
        "/api/v1/ingest",
        files={"file": ("report.txt", b"plain text", "text/plain")},
        headers=api_key_header,
    )
    assert resp.status_code == 400
    assert "Only .pdf and .md" in resp.json()["detail"]


def test_ingest_unauthorized_without_api_key(api_key_header, temp_data_dir):
    """POST /ingest with a wrong API key should return 401."""
    resp = client.post(
        "/api/v1/ingest",
        files={"file": ("note.md", b"# Hello", "text/markdown")},
        headers={"X-API-Key": "wrong-key"},
    )
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Unauthorized"


def test_ingest_sanitizes_filename(api_key_header, temp_data_dir):
    """Path traversal in the filename should be stripped to a bare name."""
    with patch("app.api.routes.ingest_single_file") as mock_fn:
        mock_fn.return_value = {
            "status": "success",
            "documents_loaded": 1,
            "chunks_created": 1,
        }

        resp = client.post(
            "/api/v1/ingest",
            files={"file": ("../evil.md", b"# x", "text/markdown")},
            headers=api_key_header,
        )
        assert resp.status_code == 200
        assert (temp_data_dir / "evil.md").exists()
        assert not (temp_data_dir.parent / "evil.md").exists()


def test_ingest_returns_error_for_unreadable_file(api_key_header, temp_data_dir):
    """POST /ingest whose ingest raises should surface a generic 500."""
    with patch("app.api.routes.ingest_single_file") as mock_fn:
        mock_fn.side_effect = RuntimeError("boom")

        resp = client.post(
            "/api/v1/ingest",
            files={"file": ("note.md", b"# x", "text/markdown")},
            headers=api_key_header,
        )
        assert resp.status_code == 500
        assert resp.json()["detail"] == "An internal error occurred."


def test_knowledge_base_endpoint(api_key_header):
    """GET /knowledge-base should return a summary of stored sources."""
    with patch("app.api.routes.knowledge_base_summary") as mock_fn:
        mock_fn.return_value = {
            "total_chunks": 5,
            "source_count": 2,
            "sources": [
                {"source": "a.md", "chunks": 3},
                {"source": "b.pdf", "chunks": 2},
            ],
        }

        resp = client.get("/api/v1/knowledge-base", headers=api_key_header)

        assert resp.status_code == 200
        data = resp.json()
        assert data["total_chunks"] == 5
        assert data["source_count"] == 2
        assert [s["source"] for s in data["sources"]] == ["a.md", "b.pdf"]


def test_knowledge_base_unauthorized():
    """GET /knowledge-base with a wrong API key should return 401."""
    original = settings.rag_api_key
    settings.rag_api_key = "secret"
    try:
        resp = client.get("/api/v1/knowledge-base", headers={"X-API-Key": "wrong"})
        assert resp.status_code == 401
    finally:
        settings.rag_api_key = original
