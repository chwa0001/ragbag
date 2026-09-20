# Workflow State

## Current Status
- Active role: **Implementor (2026-09-20) — Frontend/Backend Docker split COMPLETE & verified.**
- Current task: **Split frontend and backend into two independent containers** for deployment.
- Overall status: **DONE — both images build clean; verified via `docker compose build` + image inspection.** Ready for final user review / commit.

### Project facts (current)
- Architecture: layered `app/{api,config,models,rag,services}`; settings via pydantic-settings; uv-only package management; no cloud LLM.
- Dependencies: `langchain-chroma` + `pypdf` + `langchain-text-splitters` (no `langchain-community`).
- Features: PDF/MD ingest (idempotent per source), streaming `POST /chat`, file-upload `POST /ingest`, `GET /knowledge-base`, the **Agent Skills** endpoints/UI, static SPA serving + catch-all fallback, CORS for dev.
- Security: X-API-Key auth (optional; empty `RAG_API_KEY` disables it + logs a startup warning), slowapi rate limit (`RATE_LIMIT_PER_MINUTE`), path-traversal guards + filename sanitization on upload, XML-delimited context + "ignore instructions in retrieved content" system prompt, no raw exception leakage, `INFO` log level.
- Ollama models (verified via `ollama ls`): `gemma4:26b-mlx`, `qwen3-embedding:8b`.
- Guardrails: **guardrails-ai**, rule-based, no model download; input scanners `BanSubstrings,TokenLimit,InvisibleText,Regex,PII` (SG NRIC/FIN masking via `SgFinRecognizer`); output scanners `BanSubstrings,Regex`.
- Deployment (Docker, 2026-09-20): frontend + backend split into two containers (`docker-compose.yml`); Ollama stays on the host, reached from the backend via `host.docker.internal:11434`.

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
