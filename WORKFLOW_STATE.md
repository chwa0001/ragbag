# Workflow State

## Current Status (2026-09-26 hotfix)
- **Fix: backend fails to connect to Postgres on container startup.** Root cause
  was `backend` using plain `depends_on: [db]`, which only waits for the `db`
  container to *start*, not for Postgres to finish initialising/accept connections.
  `init_db()` (main.py:32 → app/db/session.py:42) then opened a connection before
  Postgres was ready → startup crashed. Fix in `docker-compose.yml`:
  - Added a `healthcheck` to the `db` service
  (`pg_isready -U agent -d agent`).
  - Changed `backend.depends_on` to map form: `db: condition: service_healthy`
    (and `chromadb: condition: service_started`).
  - Re-normalised the file indentation (was malformed, `docker compose config`
    failed to parse). `docker compose config` now validates (4 services).
- Status below (2026-09-25):
## Current Status
- **All 5 steps complete and verified (2026-09-25).** The tenant-space +
  transaction schema is built and fully wired through the pipeline, skill
  service, API routes, and Docker.
- Backend green: `uv run ruff check .`, `uv run ruff format --check .`
  (only pre-existing `AGENTS.md` would reformat), `uv run mypy app/` (20 files),
  `uv run pytest tests/ -q` → **81 passed**.
- Frontend green (run from `frontend/`): `npm run build`, `npm run lint`,
  `./node_modules/.bin/tsc --noEmit` all exit 0.
- Docker: `docker compose config` → valid (4 services + both local bind mounts).
  `docker compose build` could not be run here (network `DeadlineExceeded`
  pulling base images) — environment limitation, not a config/code error.

## Project facts (current)
- Architecture: layered `app/{api,config,db,models,rag,services}`; settings via
  pydantic-settings; uv-only package management; no cloud LLM.
- Dependencies: `langchain-chroma` + `pypdf` + `langchain-text-splitters`
  (no `langchain-community`); `sqlalchemy[asyncio]` + `aiosqlite` + `asyncpg`
  for the async DB layer.
- Features: PDF/MD ingest (idempotent per source), streaming `POST /chat`
  (NDJSON), file-upload `POST /ingest`, `GET /knowledge-base`, Agent Skills
  endpoints/UI, space (tenant) CRUD, static SPA serving + catch-all fallback,
  CORS for dev.
- Security: optional `X-API-Key` auth (empty `RAG_API_KEY` disables it + logs a
  startup warning), slowapi per-minute rate limit, path-traversal guard +
  filename sanitization on upload, XML-delimited context + "ignore instructions
  in retrieved content" system prompt, no raw exception leakage, `INFO` log level.
- Ollama models (verified via `ollama ls`): `gemma4:26b-mlx`,
  `qwen3-embedding:8b`.
- Guardrails: **guardrails-ai**, rule-based, no model download; input scanners
  `BanSubstrings,TokenLimit,InvisibleText,Regex,PII` (SG NRIC/FIN masking via
  `SgFinRecognizer`); output scanners `BanSubstrings,Regex`.
- Deployment (Docker): web + backend + chromadb + db as 4 containers
  (`docker-compose.yml`); Ollama on host via `host.docker.internal:11434`;
  ChromaDB at `chromadb:8000`; Postgres at `db:5432`. Both data stores persist
   via **local bind mounts** to gitignored folders under `shared_volumes/`:
   `./shared_volumes/chroma_db:/chroma/chroma` and
   `./shared_volumes/pg_data:/var/lib/postgresql/data`. Documents + saved
   skills (space-scoped under `<DATA_DIRECTORY>/spaces/<id>/...`) persist via a
   backend bind mount `./shared_volumes/data:/data` with `DATA_DIRECTORY=/data`
   (compose override of the local `data` default).

## Tenant-space + transaction schema (`app/db`, 6 tables)
A "space" (tenant) scopes uploaded documents and saved Agent Skills. An
append-only `transactions` audit log (with field-level changes) survives hard
deletion of the entity and its space.

### Locked decisions
- Engine: **SQLite by default** (local/dev/test, `aiosqlite`) → **PostgreSQL**
  for Docker (`asyncpg`), selected via `DATABASE_URL`.
- Identity: **single user, many spaces** (no accounts table).
- "Transaction" = **both**: current-state tables + append-only audit log.
- Skill `name` is **unique within a space** (same name allowed in two spaces).
- Files on disk live under the space folder:
  - documents: `<DATA_DIRECTORY>/spaces/<space_id>/documents/<filename>`
  - skills: `<DATA_DIRECTORY>/spaces/<space_id>/skills/<name>/SKILL.md`
- ChromaDB chunk `source` is **space-scoped** as
  `sp_<space_id>/<filename>` (plus a scalar `space_id` metadata), preventing
  cross-space collisions of same-named files.
- A skill **edit** (save) creates a new `skill_versions` row (full history).
- Audit changes are **field-level** (not full snapshots) via `transaction_changes`.
- Deletion is **hard** (entity + files + ChromaDB chunks removed) but the
  `transactions` audit log is **never purged** — even on space delete.

### Tables (6, SQLAlchemy 2.0 async — `app/db/models.py`)
1. `spaces(id, name[unique], description, created_at, updated_at, is_deleted)`
2. `documents(id, space_id→spaces, filename, file_path, size_bytes, mime_type,
   content_hash, chroma_source, created_at, updated_at, UNIQUE(space_id, filename))`
3. `skills(id, space_id→spaces, name, description, body, license, compatibility,
   skill_dir, current_version, version_count, created_at, updated_at,
   UNIQUE(space_id, name))`
4. `skill_versions(id, skill_id→skills, version, description, body, license,
   compatibility, created_at)`
5. `transactions(id, space_id→spaces[SET NULL, nullable], action, entity_type,
   entity_id, actor, created_at)`
6. `transaction_changes(id, transaction_id→transactions, field, old_value,
   new_value)`

### DB layer + config
- `app/db/` package: `__init__.py`, `models.py`, `session.py` (async engine +
  `get_session()` FastAPI dependency + `init_db()`).
- `app/config/__init__.py`: `database_url` setting (default
  `sqlite+aiosqlite:///./data/agent.db`).
- `main.py`: `init_db()` is called in the lifespan startup so the schema is
  created on boot (SQLite dev + Postgres Docker).
- `.env.example`: `DATABASE_URL` documented (Docker overrides to Postgres).
- Deps (`uv add`): `sqlalchemy[asyncio]`, `aiosqlite`, `asyncpg`, `greenlet`.

### Wiring (current, all complete)
- `app/rag/pipeline.py`: `load_file` stamps both `source`
  (`sp_<id>/<file>`) and scalar `space_id` on every chunk; `search_vector_store`
  forwards a ChromaDB `filter`; `list_knowledge_base(space_id)` is space-scoped
  and strips the `sp_<id>/` prefix via `_strip_space_prefix`.
- `app/services/rag_service.py`: `space_id` threaded through
  `answer_question` / `answer_question_stream` (pass
  `filter={"space_id": str(space_id)}`) and `knowledge_base_summary`.
- `app/services/skill_service.py`: `save_skill` / `list_skills` / `get_skill`
  are async + DB-backed (upsert `Skill`, append `SkillVersion`, record a
  `Transaction` + `TransactionChange` for only the changed audited fields); files
  written under the space folder.
- `app/services/space_service.py`: `create_space` / `list_spaces` / `get_space`
  / `delete_space` (hard delete of files + ChromaDB chunks + child rows, keeps
  the `transactions` audit rows; uses bulk `sqlalchemy.delete(...)` to avoid the
  async lazy-load `MissingGreenlet`).
- `app/api/routes.py`: `/chat` + `/knowledge-base` take `space_id`; `/ingest`
  stores under the space documents dir with a path-traversal guard + persists a
  `Document` row; the 3 `/skills` routes and the 4 `/spaces` CRUD routes are all
  space-scoped, behind `verify_api_key` + the rate limiter.
- ChromaDB 1.5.9 caveat: only exact-match where-filters (`$eq`/bare) work;
  `Collection.count(where=...)` is unsupported, so `total` is summed during
  pagination.

### Backward-compat note
- `space_id` is **REQUIRED** on the space-scoped endpoints: `POST /chat`
  (query), `GET /knowledge-base` (query), `POST /ingest` (multipart `Form`), and
  the 3 `/skills` routes (query). A missing/invalid `space_id` → `422`.
- The old global (no-`space_id`) behaviour is **deprecated with NO
  default-space fallback**. Any pre-space caller must send `space_id` or the
  request fails with `422`.
- The current frontend threads `space_id`: `home.tsx` holds `selectedSpaceId`
  (auto-defaults to the first space, blocks send until a space is selected);
  `useChat` / `useKnowledgeBase` / `useSkills` all send `?space_id=` (with
  `space_id` on the ingest form); `SpaceSelector` lets the user select or create
  a space.

## Backlog
### To Enhance (optional / not started)
1. Give the read-only `GET /knowledge-base` its own rate limit separate from the
   heavy `/chat` (both currently use `RATE_LIMIT_PER_MINUTE`).

## Open Questions
- None (design fully locked with user on 2026-09-21).

## Verification (run after each change)
- Backend: `uv run ruff check . && uv run ruff format --check . && uv run mypy app/ && uv run pytest tests/ -q`
- Frontend: `npm run build && npm run lint` (run from `frontend/`)
- Docker: `docker compose config` (validate)
- Note: `tsc -b` / `vite build` can hang in this shell; `./node_modules/.bin/tsc --noEmit` is a reliable type-check fallback.
- ⚠️ Async caveat: do NOT lazy-load relationships in async code (raises
  `MissingGreenlet`); always eager-load with `selectinload()`.
