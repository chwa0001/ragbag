# Scan2Plan RAG Chatbot

A local-first Retrieval-Augmented Generation (RAG) chatbot that runs entirely
on your machine using [Ollama](https://ollama.com) for LLM inference and
embeddings, [LangChain](https://www.langchain.com) for the orchestration, and
[ChromaDB](https://www.chroma.com) for vector storage. No cloud LLM services are
used.

## Features

- Document ingestion for **PDF** and **Markdown** from `./data`
- Automatic text chunking, embedding, and persistent vector storage
- Retrieve-then-generate RAG pipeline with **source citations and similarity scores**
- FastAPI backend with a `POST /chat` endpoint
- Optional `X-API-Key` authentication and per-minute rate limiting
- **Input/output guardrails** (Guardrails-AI rule-based validators, no model download)
- React + TypeScript + MUI frontend with a chat interface

## Requirements

- Python 3.12
- [uv](https://docs.astral.sh/uv/) for dependency management
- [Ollama](https://ollama.com) running locally (default `http://localhost:11434`)
- Node.js 20+ and npm (frontend only)

## Setup

### 1. Install dependencies

```bash
uv sync --all-extras
```

### 2. Configure environment variables

Copy the example file and adjust as needed:

```bash
cp .env.example .env
```

All configuration is loaded from `.env`. See
[Environment Variables](#environment-variables) for the full list.

### 3. Install the Ollama models

The defaults are `gemma4:26b-mlx` (LLM) and `qwen3-embedding:8b` (embeddings).
Pull them with Ollama and verify they are present:

```bash
ollama pull gemma4:26b-mlx
ollama pull qwen3-embedding:8b
ollama ls
```

Make sure the values in `.env` match the models you actually have installed.

## Ingestion Workflow

Place your `.pdf` and `.md` files in `./data`, then run the ingestion script:

```bash
uv run python scripts/ingest.py
```

Optionally pass an explicit data directory (it must resolve within
`DATA_DIRECTORY` for security):

```bash
uv run python scripts/ingest.py ./data
```

The script loads the documents, splits them into chunks, generates embeddings, and
persists a ChromaDB vector store to `CHROMA_PERSIST_DIRECTORY` (default
`chroma_db/`).

## Running the API

Start the FastAPI server:

```bash
uv run uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### Endpoints

| Method | Path              | Description                              |
|--------|-------------------|------------------------------------------|
| `GET`  | `/health`         | Health check, returns `{"status": "healthy"}` |
| `POST` | `/api/v1/chat`    | Ask a question and get an answer + sources |

### API Usage Example

Request:

```bash
curl -X POST http://localhost:8000/api/v1/chat \
      -H "Content-Type: application/json" \
      -d '{"message": "What is RAG?", "history": []}'
```

`history` is an optional array of prior turns (`{"role": "user"|"assistant", "content": ...}`)
used to give the agent conversation context; the current `message` is appended as the
latest turn. When `OLLAMA_REASONING=true` and the model supports thinking, the stream
emits `{"type": "thinking", "content": ...}` events (the reasoning process) before/at
the answer `token` events.

Response:

```json
{
  "answer": "RAG combines retrieval and generation...",
  "sources": [
    {
      "content": "RAG is a technique that augments LLMs with external knowledge.",
      "source": "/path/to/data/doc1.md",
      "score": 0.95
    }
  ]
}
```

If `RAG_API_KEY` is set in `.env`, include the key in the `X-API-Key` header:

```bash
curl -X POST http://localhost:8000/api/v1/chat \
      -H "Content-Type: application/json" \
      -H "X-API-Key: your-secret" \
      -d '{"message": "What is RAG?"}'
```

## Agent Tools

By default the assistant answers from its own general knowledge and only invokes a
tool when a question genuinely needs it.

- **`search_knowledge_base`** — retrieves relevant passages from the user's
  ingested documents (RAG). The model calls it only for questions that need the
  user's own documents.
- **`calculate`** — safely evaluates a numeric/math expression via the sandboxed
  [numexpr](https://github.com/pydata/numexpr) engine (addition, multiplication,
  powers, `sqrt`, `log`, trigonometry, etc.). The model calls it only for genuine
  numeric computation, e.g. `(3 + 4) * sqrt(9) / 100`. `numexpr` has no access to
  Python builtins or attribute access, so a model-supplied expression cannot escape
  the sandbox; oversized or malformed expressions return a safe error (no raw
  traceback). Controlled by `CALCULATE_ENABLED` (default `true`) and `CALC_MAX_LENGTH`
  (default `4096`).

<!-- `search_web` (Firecrawl) is planned but not yet implemented. -->

## Guardrails

Input and output guardrails are powered by [Guardrails-AI](https://github.com/guardrails-ai/guardrails)
(`guardrails-ai`, with the `guardrails-ai-contains-string`, `guardrails-ai-valid-length`, and
`guardrails-ai-regex-match` validators). Only **rule-based, no-model** validators are wired in, so
no extra model download is required.

- **Input** (checked before retrieval): `BanSubstrings` (ContainsString), `TokenLimit` (ValidLength),
`InvisibleText` (RegexMatch over a hidden-character pattern), `Regex` (RegexMatch)
- **Output** (checked after generation, before the response is returned): `BanSubstrings`, `Regex`

> Note: `TokenLimit` is enforced on a **character** count via `ValidLength`, not a token count.

To enable or disable:

```bash
# disable in .env
GUARDRAILS_ENABLED=false
```

Configure which scanners run and their rules via the `GUARDRAIL_*` variables in `.env`
(see [Environment Variables](#environment-variables)). When a scanner blocks input or output,
the `/chat` endpoint returns a safe fallback message (`GUARDRAIL_BLOCKED_MESSAGE`) instead of
the original text.

## Frontend

The frontend lives in `frontend/` and is a React 19 + Vite + MUI application.

```bash
cd frontend
npm install
npm run dev      # dev server
npm run build    # production build -> backend/build/
npm run lint     # ESLint
```

The app reads its API URL from `VITE_API_URL` (default
`http://localhost:8000/api/v1`).

## Development Workflow

Run the linter (ruff check, ruff format check, and mypy — all via `uv run`):

```bash
uv run python scripts/linter.py
```

Run the test suite:

```bash
uv run pytest tests/ -q
```

## Environment Variables

All variables are read from `.env` (see `.env.example` for the template).

| Variable                  | Default                  | Description                                  |
|---------------------------|--------------------------|----------------------------------------------|
| `OLLAMA_BASE_URL`        | `http://localhost:11434` | Ollama server URL                             |
| `OLLAMA_LLM`             | `gemma4:26b-mlx`         | LLM model used for answer generation          |
| `OLLAMA_EMBEDDING_MODEL`| `qwen3-embedding:8b`      | Embedding model used for retrieval            |
| `OLLAMA_REASONING`       | `true`                     | Enable model reasoning/thinking (streamed as a `thinking` event) |
| `CHROMA_PERSIST_DIRECTORY` | `chroma_db`           | Directory for the persistent vector store     |
| `DATA_DIRECTORY`        | `data`                   | Directory scanned for `.pdf`/`.md` documents  |
| `CHUNK_SIZE`            | `1000`                   | Chunk size (characters) during ingestion      |
| `CHUNK_OVERLAP`         | `200`                    | Chunk overlap (characters) during ingestion   |
| `HOST`                  | `0.0.0.0`               | API bind host                                |
| `PORT`                  | `8000`                   | API bind port                                |
| `RAG_API_KEY`           | _(empty, auth disabled)_ | If set, the `X-API-Key` header is required    |
| `RATE_LIMIT_PER_MINUTE` | `60`                      | Max `/chat` requests per minute per client    |
| `LOG_LEVEL`              | `INFO`                    | Logging level                                 |
| `GUARDRAILS_ENABLED`     | `true`                     | Enable/disable guardrail scanning on `/chat`   |
| `GUARDRAIL_INPUT_SCANNERS` | `BanSubstrings,TokenLimit,InvisibleText,Regex,PII` | Comma-separated input scanners |
| `GUARDRAIL_OUTPUT_SCANNERS` | `BanSubstrings,Regex`      | Comma-separated output scanners              |
| `GUARDRAIL_INPUT_BANNED_SUBSTRINGS` | _(empty)_         | Comma-separated substrings blocked in input   |
| `GUARDRAIL_OUTPUT_BANNED_SUBSTRINGS` | `secret,password`   | Comma-separated substrings blocked in output  |
| `GUARDRAIL_INPUT_BLOCKED_PATTERNS` | _(empty)_        | Comma-separated regex patterns blocked in input |
| `GUARDRAIL_OUTPUT_BLOCKED_PATTERNS` | _(empty)_        | Comma-separated regex patterns blocked in output |
| `GUARDRAIL_INPUT_MAX_TOKENS` | `8192`                  | Max input length (characters) for the `TokenLimit` validator |
| `GUARDRAIL_BLOCKED_MESSAGE` | _(default)_        | Message returned when a guardrail blocks I/O    |
| `CALCULATE_ENABLED`      | `true`                      | Enable/disable the `calculate` (numexpr) agent tool  |
| `CALC_MAX_LENGTH`          | `4096`                    | Max expression length (characters) for `calculate` |

## Project Structure

```text
app/
├── api/          # FastAPI routes, auth, rate limiting
├── config/       # Settings loaded from .env
├── models/       # Pydantic request/response models
├── rag/          # Pipeline (load/chunk/embed/retrieve) and chat chain
├── services/     # Orchestration (ingestion + answer_question)
frontend/         # React + TypeScript + MUI chat UI
scripts/
├── ingest.py     # CLI: ingest documents into the vector store
├── linter.py     # Runs ruff + mypy via `uv run`
data/             # Source documents (.pdf, .md)
chroma_db/        # Persistent ChromaDB vector store (generated)
tests/            # pytest suite
main.py           # FastAPI app entry point
```
