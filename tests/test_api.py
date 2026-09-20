"""Tests for the FastAPI application."""

import json
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import patch

import pytest
from starlette.testclient import TestClient

from app.config import settings
from main import app

client = TestClient(app)


def _stream_factory(events: list[dict[str, Any]]):
    """Return a sync callable that yields the given events as an async generator.

    Used as a ``side_effect`` so the patched ``answer_question_stream(query, k=4)``
    actually returns a real async generator (a plain ``return_value`` would hand
    back the function object without invoking it).
    """

    def _callable(_query: str, _k: int = 4) -> AsyncIterator[dict[str, Any]]:
        async def _gen() -> AsyncIterator[dict[str, Any]]:
            for event in events:
                yield event

        return _gen()

    return _callable


def _parse_ndjson(body: bytes) -> list[dict[str, Any]]:
    """Parse a concatenated NDJSON body (one JSON object per line) into events."""
    lines = [line for line in body.decode("utf-8").split("\n") if line.strip()]
    return [json.loads(line) for line in lines]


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


def test_chat_success(api_key_header):
    """POST /chat should stream sources, token, and done events as NDJSON."""
    events = [
        {
            "type": "sources",
            "sources": [
                {
                    "content": "RAG is a technique that augments LLMs with external knowledge.",
                    "source": "doc1.pdf",
                    "score": 0.95,
                    "page": None,
                }
            ],
        },
        {"type": "token", "content": "RAG stands for "},
        {"type": "token", "content": "Retrieval Augmented Generation."},
        {"type": "done"},
    ]
    with patch(
        "app.api.routes.answer_question_stream",
        side_effect=_stream_factory(events),
    ):
        resp = client.post(
            "/api/v1/chat",
            json={"message": "What is RAG?"},
            headers=api_key_header,
        )

        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("application/x-ndjson")
        parsed = _parse_ndjson(resp.content)
        assert [e["type"] for e in parsed] == ["sources", "token", "token", "done"]
        assert parsed[0]["sources"][0]["source"] == "doc1.pdf"
        assert "".join(e["content"] for e in parsed if e["type"] == "token") == (
            "RAG stands for Retrieval Augmented Generation."
        )


def test_chat_unauthorized_without_api_key(api_key_header):
    """POST /chat with wrong API key should return 401."""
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


def test_chat_internal_error():
    """POST /chat whose stream generator raises should emit an in-band error + done."""

    async def _boom(_query: str, _k: int = 4) -> AsyncIterator[dict[str, Any]]:
        raise Exception("DB connection failed")
        yield  # pragma: no cover - makes this an async generator

    with patch("app.api.routes.answer_question_stream", side_effect=_boom):
        resp = client.post(
            "/api/v1/chat",
            json={"message": "What is RAG?"},
            headers={"X-API-Key": "test-secret-key"},
        )

        assert resp.status_code == 200
        parsed = _parse_ndjson(resp.content)
        assert parsed[-1]["type"] == "done"
        assert any(e["type"] == "error" for e in parsed)
        assert any(
            e["type"] == "error" and "internal error" in e["message"].lower() for e in parsed
        )


def test_chat_api_key_not_set():
    """POST /chat without RAG_API_KEY set should allow all requests (no auth)."""
    original = settings.rag_api_key
    settings.rag_api_key = ""
    try:
        events = [
            {"type": "sources", "sources": []},
            {"type": "token", "content": "ok"},
            {"type": "done"},
        ]
        with patch(
            "app.api.routes.answer_question_stream",
            side_effect=_stream_factory(events),
        ):
            resp = client.post(
                "/api/v1/chat",
                json={"message": "What is RAG?"},
                headers={},
            )
            assert resp.status_code == 200
    finally:
        settings.rag_api_key = original


def test_chat_output_replace_event(api_key_header):
    """POST /chat should surface a 'replace' event when output is PII-masked."""
    events = [
        {"type": "sources", "sources": []},
        {"type": "token", "content": "my phone is 555-1234"},
        {
            "type": "replace",
            "message": "my phone is [PII]",
        },
        {"type": "done"},
    ]
    with patch(
        "app.api.routes.answer_question_stream",
        side_effect=_stream_factory(events),
    ):
        resp = client.post(
            "/api/v1/chat",
            json={"message": "What is my number?"},
            headers=api_key_header,
        )

        assert resp.status_code == 200
        parsed = _parse_ndjson(resp.content)
        replace_events = [e for e in parsed if e["type"] == "replace"]
        assert len(replace_events) == 1
        assert replace_events[0]["message"] == "my phone is [PII]"


def test_chat_rate_limit_exceeded():
    """POST /chat should return 429 when rate limit is exceeded."""
    original_limit = settings.rate_limit_per_minute
    settings.rate_limit_per_minute = 5
    try:
        events = [
            {"type": "sources", "sources": []},
            {"type": "token", "content": "x"},
            {"type": "done"},
        ]
        with patch(
            "app.api.routes.answer_question_stream",
            side_effect=_stream_factory(events),
        ):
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


@pytest.fixture
def temp_skills_dir(tmp_path):
    """Point the app at a temporary skills directory for skill endpoints."""
    original = settings.skills_directory
    settings.skills_directory = str(tmp_path)
    yield tmp_path
    settings.skills_directory = original


def test_create_skill_success(api_key_header, temp_skills_dir):
    """POST /skills with a valid payload should return 201 and persist the file."""
    resp = client.post(
        "/api/v1/skills",
        json={
            "name": "code-reviewer",
            "description": "Reviews code for quality",
            "body": "Check for off-by-one bugs.",
            "license": "MIT",
        },
        headers=api_key_header,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "code-reviewer"
    assert data["body"] == "Check for off-by-one bugs."
    assert (temp_skills_dir / "code-reviewer" / "SKILL.md").is_file()


def test_create_skill_invalid_name(api_key_header, temp_skills_dir):
    """POST /skills with an invalid name should return 400."""
    resp = client.post(
        "/api/v1/skills",
        json={"name": "Invalid Name", "description": "x"},
        headers=api_key_header,
    )
    assert resp.status_code == 400
    assert "name" in resp.json()["detail"].lower()


def test_list_skills(api_key_header, temp_skills_dir):
    """GET /skills should return saved skills sorted by name."""
    client.post(
        "/api/v1/skills",
        json={"name": "zeta", "description": "z"},
        headers=api_key_header,
    )
    client.post(
        "/api/v1/skills",
        json={"name": "alpha", "description": "a"},
        headers=api_key_header,
    )
    resp = client.get("/api/v1/skills", headers=api_key_header)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 2
    assert [s["name"] for s in data["skills"]] == ["alpha", "zeta"]


def test_get_skill_detail(api_key_header, temp_skills_dir):
    """GET /skills/{name} should return the full skill detail."""
    client.post(
        "/api/v1/skills",
        json={"name": "reviewer", "description": "d", "body": "do things"},
        headers=api_key_header,
    )
    resp = client.get("/api/v1/skills/reviewer", headers=api_key_header)
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "reviewer"
    assert data["body"] == "do things"


def test_get_skill_not_found(api_key_header, temp_skills_dir):
    """GET /skills/{name} for a missing skill should return 404."""
    resp = client.get("/api/v1/skills/missing", headers=api_key_header)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Skill not found."


def test_skills_endpoint_unauthorized():
    """Skills endpoints with a wrong API key should return 401."""
    original = settings.rag_api_key
    settings.rag_api_key = "secret"
    try:
        assert client.get("/api/v1/skills", headers={"X-API-Key": "wrong"}).status_code == 401
        assert (
            client.post(
                "/api/v1/skills",
                json={"name": "x", "description": "y"},
                headers={"X-API-Key": "wrong"},
            ).status_code
            == 401
        )
    finally:
        settings.rag_api_key = original
