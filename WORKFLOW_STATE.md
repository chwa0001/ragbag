# Workflow State

## Current Status
- Active role: **Idle — all work complete, verified, and ready for final user review / commit.**
- Current task: **None — all tracked tasks are done.**
- Overall status: **DONE — ruff/mypy/pytest all pass; `docker compose build` clean; `docker compose config` valid.**

## Project facts (current)
- Architecture: layered `app/{api,config,models,rag,services}`; settings via pydantic-settings; uv-only package management; no cloud LLM.
- Dependencies: `langchain-chroma` + `pypdf` + `langchain-text-splitters` (no `langchain-community`).
- Features: PDF/MD ingest (idempotent per source), streaming `POST /chat`, file-upload `POST /ingest`, `GET /knowledge-base`, Agent Skills endpoints/UI, static SPA serving + catch-all fallback, CORS for dev.
- Security: X-API-Key auth (optional; empty `RAG_API_KEY` disables it + logs a startup warning), slowapi rate limit (`RATE_LIMIT_PER_MINUTE`), path-traversal guards + filename sanitization on upload, XML-delimited context + "ignore instructions in retrieved content" system prompt, no raw exception leakage, `INFO` log level.
- Ollama models (verified via `ollama ls`): `gemma4:26b-mlx`, `qwen3-embedding:8b`.
- Guardrails: **guardrails-ai**, rule-based, no model download; input scanners `BanSubstrings,TokenLimit,InvisibleText,Regex,PII` (SG NRIC/FIN masking via `SgFinRecognizer`); output scanners `BanSubstrings,Regex`.
- Deployment (Docker): web + backend + chromadb as 3 containers (`docker-compose.yml`); Ollama on host via `host.docker.internal:11434`; ChromaDB reached by backend at `chromadb:8000` (persisted via `chroma_data` named volume at `/chroma/chroma`).

## Backlog

### To Enhance (optional / not started)
1. Give the read-only `GET /knowledge-base` its own rate limit separate from the heavy `/chat` (both currently use `RATE_LIMIT_PER_MINUTE`).

## Open Questions
- None.

## Verification (run after each change)
- Backend: `uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest tests/ -q`
- Frontend: `npm run build && npm run lint` (run from `frontend/`)
- Note: `tsc -b` / `vite build` can hang in this shell; `./node_modules/.bin/tsc --noEmit` is a reliable type-check fallback.
