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
