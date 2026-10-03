"""Tests for the Firecrawl HTTP client (``app/services/firecrawl_service.py``).

All network access is mocked via ``httpx`` so no real request leaves the host.
Covers: success shape extraction (list + nested ``web``), non-200 responses,
transport errors, empty/oversized queries, the ``scrape`` endpoint, and the
data-URI stripping on Markdown bodies.
"""

from unittest.mock import MagicMock, patch

import httpx

from app.services import firecrawl_service

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _mock_response(status_code: int, json_body: object) -> MagicMock:
    """Build a fake ``httpx.Response`` with a controllable status and body."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.json = lambda: json_body
    return resp


def _patch_client(response: MagicMock) -> patch:
    """Patch ``_new_client`` so the context manager yields a post-able mock."""
    client = MagicMock()
    client.post = MagicMock(return_value=response)
    client.__enter__ = MagicMock(return_value=client)
    client.__exit__ = MagicMock(return_value=False)
    return patch(
        "app.services.firecrawl_service._new_client", return_value=client
    )


# ---------------------------------------------------------------------------
# search() - success
# ---------------------------------------------------------------------------


def test_search_success_list_data():
    body = {
        "success": True,
        "data": [{"url": "https://a.test", "title": "A", "markdown": "# Hello"}],
    }
    with _patch_client(_mock_response(200, body)):
        result = firecrawl_service.search("query", limit=3)
    assert result["status"] == "success"
    assert len(result["hits"]) == 1
    assert firecrawl_service.get_url(result["hits"][0]) == "https://a.test"


def test_search_success_nested_web_data():
    body = {"success": True, "data": {"web": [{"url": "https://b.test", "title": "B"}]}}
    with _patch_client(_mock_response(200, body)):
        result = firecrawl_service.search("query")
    assert result["status"] == "success"
    assert len(result["hits"]) == 1
    assert firecrawl_service.get_title(result["hits"][0]) == "B"


def test_search_limit_clamped_to_max():
    body = {"success": True, "data": []}
    client = MagicMock()
    client.post = MagicMock(return_value=_mock_response(200, body))
    client.__enter__ = MagicMock(return_value=client)
    client.__exit__ = MagicMock(return_value=False)
    with patch(
        "app.services.firecrawl_service._new_client", return_value=client
    ):
        firecrawl_service.search("query", limit=999)
    posted = client.post.call_args.kwargs["json"]
    assert posted["limit"] == firecrawl_service.settings.firecrawl_max_limit


# ---------------------------------------------------------------------------
# search() - failures
# ---------------------------------------------------------------------------


def test_search_empty_query():
    result = firecrawl_service.search("   ")
    assert result["status"] == "error"
    assert result["hits"] == []
    assert "empty" in result["error"].lower()


def test_search_oversized_query():
    max_len = firecrawl_service.settings.firecrawl_max_query_length
    result = firecrawl_service.search("x" * (max_len + 1))
    assert result["status"] == "error"
    assert "too long" in result["error"].lower()


def test_search_non_200():
    with _patch_client(_mock_response(500, {})):
        result = firecrawl_service.search("query")
    assert result["status"] == "error"
    assert result["hits"] == []


def test_search_transport_error():
    client = MagicMock()
    client.post = MagicMock(side_effect=httpx.ConnectError("refused"))
    client.__enter__ = MagicMock(return_value=client)
    client.__exit__ = MagicMock(return_value=False)
    with patch(
        "app.services.firecrawl_service._new_client", return_value=client
    ):
        result = firecrawl_service.search("query")
    assert result["status"] == "error"
    assert result["hits"] == []


def test_search_unexpected_response():
    with _patch_client(_mock_response(200, "not a dict")):
        result = firecrawl_service.search("query")
    assert result["status"] == "error"


# ---------------------------------------------------------------------------
# scrape()
# ---------------------------------------------------------------------------


def test_scrape_success_dict_payload():
    body = {"success": True, "data": {"url": "https://c.test", "title": "C", "markdown": "body"}}
    with _patch_client(_mock_response(200, body)):
        result = firecrawl_service.scrape("https://c.test")
    assert result["status"] == "success"
    assert firecrawl_service.get_url(result["hit"]) == "https://c.test"


def test_scrape_rejects_non_http_url():
    result = firecrawl_service.scrape("../etc/passwd")
    assert result["status"] == "error"
    assert "http" in result["error"].lower()


def test_scrape_non_200():
    with _patch_client(_mock_response(404, {})):
        result = firecrawl_service.scrape("https://d.test")
    assert result["status"] == "error"


def test_scrape_no_content():
    with _patch_client(_mock_response(200, {"success": True, "data": []})):
        result = firecrawl_service.scrape("https://d.test")
    assert result["status"] == "error"
    assert "No content" in result["error"]


# ---------------------------------------------------------------------------
# data-URI stripping
# ---------------------------------------------------------------------------


def test_get_markdown_text_strips_data_uris():
    hit = {"markdown": "Intro\n![alt](data:image/png;base64,AAAA)\nOutro"}
    text = firecrawl_service.get_markdown_text(hit)
    assert "data:image/png" not in text
    assert "Intro" in text
    assert "Outro" in text
