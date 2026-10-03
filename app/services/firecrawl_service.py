"""Thin HTTP client for the local Firecrawl server (``localhost:3002``).

This module wraps the two Firecrawl endpoints the agent uses:

- ``POST /v1/search`` - web search that returns a list of hits, each already
    carrying a ``markdown`` body (when ``scrapeOptions.formats=["markdown"]`` is
    requested, which is how this client calls it).
- ``POST /v1/scrape`` - scrape a single URL into a single hit with ``markdown``.

Every function returns a ``{status, ...}`` dict and never raises; a network
failure, timeout, or ``success=false`` response is reported as
``{"status": "error", ...}`` so a bad crawl can never crash an agent turn. The
Firecrawl server URL is read from ``settings.firecrawl_base_url`` and is never
surfaced to the model.
"""

import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

Hit = dict[str, object]
HitList = list[Hit]


def _new_client() -> httpx.Client:
    """Build a short-lived httpx client pointed at the local Firecrawl server."""
    return httpx.Client(
        base_url=settings.firecrawl_base_url,
        timeout=settings.firecrawl_timeout_seconds,
    )


def _extract_hits(data: dict[str, object]) -> HitList:
    """Pull the list of hit dicts out of a Firecrawl ``search`` response.

    The live contract is ``{"success": true, "data": [{url, title, ...}]}``; a
    handful of Firecrawl versions nest results under a ``web`` key
    (``{"success": true, "data": {"web": [...]}}``), so handle both shapes.
    """
    if not isinstance(data, dict):
        return []
    payload = data.get("data")
    if isinstance(payload, list):
        return [h for h in payload if isinstance(h, dict)]
    if isinstance(payload, dict):
        web = payload.get("web")
        if isinstance(web, list):
            return [h for h in web if isinstance(h, dict)]
    return []


def _strip_data_uris(text: str) -> str:
    """Remove inline ``![alt](data:...)`` image blocks from Markdown text.

    Firecrawl sometimes embeds base64 image data URIs; dropping those lines
    keeps the stored document free of unreadable binary noise in the vector
    store.
    """
    lines = text.splitlines()
    kept = [ln for ln in lines if "](data:" not in ln]
    return "\n".join(kept).strip()


def get_markdown_text(hit: Hit) -> str:
    """Return the cleaned Markdown body of a search/scrape hit, if present."""
    markdown = hit.get("markdown")
    if not isinstance(markdown, str):
        return ""
    return _strip_data_uris(markdown)


def get_url(hit: Hit) -> str:
    """Return the URL of a search/scrape hit (empty string if missing)."""
    url = hit.get("url")
    return url if isinstance(url, str) else ""


def get_title(hit: Hit) -> str:
    """Return the title of a search/scrape hit (empty string if missing)."""
    title = hit.get("title")
    return title if isinstance(title, str) else ""


def get_description(hit: Hit) -> str:
    """Return the description/snippet of a search/scrape hit, if present."""
    desc = hit.get("description")
    return desc if isinstance(desc, str) else ""


def search(query: str, limit: int = 5) -> dict[str, object]:
    """Run a Firecrawl web search and return a result dict.

    Returns ``{"status": "success", "hits": [...]}`` with the list of hit dicts
    (each carrying ``url``, ``title``, ``markdown``, ...) on success;
    ``{"status": "error", "error": str}`` on a blank/oversized query, a
    non-200/non-json response, or a transport error.
    """
    q = (query or "").strip()
    if not q:
        return {"status": "error", "hits": [], "error": "Query is empty."}
    if len(q) > settings.firecrawl_max_query_length:
        return {"status": "error", "hits": [], "error": "Query is too long."}

    try:
        with _new_client() as client:
            resp = client.post(
                "/v1/search",
                json={
                    "query": q,
                    "limit": max(1, min(limit, settings.firecrawl_max_limit)),
                    "scrapeOptions": {"formats": ["markdown"]},
                },
            )
        if resp.status_code != 200:
            logger.warning("Firecrawl /v1/search returned status %s", resp.status_code)
            return {"status": "error", "hits": [], "error": "Search failed."}
        data = resp.json()
    except httpx.HTTPError as exc:
        logger.warning("Firecrawl search transport error: %s", type(exc).__name__)
        return {"status": "error", "hits": [], "error": "Search failed."}
    except Exception as exc:    # noqa: BLE001 - never leak a raw traceback
        logger.warning("Firecrawl search error: %s", type(exc).__name__)
        return {"status": "error", "hits": [], "error": "Search failed."}

    if not isinstance(data, dict):
        return {"status": "error", "hits": [], "error": "Unexpected response."}
    hits = _extract_hits(data)
    return {"status": "success", "hits": hits}


def scrape(url: str) -> dict[str, object]:
    """Scrape a single URL into one hit with a Markdown body.

    Returns ``{"status": "success", "hit": {...}}`` on success and
    ``{"status": "error", "error": str}`` on a bad URL, non-200 response,
    or transport error.
    """
    target = (url or "").strip()
    # Only accept http(s); reject anything else (no local-path or schemeless
    # scrapes) to keep the surface predictable and avoid accidental fetches of
    # non-web resources.
    if not (target.startswith("http://") or target.startswith("https://")):
        return {"status": "error", "error": "URL must be an http(s) URL."}
    if len(target) > settings.firecrawl_max_query_length:
        return {"status": "error", "error": "URL is too long."}

    body: dict[str, object] = {"url": target, "formats": ["markdown"]}
    try:
        with _new_client() as client:
            resp = client.post("/v1/scrape", json=body)
        if resp.status_code != 200:
            logger.warning("Firecrawl /v1/scrape returned status %s", resp.status_code)
            return {"status": "error", "error": "Scrape failed."}
        data = resp.json()
    except httpx.HTTPError as exc:
        logger.warning("Firecrawl scrape transport error: %s", type(exc).__name__)
        return {"status": "error", "error": "Scrape failed."}
    except Exception as exc:    # noqa: BLE001 - never leak a raw traceback
        logger.warning("Firecrawl scrape error: %s", type(exc).__name__)
        return {"status": "error", "error": "Scrape failed."}

    if not isinstance(data, dict):
        return {"status": "error", "error": "Unexpected response."}
    payload = data.get("data")
    if isinstance(payload, dict):
        # Firecrawl /v1/scrape returns a single page; expose it as a hit.
        return {"status": "success", "hit": payload}
    if isinstance(payload, list) and payload:
        first = payload[0]
        if isinstance(first, dict):
            return {"status": "success", "hit": first}
    return {"status": "error", "error": "No content returned."}
