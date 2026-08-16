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
     "Content-Type: application/json" \
     '{"message": "What is RAG?"}'
```

Response:

```json
{
    nswer": "RAG combines retrieval and generation...",
    ources": [
    {
      "content": "RAG is a technique that augments LLMs with external knowledge.",
      "source": "/path/to/data/doc1.md",
      "score": 0.95
    }
    }
```

If `RAG_API_KEY` is set in `.env`, include the key in the `X-API-Key` header:

```bash
curl -X POST http://localhost:8000/api/v1/chat \
     "Content-Type: application/json" \
     "X-API-Key: your-secret" \
     '{"message": "What is RAG?"}'
```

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
| `OLLAMA_BASE_URL`       | `http://localhost:11434` | Ollama server URL                            |
| `OLLAMA_LLM`            | `gemma4:26b-mlx`        | LLM model used for answer generation         |
| `OLLAMA_EMBEDDING_MODEL`| `qwen3-embedding:8b`     | Embedding model used for retrieval           |
| `CHROMA_PERSIST_DIRECTORY` | `chroma_db`           | Directory for the persistent vector store     |
| `DATA_DIRECTORY`        | `data`                   | Directory scanned for `.pdf`/`.md` documents  |
| `CHUNK_SIZE`            | `1000`                   | Chunk size (characters) during ingestion      |
| `CHUNK_OVERLAP`         | `200`                    | Chunk overlap (characters) during ingestion   |
| `HOST`                  | `0.0.0.0`               | API bind host                                |
| `PORT`                  | `8000`                   | API bind port                                |
| `RAG_API_KEY`           | _(empty, auth disabled)_ | If set, the `X-API-Key` header is required    |
| `RATE_LIMIT_PER_MINUTE` | `60`                     | Max `/chat` requests per minute per client   |
| `LOG_LEVEL`             | `INFO`                   | Logging level                                |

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
