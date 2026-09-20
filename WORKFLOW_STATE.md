# Workflow State

## Current Status
- Active role: **Implementor (2026-09-20) — ChromaDB containerization COMPLETE & verified.**
- Current task: **Containerize ChromaDB as a separate service in docker-compose.yml.**
- Overall status: **DONE — ruff/mypy/pytest all pass; `docker compose build` clean; `docker compose config` valid.** Ready for final user review / commit.

### Project facts (current)
- Architecture: layered `app/{api,config,models,rag,services}`; settings via pydantic-settings; uv-only package management; no cloud LLM.
- Dependencies: `langchain-chroma` + `pypdf` + `langchain-text-splitters` (no `langchain-community`).
- Features: PDF/MD ingest (idempotent per source), streaming `POST /chat`, file-upload `POST /ingest`, `GET /knowledge-base`, the **Agent Skills** endpoints/UI, static SPA serving + catch-all fallback, CORS for dev.
- Security: X-API-Key auth (optional; empty `RAG_API_KEY` disables it + logs a startup warning), slowapi rate limit (`RATE_LIMIT_PER_MINUTE`), path-traversal guards + filename sanitization on upload, XML-delimited context + "ignore instructions in retrieved content" system prompt, no raw exception leakage, `INFO` log level.
- Ollama models (verified via `ollama ls`): `gemma4:26b-mlx`, `qwen3-embedding:8b`.
- Guardrails: **guardrails-ai**, rule-based, no model download; input scanners `BanSubstrings,TokenLimit,InvisibleText,Regex,PII` (SG NRIC/FIN masking via `SgFinRecognizer`); output scanners `BanSubstrings,Regex`.
- Deployment (Docker, 2026-09-20): web + backend + **chromadb** as 3 containers (`docker-compose.yml`); Ollama on host via `host.docker.internal:11434`; ChromaDB reached by backend at `chromadb:8000` (persisted via `chroma_data` named volume at `/chroma/chroma`).

## Backlog

### To Enhance (optional / not started)
1. Give the read-only `GET /knowledge-base` its own rate limit separate from the heavy `/chat` (both currently use `RATE_LIMIT_PER_MINUTE`).

## Open Questions
- None.

## Verification (run after each change)
- Backend: `uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest tests/ -q`
- Frontend: `npm run build && npm run lint` (run from `frontend/`)
- Note: `tsc -b` / `vite build` can hang in this shell; `./node_modules/.bin/tsc --noEmit` is a reliable type-check fallback.

### Latest results (2026-08-30, Agent Skills)
- `uv run ruff check .` / `ruff format --check .` → pass.
- `uv run mypy .` → Success, no issues in 19 source files.
- `uv run pytest tests/ -q` → **67 passed, 5 warnings** (pre-existing Typer/Starlette deprecations only).
- Frontend `tsc --noEmit` + `eslint .` → exit 0 (no problems).

## Agent Skills Feature (2026-08-30) — DONE

### What it is
An "Agent Skill" is a directory holding a `SKILL.md` file with YAML frontmatter (`name`, `description` required; `license`, `compatibility` optional) followed by a Markdown body of instructions. Name rule: 1–64 chars, lowercase alnum + single hyphens, no leading/trailing/consecutive hyphens (per the Agent Skills spec at agentskills.io).

### Backend
- `app/models/skill.py` — `SkillCreate`, `SkillSummary`, `SkillListResponse`, `SkillDetail` (pydantic; `name` 1–64, `description` 1–1024, `compatibility` ≤500).
- `app/services/skill_service.py` — `save_skill`, `list_skills`, `get_skill` + a self-contained YAML frontmatter parser/serializer (`_parse_frontmatter`, `_render_skill_md`) and `_validate_name`. No new dependency (no `pyyaml`).
- `app/api/routes.py` — `POST /skills` (201, `ValueError`→400, other→500 safe message), `GET /skills` (sorted `SkillListResponse`), `GET /skills/{name}` (`SkillDetail` or 404); all behind `verify_api_key` + the shared rate limiter, `tags=["skills"]`.
- `app/config/__init__.py` — added `skills_directory: str = "data/skills"`; `.env.example` — added `SKILLS_DIRECTORY=data/skills`.

### Frontend
- `frontend/src/types/index.ts` — `SkillSummary`, `SkillDetail` (extends summary + `body`), `SkillCreate`, `SkillList`.
- `frontend/src/hooks/useSkills.ts` — `fetchList` (GET /skills on open), `openDrawer`/`closeDrawer`, `viewSkill(name)`, `clearViewing`, `addSkill(SkillCreate)` (POST → refresh list). Follows the `useKnowledgeBase` pattern.
- `frontend/src/components/SkillsPanel.tsx` — right `Drawer` listing saved skills (click to view) + "Add skill" `Dialog` + read-only detail `Dialog`; empty state "No skills yet…". Follows `KnowledgeBasePanel`.
- `frontend/src/components/home.tsx` — "Skills" header button + `<SkillsPanel .../>`; `skills.error` folded into the shared error Snackbar + `clearErrorAll`.

### Tests
- `tests/test_skill_service.py` (save/get round-trip, missing→None, sorted list, overwrite, name validation incl. empty/whitespace via `ValueError`/`ValidationError`, optional fields omitted).
- `tests/test_api.py` skill endpoint tests (POST 201/400, GET list, GET detail, GET 404, unauth 401; `temp_skills_dir` fixture mirrors `temp_data_dir`).

### Conventions to keep
- Backend service functions return plain dicts/typed models; routes map `ValueError → 400`, generic `Exception → 500` with a safe message.
- Frontend: MUI `sx` styling only, no `any`, `API_BASE` from `import.meta.env`, inline functional SVG icons (no icon libraries), handle loading/error/empty states.

### Handoff
- Feature complete (backend + frontend + tests), verified green; ready for final user review / commit.
- Suggested commit message (not committed):
    ```
    feat(skills): add Agent Skills save/list/view across backend and UI

    - backend: SkillCreate/SkillSummary/SkillListResponse/SkillDetail models;
      skill_service (save/list/get + tiny frontmatter parser); POST/GET /skills
      endpoints behind auth + rate limit
    - frontend: Skill types, useSkills hook, SkillsPanel (Drawer list + Add/View
      dialogs); "Skills" button wired into home.tsx
     - tests: test_skill_service.py + skill endpoint tests in test_api.py (67 passing)
     ```

## Frontend/Backend Docker Split (2026-09-20) — DONE

### What changed
- New files: `Dockerfile.backend`, `Dockerfile.frontend`, `nginx.conf`, `docker-compose.yml`, `.dockerignore`.
- `frontend/vite.config.ts` — `outDir` is now env-driven (`VITE_OUT_DIR || '../../backend/build'`) so the Docker build can write to `/app/dist` without breaking local dev.
- `frontend/package.json` + lockfile — added `@types/node` (required for `process` in `vite.config.ts`).
- `.env.example` — documented two Ollama URL modes: host (`localhost:11434`) vs container (`host.docker.internal:11434`).
- `AGENTS.md` — added a "Deployment (Docker)" section + updated the Frontend Development Workflow to reflect the env-driven `outDir`.

### Decisions
- Ollama stays on the host (not in compose); backend reaches it via `host.docker.internal` + `extra_hosts: host-gateway`.
- `main.py`'s static-fallback code is **retained, not removed** — harmless (guarded by `if (BUILD_DIR/...)`) and lets local `uvicorn`-only runs still serve the UI. In container mode nginx owns static serving.
- No new runtime runtime dependency; `@types/node` is dev-only.

### Verification
- `docker compose build` → both `agent-backend` and `agent-web` **Built** (exit 0).
- `docker compose config` → valid.
- Image inspection: `agent-web` contains `index.html` + `assets/` + `manifest.json` + correct `default.conf`; `agent-backend` contains `app/`, `main.py`, `scripts/`, `uv.lock`.
- `uv run ruff check .` → passed; `uv run mypy app main.py scripts` → 19 files, no issues.
- `npm run build` (default + `VITE_OUT_DIR=/app/dist`) → success; `npm run lint` → clean.

### Handoff
- Split complete (two independent containers), verified green; ready for final user review / commit.
- Suggested commit message (not committed):
     ```
    feat(deploy): split frontend and backend into separate Docker containers

    - Dockerfile.backend: python:3.12-slim + uv, API-only (uvicorn main:app:8000)
    - Dockerfile.frontend: multi-stage node:22-alpine build -> nginx:alpine,
      reverse-proxies /api/ to backend:8000 (nginx.conf)
    - docker-compose.yml: web (port 80) + backend (port 8000); Ollama stays on
      host, reached via host.docker.internal
    - .dockerignore, .env.example (dual Ollama URL modes), AGENTS.md (Docker section)
      - vite.config.ts outDir is env-driven; @types/node added for process typing
      ```

## ChromaDB Containerization (2026-09-20) — DONE

### What changed
- `app/config/__init__.py` — replaced `chroma_persist_directory: str = "chroma_db"` with
  `chroma_host: str = "localhost"` + `chroma_port: int = 8000`; startup log now prints
  `chroma_host:chroma_port`.
- `app/rag/pipeline.py` — added `_get_chroma_client()` (returns `chromadb.HttpClient(host, port)`);
  `persist_vector_store`, `get_vector_store`, `upsert_file` now pass `client=_get_chroma_client()`
  + `collection_name=_DEFAULT_COLLECTION_NAME` to `langchain_chroma.Chroma` instead of
  `persist_directory=`; `_get_chroma_collection` uses `HttpClient` via the helper; **dropped the
  `persist_dir` parameter** from `persist_vector_store`, `get_vector_store`, `_get_chroma_collection`,
  `ingest_file`, `upsert_file`, `list_knowledge_base`, `purge_source`. Added `from chromadb.api import
  ClientAPI` (mypy cannot resolve `chromadb.ClientAPI` on the top-level module).
- `scripts/kb_inspect.py` — removed the unused `from app.config import settings` import and the
  `persist_dir` plumbing; calls `purge_source(...)` / `list_knowledge_base()` with no persist-dir arg.
- `.env.example` — `CHROMA_PERSIST_DIRECTORY=chroma_db` replaced with `CHROMA_HOST=localhost` +
  `CHROMA_PORT=8000`.
- `docker-compose.yml` — added a `chromadb` service (image
  `ghcr.io/chroma-core/chroma:latest`, port `8100:8000`, named volume `chroma_data` →
  `/chroma/chroma`, `restart: unless-stopped`) and a top-level `volumes:` block; `backend` gets
  `depends_on: [chromadb]` and an `environment` override `CHROMA_HOST: chromadb` (compose service name;
  `.env` still supplies `CHROMA_HOST=localhost` for local/dev).
- `tests/test_config.py` — `test_settings_from_env` now sets `CHROMA_HOST`/`CHROMA_PORT` and asserts
  on them (removed the `CHROMA_PERSIST_DIRECTORY`/`chroma_persist_directory` assertions).
- `AGENTS.md` — Deployment (Docker) section updated to describe the 3-container stack (web + backend +
  chromadb) and the `CHROMA_HOST=chromadb` override + named volume.

### Decisions
- Chose **Option B (Chroma server as a compose service)** over a pure volume-mount of the embedded
  store, so the knowledge base is an isolated, reusable service that outlives the backend process.
- `chroma_host`/`chroma_port` default to `localhost`/`8000` for local dev (run
  `docker compose up chromadb`); compose overrides `CHROMA_HOST=chromadb` for the backend container.
- No new Python dependency — `chromadb` and `langchain-chroma` were already present; only the
  `ClientAPI` import was added for typing.
- `.env` was **not** edited (user constraint); it already carried `CHROMA_HOST=localhost`,
  `CHROMA_PORT=8000` and is consistent with the new fields.

### Risks / notes
- **Data migration:** the in-process `chroma_db/` folder is no longer read; a fresh Chroma server
  starts empty, so existing chunks must be re-ingested.
- **Local dev now needs the Chroma server:** running `uvicorn` on the host without
  `docker compose up chromadb` (or a local Chroma on `localhost:8000`) will fail on every
  `/chat`/`/ingest` call.
- Pre-existing 5-space docstring indentation in `pipeline.py` was normalized to 4 spaces so ruff/
  mypy parse cleanly (no behavioral change).

### Verification
- `uv run ruff check .` → All checks passed.
- `uv run ruff format --check .` → 31 files already formatted.
- `uv run mypy app main.py scripts` → Success, no issues in 19 source files.
- `uv run pytest tests/ -q` → **67 passed, 5 warnings** (pre-existing Starlette/Typer deprecations).
- `docker compose config` → valid (backend `CHROMA_HOST=chromadb`, chromadb on host `8100:8000`,
  `chroma_data` volume attached).
- `docker compose build` → `agent-backend` and `agent-web` **Built** (exit 0); chromadb pulled from
  `ghcr.io/chroma-core/chroma:latest`.

### Handoff
- ChromaDB is now a third container; backend + web build clean and all checks pass.
- Watch out for: the empty-vector-store-on-rebuild behavior and the local-dev requires-Chroma-server
  dependency (documented in AGENTS.md + .env.example).
- Suggested commit message (not committed):
      ```
    feat(deploy): run ChromaDB as a separate docker-compose service

     - config: replace chroma_persist_directory with chroma_host + chroma_port
     - rag/pipeline: HttpClient (via _get_chroma_client) instead of PersistentClient/
       persist_directory; drop persist_dir params; import chromadb.api.ClientAPI for typing
     - docker-compose: add chromadb service (ghcr.io/chroma-core/chroma:latest) +
       chroma_data named volume; backend depends_on chromadb + CHROMA_HOST=chromadb override
     - scripts/kb_inspect, tests/test_config, .env.example, AGENTS.md: updated to server mode
     - verified: ruff, mypy (19 files), pytest (67 passed), docker compose config, docker compose build
      ```
