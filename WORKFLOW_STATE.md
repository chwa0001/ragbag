# Workflow State

## Current Status
- Active role: Implementor (2026-08-20)
- Current task: convert `POST /chat` from non-streaming (JSON) to **streaming** (token-by-token NDJSON over `StreamingResponse`).
- Overall status: **Green.** Streaming (service + route + frontend) done; the previously-flagged backend ruff/mypy failures are now resolved — `ruff check`/`ruff format --check`/`mypy` (17 files) all pass, `pytest` → **53 passed**, frontend `tsc --noEmit` + `eslint` clean.

## Streaming Conversion (2026-08-19)
### Planner
- Goal: stream LLM tokens to the client instead of returning one JSON body.
- Transport: **NDJSON** via FastAPI `StreamingResponse` (`media_type=application/x-ndjson`; one JSON object per line). Chosen over SSE for simpler, robust parsing in `fetch` + `getReader`/`TextDecoder`.
- Event contract (one JSON object per line):
   - `{"type":"sources","sources":[SourceDoc,...]}` — emitted first (known before generation).
   - `{"type":"token","content":"..."}` — per LLM chunk, emitted as generated.
   - `{"type":"blocked","message":"..."}` — emitted when an output/input guardrail blocks; **overwrites** the in-flight message content (final displayed text is the safe message even though tokens were streamed).
   - `{"type":"error","message":"..."}` — in-band error (streaming means no HTTP 500 after 200).
   - `{"type":"done"}` — terminal, marks the message non-streaming.
- Guardrail strategy: **input guard pre-stream (full check); output guard after generation on the full accumulated text, emitted as a `blocked` event that overwrites content.** (Default output scanners are `BanSubstrings,Regex` — no PII masking on output by default; PII-on-output would need whole-text and is not handled incrementally.)
- Keep `answer_question` (sync, `invoke`) for backward compatibility + existing `test_rag_service.py`; add `answer_question_stream` (async generator) used by the route. Shared prep (input guard + store load + retrieval + context + sources) factored into one helper to avoid duplication.
- `chain.py`: **no change** — `OllamaLLM` already has `_astream`/`astream`; `chain.astream(...)` streams.

### Debater
- Confirmed: NDJSON over SSE for parse simplicity. Guardrail-overwriting-content on `blocked` preserves output-guard semantics under streaming. Keeping `answer_question` avoids breaking `test_rag_service.py`. Surgical: only the chat path + its tests + README + FE.

### Implementor
- (in progress)

### Frontend streaming client (2026-08-19)
- `frontend/src/types/index.ts` — added a `ChatEvent` union type mirroring the NDJSON event contract (`sources`/`token`/`blocked`/`replace`/`error`/`done`).
- `frontend/src/hooks/useChat.ts` — rewrote `sendMessage` to consume the NDJSON stream via `fetch` + `ReadableStream` reader + `TextDecoder`, parsing line-by-line (handles partial UTF-8 chunks across reads). Seeds an empty assistant bubble and patches it in place: `token` appends, `sources` sets sources, `blocked`/`replace`/`error` overwrite content. Removed the old `response.json()` path.
- `frontend/src/components/MessageBubble.tsx` — assistant bubble shows a `CircularProgress` typing indicator while `content === ''`, else renders text.
- `frontend/src/components/home.tsx` — removed the now-redundant standalone "thinking" spinner (the empty assistant bubble shows it instead); dropped the unused `SmartToyIcon` import and `robotAvatarBg` const.
- Decisions: keep the public `useChat` return shape unchanged so `home.tsx`/consumers need no other change; in-place patching of the seeded assistant message gives live token-by-token rendering.
- Verification (frontend, clean): `npm run build` (tsc + vite → `backend/build/`) passes; `npm run lint` passes (0 problems).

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
- Frontend: `npm run build && npm run lint`   (run from `frontend/`)
- Live (optional, requires Ollama): see "To Enhance" #2.

### Backend Verification (2026-08-19, streaming pass)
- `uv run pytest tests/test_rag_service.py tests/test_api.py -q` → **25 passed, 5 warnings** (Typer/Starlette deprecations only). Covers `answer_question_stream` (success, input-blocked, no-vector-store, output-replaced-by-PII-mask, output-blocked) and the streaming `/api/v1/chat` route.

### Backend Verification (2026-08-30, SG-FIN PII change)
- Change under test: default `guardrail_input_scanners` now `BanSubstrings,TokenLimit,InvisibleText,Regex,PII` (`app/config/__init__.py`); `SgFinRecognizer` registered on the Presidio analyzer (`app/services/guardrail_service.py`).
- Fixed a stray `2` typo left in `guardrail_service.py` from the in-progress edit, and re-sorted the new import (ruff I001).
- Synced `.env.example` and `README.md` `GUARDRAIL_INPUT_SCANNERS` to the new default (AGENTS.md requires config/env/README/tests in sync).
- Added 2 tests: `test_check_input_masks_sg_nric` (`S1234567J`) and `test_check_input_masks_sg_fin` (`T9876543K`), asserting both mask to `<SG_NRIC_FIN>`.
- Manual PII round-trip (real Presidio, en NLP): NRIC `S1234567J` and FIN `T9876543K` both masked to `<SG_NRIC_FIN>`; recognizer loads as `SgFinRecognizer`.
- `uv run ruff check .` → All checks passed.
- `uv run ruff format --check .` → 28 files already formatted.
- `uv run mypy .` → Success, no issues in 17 source files.
- `uv run pytest tests/ -q` → **55 passed, 5 warnings** (pre-existing Typer/Starlette deprecations only; was 53, +2 new SG-FIN tests).

### Backend Verification (2026-08-20, green — all prior failures resolved)
- `uv run ruff check .` → **All checks passed** (fixed: unsorted imports in `tests/test_api.py`; 3 long lines in `tests/test_rag_service.py`; `ruff format` normalized 5-space indentation in `tests/test_rag_service.py`, `app/config/__init__.py`, `app/services/rag_service.py`).
- `uv run ruff format --check .` → **28 files already formatted**.
- `uv run mypy .` → **Success: no issues in 17 source files** (fixed 5 errors — see below).
- `uv run pytest tests/ -q` → **53 passed, 5 warnings** (Typer/Starlette deprecations only).
- **mypy fixes applied (3 files):**
   - `app/rag/pipeline.py` — `_COSINE_CONFIG` now typed `CreateCollectionConfiguration` (imported from `chromadb.api.collection_configuration`, which avoids the strict-mode implicit-re-export error); used by `persist_vector_store`, `get_vector_store`, `upsert_file`.
   - `app/services/guardrail_service.py:129` — `AnonymizerEngine()` annotated `# type: ignore[no-untyped-call]` (Presidio ships no `.pyi` stubs), matching the existing `# type: ignore[import-untyped]` convention for guardrails imports.
   - `app/services/guardrail_service.py:226` — `anonymizer.anonymize(analyzer_results=...)` annotated `# type: ignore[arg-type]` (known Presidio quirk: analyzer vs anonymizer `RecognizerResult` are structurally identical but from incompatible modules).
- **Frontend (no files changed this session; state unchanged from 2026-08-19):**
   - `./node_modules/.bin/tsc --noEmit` → exit 0 (no type errors).
   - `./node_modules/.bin/eslint .` → exit 0 (no problems).
   - Note: `tsc -b` / `vite build` hang in this shell environment (project-reference build); a direct `tsc --noEmit` confirms the code type-checks.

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
