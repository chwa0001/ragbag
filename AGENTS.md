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
```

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

## Retrieval Pipeline

Implement:

1. User query
2. Similarity search
3. Top-k retrieval
4. Context injection
5. Response generation

Return source references together with responses.

---

## API Requirements

Create a FastAPI backend.

Required endpoint:

```http
POST /chat
```

Request:

```json
{
  "message": "What is RAG?"
}
```

Response:

```json
{
  "answer": "...",
  "sources": [...]
}
```

---

## Project Structure

Follow this structure whenever possible:

```text
app/
├── api/
├── config/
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

Frontend, backend, and ChromaDB ship as **three independent containers**,
orchestrated by `docker-compose.yml`. Ollama runs on the host (not in compose);
the backend container reaches it via `host.docker.internal:11434` (set in
compose as `OLLAMA_BASE_URL`), with `extra_hosts: host-gateway`. ChromaDB runs
as a sibling service (`chromadb`); the backend reaches it at
`chromadb:8000` via `CHROMA_HOST=chromadb` (compose override of the
`CHROMA_HOST=localhost` default in `.env`).

- `Dockerfile.backend` — `python:3.12-slim` + `uv` (`uv sync --frozen --no-dev`),
  serves only the FastAPI API on `0.0.0.0:8000` (`uvicorn main:app`).
- `Dockerfile.frontend` — multi-stage `node:22-alpine` build (with `VITE_OUT_DIR=/app/dist`) → `nginx:alpine` serving the SPA + reverse-proxying `/api/` to `backend:8000` (see `nginx.conf`).
- **`chromadb` service** — image `ghcr.io/chroma-core/chroma:latest`, port
  `8100:8000` (host:server), named volume `chroma_data` mounted at
  `/chroma/chroma` so the knowledge base persists across rebuilds.
- `docker-compose.yml` — `web` (port 80), `backend` (port 8000, `depends_on:
  chromadb`), `chromadb` (port 8100); `.env` is loaded into the backend.
  `main.py`'s static-fallback code is retained (harmless, guarded) so local
  `uvicorn`-only runs still serve the UI, but in container mode nginx owns
  static serving.
- Build/verify: `docker compose build`; runtime: `docker compose up --build` →
  app at `http://localhost`, API at `http://localhost:8000`, ChromaDB at
  `http://localhost:8100`.

---

## Guardrails

Input/output guardrails are powered by **Guardrails-AI** (`guardrails-ai`, PyPI
`guardrails-ai>=0.11.0`) together with its no-model, rule-based validators:

- `guardrails-ai-contains-string` — substring blocking (`BanSubstrings`)
- `guardrails-ai-valid-length` — max length in characters (`TokenLimit`)
- `guardrails-ai-regex-match` — regex pattern blocking (`Regex`) and invisible/hidden text (`InvisibleText`)

Keep guardrails **rule-based and model-free** — do not introduce validators that require
downloading an ML model (e.g. toxicity/BERT/LLM-based validators). The public interface is
stable: `check_input(text)` and `check_output(prompt, output)` in
`app/services/guardrail_service.py` return a `GuardResult(allowed, message)`; do not change that
contract. Configured scanner names (`BanSubstrings`, `TokenLimit`, `InvisibleText`, `Regex`) and
their `GUARDRAIL_*` env vars must stay in sync with `app/config/__init__.py`, `.env.example`,
`README.md`, and the tests in `tests/test_guardrail_service.py`.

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

### Python indentation and docstrings
- Use exactly 4 spaces per Python indentation level. Never use 5 or more spaces for one level.
- Class docstrings must align with other statements directly inside the class.
- Do not add an extra leading space before comments, docstrings, decorators, fields, or method definitions.
- Preserve the indentation style of the surrounding code.
- After editing Python files, run the project's formatter and inspect the final diff for accidental whitespace changes.
