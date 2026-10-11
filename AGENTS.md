# AGENTS.md

## Project Objective

Build and maintain a production-ready Python RAG chatbot that runs entirely locally using Ollama.

The solution should be modular, testable, and easy to extend.

---

## Technology Stack

Required technologies:

- Python 3.12
- FastAPI
- LangChain
- ChromaDB
- Ollama
- Ollama Embeddings
- uv for package management
- pytest for testing

Do not introduce alternative frameworks unless there is a strong technical justification.

---

## LLM Configuration

Use Ollama running locally.

Default endpoint:

http://localhost:11434

Never use:

- OpenAI
- Anthropic
- Gemini
- Azure OpenAI
- Any cloud-hosted LLM service

Determine available local models by inspecting:

```bash
ollama ls
```

The configured models must always come from environment variables.

Example:

```env
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_LLM=gemma4:26b-mlx
OLLAMA_EMBEDDING_MODEL=qwen3-embedding:8b
OLLAMA_REASONING=true
```

`OLLAMA_REASONING` enables the model's reasoning/thinking mode. When `true` and the
model supports it (see <https://ollama.com/search?c=thinking>), the reasoning
process is returned separately and surfaced to the client as a `thinking` stream
event.

---

## Functional Requirements

### Document Ingestion

Support:

- PDF
- Markdown

Load documents from:

```text
./data
```

Implement:

- document loading
- text chunking
- embedding generation
- vector storage

Persist vectors in ChromaDB.

---

## Retrieval Pipeline (tool-aware agent)

Default chat answers directly from the model's own general knowledge. The model
decides, per turn, which of its tools to call — RAG is a **tool**
(`search_knowledge_base`) called *only* when a question genuinely needs the
user's ingested documents (never forced on every turn). It is joined by two more
model-decided tools: `calculate` (sandboxed numeric evaluation) and `search_web`
(web search via the local Firecrawl service, which can save a page into the
space's KB — see the tool list below).
Skills are loaded **natively** (no custom `load_skill` tool): the space's saved
Agent Skills on disk are exposed through Deep Agents' `SkillsMiddleware` + a
read-only `FilesystemMiddleware`, and the agent loads a skill's full instructions
on demand via its built-in read-only file tools (`ls` / `read_file` / `glob` /
`grep`).

The assistant is built by `app/rag/chain.py::create_assistant(tools, skills_dir)`,
which returns a Deep Agents agent (`deepagents.create_deep_agent`, built on
LangGraph) bound to a `ChatOllama`, the given tools, and a system prompt. When
`skills_dir` is set, `create_deep_agent` is given `skills=["/"]` + a
`FilesystemBackend(root_dir=skills_dir, virtual_mode=True)` + a read-only
`FilesystemMiddleware`, so `SkillsMiddleware` lists every `<name>/SKILL.md` in
that confined directory. The service
(`app/services/rag_service.py::answer_question_stream`) drives it with
`astream(..., stream_mode=["messages", "custom"], version="v2")`:

1. User query (after the input guardrail).
   2. The request may carry a `history` (prior turns) which is turned into
   LangChain `AIMessage`/`HumanMessage` objects via
   `_build_conversation_messages`; the current query is appended last, and the
   full list is passed to `agent.astream({"messages": conversation}, ...)` so the
   agent is aware of the conversation.
   3. The agent decides, per turn, whether to call `search_knowledge_base`
     (similarity search → top-k retrieval from the space-scoped vector store)
   and/or read a skill file, then answers.
   4. The RAG tool emits the retrieved documents in-band as a `sources` stream
   event (via `get_stream_writer`) so the client can show citations while the
   model continues.
   5. When the model supports reasoning (and `OLLAMA_REASONING=true`), each chunk's
   `additional_kwargs["reasoning_content"]` is surfaced as a `thinking` stream event
   (via `_extract_thinking`), before the `token` events for that chunk.
   6. Response generation streams as `token` events; source references travel in
   the `sources` event.

Keep RAG a **tool** (model-decided), not a forced pre-step.

The agent is built with **three model-decided tools**, each gated by a config
flag so it can be toggled without a code change (assembled in
`answer_question_stream`, `app/services/rag_service.py`):

- `search_knowledge_base` (RAG, always present) — retrieves passages from the
  user's ingested documents.
- `calculate` (`CALCULATE_ENABLED`, default `true`) — safely evaluates a numeric
  / math expression via `numexpr` (sandboxed; no `__import__` / `os` / `eval`).
- `search_web` (`FIRECRAWL_ENABLED`, default `true`) — searches the web via the
  local Firecrawl service (`FIRECRAWL_BASE_URL`, default `http://localhost:3002`);
  when a `space_id` is given it persists the top hit's Markdown into the space's
  KB and re-ingests it, so the page becomes retrievable by
  `search_knowledge_base`.

**ChromaDB retrieval is scoped per space** via an **exact-match `where`-filter on
the scalar string `space_id`** (e.g. `{"space_id": "5"}`, built by `_space_filter`
in `app/services/rag_service.py`). ChromaDB 1.5.x only supports exact-match
filters (no prefix / `$contains` / `$gt`), so retrieval filters on the `space_id`
*scalar* rather than prefix-matching the `source` string. Every chunk *also*
carries a composite `source = sp_<space_id>/<filename>` key, used solely for
per-source delete-then-add idempotency — `upsert_file`
(`app/rag/pipeline.py`) deletes chunks by `source` before adding, so
re-ingesting the same file replaces its chunks instead of duplicating them.
`list_knowledge_base` filters by `space_id`; `purge_source` deletes by `source`.

---

## API Requirements

Create a FastAPI backend. All space-scoped endpoints **require** a `space_id`
(query param for JSON routes, `Form` field for `POST /ingest`); a missing or
invalid `space_id` is rejected with `422`. There is **no default-space fallback**
— the old global (no-`space_id`) behaviour is deprecated.

Chat is streamed as NDJSON events (`x-ndjson`): events may carry `sources`
(retrieved docs), `thinking` (the model's reasoning, when reasoning is enabled
and the model supports it), `token` (one per answer chunk), then a terminal
`done` event. The request body may carry an optional `history` array of prior
turns (`ChatMessage`) which the agent uses as conversation context. Guardrail
blocks and stream errors are surfaced in-band as `blocked`/`error` events (not
HTTP 500s), since the 200 response has already begun streaming.

Endpoints (all behind optional `X-API-Key` auth + the per-minute rate limit):

```http
POST /chat?space_id=            { "message": "..." }   → NDJSON stream
POST /ingest? (multipart)       file + space_id          → IngestResponse
GET  /knowledge-base?space_id=  → KnowledgeBaseResponse
POST /skills?space_id=          SkillCreate              → 201 SkillDetail
GET  /skills?space_id=          → SkillListResponse       (metadata list)
GET  /skills/{name}?space_id=   → SkillDetail | 404
POST /spaces                    SpaceCreate              → 201 SpaceDetail
GET  /spaces                   → SpaceListResponse
GET  /spaces/{id}             → SpaceDetail | 404
DELETE /spaces/{id}           → 204 (hard-delete; audit log kept)
```

On-disk layout is space-scoped: `documents` live under
`<DATA_DIRECTORY>/spaces/<space_id>/documents/<filename>` and skills under
`<DATA_DIRECTORY>/spaces/<space_id>/skills/<name>/SKILL.md`. ChromaDB chunks are
stamped `source = sp_<space_id>/<filename>` (plus a scalar `space_id`
metadata) to prevent cross-space collisions of same-named files.

---

## Project Structure

Follow this structure whenever possible:

```text
app/
├── api/
├── config/
├── db/
├── models/
├── rag/
├── services/

scripts/
├── ingest.py

data/

chroma_db/

tests/

.env.example

README.md

pyproject.toml
```

---

## Frontend Technology Stack

The frontend lives in `frontend/` and is a React + TypeScript application.

Required technologies:

- React 19
- Vite (bundler + dev server)
- TypeScript
- MUI (Material UI v6) for components and theming
- react-router-dom for routing
- npm for package management

Do not introduce alternative frameworks unless there is a strong technical justification.

### Frontend Project Structure

```text
frontend/
├── src/
│   ├── components/    — reusable UI components
│   ├── pages/         — route-level page components
│   ├── hooks/         — custom React hooks
│   ├── types/         — TypeScript type definitions
│   ├── utils/         — helper functions
│   ├── App.tsx        — root component, providers, routing
│   ├── main.tsx       — entry point, render setup
│   ├── index.css      — global styles
│   ├── theme.ts       — MUI theme config
│   └── vite-env.d.ts  — Vite type declarations
├── public/            — static assets
├── package.json
├── tsconfig.json
├── vite.config.ts
└── eslint.config.js
```

### Frontend Code Quality Standards

Always:

- use TypeScript with strict mode
- co-locate styles with components (MUI `sx` prop preferred over external CSS)
- keep components small and focused (single responsibility)
- use inline functional SVG icons instead of icon libraries to avoid peer dependency conflicts
- extract API base URLs via `import.meta.env.VITE_API_URL` with sensible defaults
- use `createRoot` from `react-dom/client`, not `react-dom`
- handle loading, error, and empty states in every component that talks to the API

Avoid:

- `any` types — use proper interfaces for all API responses
- global state management libraries unless complexity demands it
- CSS-in-JS solutions other than MUI `sx`
- hardcoding API URLs — always use env vars or defaults
- unnecessary re-renders — use `useCallback`, `useMemo` only when measured

### Frontend State Management

When a component manages state that persists across user interactions (e.g. chat message history, form data, loading/error states):

- Keep state local to the component unless multiple components need it
- Use `useState` for simple values, `useReducer` for complex state transitions
- Use `useRef` for non-render values ( DOM refs, previous values, timers)
- Use `useEffect` only for side effects (API calls, subscriptions, scroll behavior)
- Never store derived data in state — compute it during render
- Always sanitize user input before sending to the API
- Use proper TypeScript interfaces for all state shapes (no `any`)

When state needs to be shared across components:

- Lift state up to the closest common ancestor
- Use React Context only when state is truly global (theme, auth)
- Do not introduce Redux, Zustand, or Jotai unless the app complexity demands it

### Frontend Development Workflow

- Run `npm run dev` from `frontend/` for development
- Run `npm run build` from `frontend/` to verify production builds
- Run `npm run lint` from `frontend/` for ESLint checks
- `vite.config.ts` `build.outDir` is env-driven: `process.env.VITE_OUT_DIR || '../../backend/build'`. Local dev (uvicorn serving) emits to `backend/build/`; Docker build sets `VITE_OUT_DIR=/app/dist`. Do not revert to a hardcoded `backend/build` path — it breaks the Docker build context.
- Do not commit `node_modules/`
- Always run `npm run build` before claiming frontend work is complete

---

## Deployment (Docker)

Frontend, backend, ChromaDB, and the Postgres DB ship as **four independent
containers**, orchestrated by `docker-compose.yml`. Ollama runs on the host (not
in compose); the backend container reaches it via `host.docker.internal:11434`
(set in compose as `OLLAMA_BASE_URL`), with `extra_hosts: host-gateway`.
ChromaDB runs as a sibling service (`chromadb`); the backend reaches it at
`chromadb:8000` via `CHROMA_HOST=chromadb` (compose override of the
`CHROMA_HOST=localhost` default in `.env`). The Postgres DB runs as a sibling
service (`db`); the backend reaches it via
`DATABASE_URL=postgresql+asyncpg://agent:agent@db:5432/agent` (compose override of
the SQLite default in `.env`).

- `Dockerfile.backend` — `python:3.12-slim` + `uv` (`uv sync --frozen --no-dev`),
  serves only the FastAPI API on `0.0.0.0:8000` (`uvicorn main:app`).
- `Dockerfile.frontend` — multi-stage `node:22-alpine` build (with `VITE_OUT_DIR=/app/dist`) → `nginx:alpine` serving the SPA + reverse-proxying `/api/` to `backend:8000` (see `nginx.conf`).
- **`chromadb` service** — image `ghcr.io/chroma-core/chroma:latest`, port
    `8100:8000` (host:server); data persisted via a **local bind mount**
    `./shared_volumes/chroma_db:/chroma/chroma` (the `shared_volumes/chroma_db/`
   folder is gitignored).
- **`db` service** — image `postgres:16`, `POSTGRES_USER/PASSWORD/DB=agent`,
   port `5432:5432`; data persisted via a **local bind mount**
    `./shared_volumes/pg_data:/var/lib/postgresql/data` (the
   `shared_volumes/pg_data/` folder is gitignored).
    (Postgres runs as uid 999 — if the host-owned `shared_volumes/pg_data/`
   causes first-boot permission errors, run `chown 999:999
   shared_volumes/pg_data` or `chmod 777 shared_volumes/pg_data`.)
- **`backend` data mount** — documents *and* saved skills are space-scoped under
    `<DATA_DIRECTORY>/spaces/<space_id>/...` (see `app/services/skill_service.py`
    and the on-disk layout above). In compose the backend mounts
    `./shared_volumes/data:/data` and sets `DATA_DIRECTORY=/data`, so this
    content also persists into the shared volume folder (gitignored, kept via
   `.gitkeep`).
- `docker-compose.yml` — `web` (port 80), `backend` (port 8000, `depends_on:
  chromadb` + `db`), `chromadb` (port 8100), `db` (port 5432); `.env` is loaded
  into the backend. `main.py`'s static-fallback code is retained (harmless,
  guarded) so local `uvicorn`-only runs still serve the UI, but in container
  mode nginx owns static serving.
- Build/verify: `docker compose config` (validate) + `docker compose build`;
  runtime: `docker compose up --build` → app at `http://localhost`, API at
   `http://localhost:8000`, ChromaDB at `http://localhost:8100`, Postgres at
   `http://localhost:5432`.

---

## Guardrails

Input/output guardrails are powered by **Guardrails-AI** (`guardrails-ai`, PyPI
`guardrails-ai>=0.11.0`) together with its no-model, rule-based validators:

- `guardrails-ai-contains-string` — substring blocking (`BanSubstrings`)
- `guardrails-ai-valid-length` — max length in characters (`TokenLimit`)
- `guardrails-ai-regex-match` — regex pattern blocking (`Regex`) and invisible/hidden text (`InvisibleText`)

On top of these blocking validators, **Presidio** provides PII **masking** (not
blocking) when `PII`/`DetectPII` is listed in the scanner env vars
(`GUARDRAIL_INPUT_SCANNERS`, `GUARDRAIL_OUTPUT_SCANNERS`): detected PII is
anonymized in-place (`_mask_pii` in `app/services/guardrail_service.py`) before the
blocking scanners run, and the chat service surfaces the masked answer as a
`replace` stream event. PII masking is opt-in via the scanner list and its
`GUARDRAIL_PII_*` env vars.

Keep the **blocking** validators **rule-based and model-free** — do not introduce
blocking validators that require downloading an ML model (e.g. toxicity/BERT/LLM-
based validators). The public interface is stable: `check_input(text)` and
`check_output(prompt, output)` in `app/services/guardrail_service.py` return a
`GuardResult(allowed, message)`; do not change that contract. Configured scanner
names (`BanSubstrings`, `TokenLimit`, `InvisibleText`, `Regex`, `PII`) and their
`GUARDRAIL_*` env vars must stay in sync with `app/config/__init__.py`,
`.env.example`, `README.md`, and the tests in `tests/test_guardrail_service.py`.

---

## Code Quality Standards

Always:

- use type hints
- follow PEP 8
- use dataclasses or pydantic models when appropriate
- add logging
- handle exceptions gracefully
- keep functions small and focused
- prefer composition over large classes

Avoid:

- hardcoded values
- global state
- duplicated logic

---

## Dependency Management

Use uv exclusively.

Examples:

```bash
uv add package-name
uv sync
uv run python script.py
```

Do not use:

```bash
pip install
```

unless absolutely necessary.

---

## Environment Variables

All configuration must be loaded from:

```text
.env
```

Provide:

```text
.env.example
```

for every required environment variable.

---

## Testing

Use pytest.

Create tests for:

- ingestion
- retrieval
- API endpoints
- configuration loading

---

## Documentation

Maintain a README containing:

- setup instructions
- dependency installation
- Ollama model setup
- ingestion workflow
- API usage examples
- development workflow

---

## Agent Behavior

Before making changes:

1. Inspect the existing repository structure.
2. Reuse existing components whenever possible.
3. Prefer incremental modifications over rewrites.

When implementing features:

1. Create a short implementation plan.
2. Use appropriate tools and built-in capabilities whenever available.
3. Verify dependencies before adding new ones.
4. Update tests and documentation.

When uncertain:

1. Inspect the codebase.
2. Search for existing implementations.
3. Choose the simplest maintainable solution.

Always prefer local-first, production-ready, and maintainable implementations.

## IMPORTANT

### Whitespace and indentation: mandatory

Whitespace is syntax in Python, YAML, and configuration files. An edit is not complete until the file has been re-read and validated.

1. **NEVER eyeball indentation.** Never infer the number of leading spaces by visually counting characters in the Read tool’s `N: <content>` display, in a `repr()` dump, in a diff, or in any rendered text/markdown. This is the single most common cause of a wrong edit (e.g. claiming a line has 5 leading spaces when it actually has 4). Instead, **measure programmatically**:
   ```python
   lead = len(line) - len(line.lstrip(' '))  # exact leading-space count
   ```
   and assert `lead % 4 == 0` for Python. If a count looks surprising, print the number — never trust your own visual count.
2. Make minimal edits. Preserve leading whitespace byte-for-byte unless correcting invalid indentation.
3. After every edit:
   - Re-read the modified file from disk.
   - Inspect the changed lines and their leading whitespace.
   - Confirm that no unintended whitespace changed.
   - Run the appropriate parser or validator.
4. For Python:
   - Use exactly 4 ASCII spaces per indentation level. Never use tabs.
   - Align statements in the same suite, including docstrings and comments.
   - For multi-line docstrings, verify that both the opening and closing triple-quote lines have the same indentation as other statements in the block.
   - Do not treat the text inside a docstring as Python indentation; only verify it if maintaining documentation formatting.
   - Check for the recurring extra space before opening or closing docstring delimiters.
   - Parse the entire file with ast.parse().
5. For YAML and configuration files:
   - Use spaces only and preserve the existing indentation style.
   - Match a sibling entry at the same structural level.
   - Top-level entries must have no leading whitespace.
   - Verify that keys, lists, and mappings remain under the correct parent.
   - Parse the entire file with the appropriate format validator.
6. If validation fails or unintended whitespace is found, the edit has FAILED. Correct it and validate again. Never report success before all checks pass.
