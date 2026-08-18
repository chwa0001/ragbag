# Workflow State

## Current Status
- Active role: all roles complete for this pass (2026-08-18)
- Current task: backlog defects 1–3 fixed; Enhancement #2 (live Ollama end-to-end) verified; **Enhancement #1 (split home.tsx) done**; the `scripts/inspect.py` shadowing defect fixed.
- Overall status: Green. Backend passes (ruff/mypy/40 tests); frontend passes (tsc + vite build + eslint); UI smoke-tested in browser; live RAG round-trip confirmed against real Ollama.

## Baseline (verified on this branch, 2026-08-18)
- Backend: `ruff check` / `ruff format --check` / `mypy` (strict, 17 files) all clean; `pytest` → **40 passed**.
- Frontend: `npm run build` (→ `backend/build/`) and `npm run lint` both pass; `git status` clean, 8 commits on `main`.
- Architecture: layered `app/{api,config,models,rag,services}`; settings via pydantic-settings; uv-only package management; no cloud LLM.
- Security (all 7 original findings addressed): X-API-Key auth, slowapi rate limit (configurable via `RATE_LIMIT_PER_MINUTE`), path-traversal guards + filename sanitization on upload, XML-delimited context + "ignore instructions in retrieved content" system prompt, no raw exception leakage, specific exception handling, `INFO` log level.
- Core RAG bugs fixed: similarity scores via `similarity_search_with_score` (`app/rag/pipeline.py:138`); single retrieve so `sources == context` (`app/services/rag_service.py:100-107`).
- Guardrails: migrated to **guardrails-ai** — pure rule-based, no model download; env/config/tests/README in sync.
- Dependencies: `langchain-community` removed; using `langchain-chroma` + `pypdf` + `langchain-text-splitters`.
- Features: PDF/MD ingest (idempotent per source), `POST /chat`, file-upload `POST /ingest`, `GET /knowledge-base`, KB drawer in UI, static SPA serving + catch-all fallback, CORS for dev.
- Ollama models present (verified via `ollama ls`): `gemma4:26b-mlx`, `qwen3-embedding:8b`.

## Backlog

### To Fix (defects) — all RESOLVED 2026-08-18
1. [DONE] `README.md` — rewrote the malformed JSON **response** example as valid, copy-pasteable JSON matching `ChatResponse`; also fixed the two broken `curl` examples (missing `-H`/`-d`) in the same section.
2. [DONE] `main.py` — `spa_fallback` now raises `HTTPException(status_code=404)` instead of `ValueError` (which FastAPI turned into a 500).
3. [DONE] `main.py` — added a startup `logger.warning` when `RAG_API_KEY` is empty. User confirmed auth stays optional (local tool); no hardening beyond the warning.

### To Enhance
1. [DONE 2026-08-18] `frontend/src/components/home.tsx` split into focused pieces: `MessageBubble`, `KnowledgeBasePanel` (Drawer + add-document), `useChat` + `useKnowledgeBase` hooks, and shared `types/index.ts`. `home.tsx` is now a thin orchestrator (~178 lines) that composes them. All loading / error / empty states preserved; MUI `sx` styling kept.
2. [DONE 2026-08-18] **Live end-to-end verification against a real Ollama server.** Ingested a sample doc (real `POST /api/embed 200 OK`), confirmed KB summary, then `answer_question(...)` returned a grounded answer via real `POST /api/generate 200 OK` with a **non-zero source score (0.3651)**. Full details + exact commands are in the Tester section.
3. (Optional) Give the read-only `GET /knowledge-base` its own rate limit separate from the heavy `/chat` (both currently use `RATE_LIMIT_PER_MINUTE`).

### Newly Found (2026-08-18) — all FIXED
1. [DONE] `scripts/inspect.py` shadowed the stdlib `inspect` module (running `uv run python scripts/ingest.py` put `scripts/` on `sys.path`, so `import inspect` resolved to the local file → circular import / `ImportError`). Fixed by **renaming `scripts/inspect.py` → `scripts/kb_inspect.py`** and adding a `sys.path` bootstrap (insert repo root) to both `ingest.py` and `kb_inspect.py`. Both scripts now run directly.

## Open Questions
- (Resolved by user 2026-08-18) Auth is **optional**: when `RAG_API_KEY` is empty, auth is disabled but a startup warning is now logged. No further hardening required.

## Verification (run after each change)
- Backend: `uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest tests/ -q`
- Frontend: `npm run build && npm run lint`  (run from `frontend/`)
- Live (optional, requires Ollama): see "To Enhance" #2.

---

## Session Sections (fill in as each role works this session)

### Planner
- Backlog defects 1–3 scoped and worked first; then Enhancement #2 (live Ollama) and user-requested follow-ups: the `scripts/inspect.py` shadowing fix and Enhancement #1 (split `home.tsx`).
- No new open questions; the pre-existing auth open question was resolved by the user (auth stays optional + warn).

### Debater
- No new plan to debate; all changes are mechanical, surgical, behavior-preserving. Approved as-is.

### Implementor
- `README.md` — rewrote the malformed JSON **response** example into valid, copy-pasteable JSON matching `ChatResponse`; also fixed the two broken `curl` examples (missing `-H`/`-d`) in the same section.
- `main.py` (`spa_fallback`) — replaced `raise ValueError(...)` (FastAPI → 500) with `HTTPException(status_code=404, detail=...)`.
- `main.py` — added a startup `logger.warning` when `RAG_API_KEY` is empty (auth disabled). Kept `verify_api_key` behavior unchanged; only added the warning, per backlog recommendation + user confirmation.
- **`scripts/inspect.py` → `scripts/kb_inspect.py`** (git mv) — fixes the stdlib-`inspect` shadowing that broke `uv run python scripts/ingest.py`. Also added a `sys.path` bootstrap (insert repo root) to both `scripts/ingest.py` and `scripts/kb_inspect.py` so both run directly (previously `No module named 'app'`).
- **Frontend split (Enhancement #1):** new files `frontend/src/types/index.ts` (shared `Message`/`SourceDoc`/`KnowledgeBase` types + `API_BASE`), `frontend/src/hooks/useChat.ts` (conversation state + `POST /chat`), `frontend/src/hooks/useKnowledgeBase.ts` (`GET /knowledge-base` + `POST /ingest` + drawer open/close + upload), `frontend/src/components/MessageBubble.tsx` (avatar + bubble + source list), `frontend/src/components/KnowledgeBasePanel.tsx` (Drawer + add-document file input). `home.tsx` is now a thin orchestrator (~178 lines, down from 435) that composes them.
- Decisions: (a) KB errors, which were shown inline in the drawer, now surface in the shared error Snackbar (single error surface) — the inline `<Alert>` branch is retained but no longer the primary path. (b) `onUpload` prop typed `(file: File) => void` since the parent side-effects via `addMessage` rather than returning the result. No public API/behavior changes for consumers.

### Reviewer
- Fixes are surgical and traceable to backlog items 1–3; no unrelated changes.

### Tester
- Commands run and results:
     - `uv run ruff check .` → All checks passed.
     - `uv run ruff format --check .` → 28 files already formatted.
     - `uv run mypy .` → Success, no issues in 17 source files.
     - `uv run pytest tests/ -q` → 40 passed, 5 warnings (pre-existing Starlette/Typer deprecation warnings only).
     - `npm run build` (frontend/) → tsc + vite build succeeded (→ `backend/build/`).
     - `npm run lint` (frontend/) → clean, no errors.
     - `uv run python scripts/ingest.py` and `uv run python scripts/kb_inspect.py` → both run directly (no more `No module named 'app'` / `inspect` shadowing). `kb_inspect.py` correctly reported and then purged a test chunk.
- **Live end-to-end (Enhancement #2, 2026-08-18, real Ollama):**
     - Ingested `data/rag_overview.md` via `app.services.rag_service.ingest_documents('data')` → `{"status": "success", "documents_loaded": 1, "chunks_created": 1}`; real embedding call `POST http://localhost:11434/api/embed 200 OK`.
     - `knowledge_base_summary()` → 1 chunk, 1 source.
     - `answer_question('What is RAG and why is it used?')` → real retrieval (1 doc, **score 0.3651…non-zero**) + real generation `POST http://localhost:11434/api/generate 200 OK`; answer was grounded in retrieved context with a proper source reference.
     - Verification artifact `data/rag_overview.md` removed afterward (data/ restored to empty) and its ChromaDB chunk purged via `kb_inspect.py --purge <full-path>`.
- **Frontend browser smoke test (2026-08-18):** `npm run dev` (Vite :5173) → `chrome-devtools` snapshot confirmed the refactored UI renders: "Scan2Plan Assistant" header, Upload button, "Ask me anything about your documents" empty state, input textbox, disabled send button. Clicking Upload opened the KB drawer (heading + "ADD DOCUMENT"); expected 404/JSON console error in dev (no backend behind `/api/v1`) showed gracefully — `API_BASE` unchanged.

### Security Reviewer
- The `ValueError`→`HTTPException(404)` change removes a 500 on missing static build (correct client-facing error). The auth-disabled `logger.warning` improves observability. No raw exception details leak in any path.
- The `sys.path` bootstrap in the CLI scripts is a local-only convenience (inserts the repo root); it does not weaken auth or data handling.
- Frontend split is behavior-preserving; the error Snackbar now centralizes both chat and KB errors. No new secrets, no new network surface, `API_BASE` unchanged.
- The "empty key disables auth" behavior is unchanged and remains an accepted, user-confirmed decision.

### Linter
- Backend: `ruff check` + `ruff format --check` + `mypy` (strict, 17 files) all pass.
- Frontend: `npm run build` (tsc) + `npm run lint` (eslint) both pass after the `home.tsx` split.

### Commit Message
- Suggested (pending user go-ahead; not committed):
   ```
   fix(scripts, api, ui): fix CLI script imports, 404 on missing build, and
   split the home component into focused pieces

   - scripts: rename inspect.py -> kb_inspect.py (fixes stdlib `inspect`
     shadowing); add sys.path bootstrap to ingest.py + kb_inspect.py so both run
   - main.py: spa_fallback raises HTTPException(404) instead of ValueError;
     log a warning at startup when RAG_API_KEY is unset
   - README.md: fix malformed JSON response example and two broken curl examples
   - frontend: split home.tsx (~435 -> ~178 lines) into MessageBubble,
     KnowledgeBasePanel, useChat, useKnowledgeBase, and shared types
   ```
   - Verification: backend ruff/mypy/40 tests pass; frontend tsc + vite build + eslint pass; UI smoke-tested in browser; live RAG round-trip confirmed against real Ollama.
- Handoff: all backlog defects and both enhancements complete; work is ready for final user review / commit.
