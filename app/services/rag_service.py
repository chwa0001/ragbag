"""Services layer: orchestrates RAG pipeline and LLM chain to answer user queries."""

import logging
from pathlib import Path
from typing import Any

from langchain_core.documents import Document

from app.rag.chain import create_chat_chain
from app.rag.pipeline import (
    chunk_documents,
    get_vector_store,
    ingest_file,
    list_knowledge_base,
    load_documents,
    persist_vector_store,
    search_vector_store,
)
from app.services.guardrail_service import check_input, check_output

logger = logging.getLogger(__name__)


def ingest_documents(
    data_dir: str = "data",
) -> dict[str, str | int]:
    """Ingest documents from the data directory into the vector store.

    Returns metadata about the ingestion process.
    """
    docs = load_documents(data_dir)
    if not docs:
        return {"status": "error", "message": "No documents found to ingest"}

    chunks = chunk_documents(docs)
    persist_vector_store(chunks)

    logger.info("Ingestion complete: %d chunks from %d documents", len(chunks), len(docs))
    return {
        "status": "success",
        "documents_loaded": len(docs),
        "chunks_created": len(chunks),
    }


def ingest_single_file(path: Path) -> dict[str, str | int]:
    """Ingest a single uploaded file idempotently.

    Re-ingesting the same file replaces its previous chunks instead of
    duplicating them, so the knowledge base reflects the latest version.
    """
    return ingest_file(path)


def knowledge_base_summary() -> dict[str, Any]:
    """Return a summary of what is stored in the vector database."""
    return list_knowledge_base()


def answer_question(
    query: str,
    k: int = 4,
) -> dict[str, Any]:
    """Answer a question using the RAG pipeline.

    Returns a dict with 'answer' and 'sources'.
    """
    input_guard = check_input(query)
    if not input_guard.allowed:
        logger.warning("Input blocked by guardrail for query: %s", query[:80])
        return {"answer": input_guard.message, "sources": []}

    # check_input may return a PII-masked copy of the query; use that for
    # retrieval and generation so PII does not leak downstream.
    query = input_guard.message

    try:
        vector_store = get_vector_store()
    except FileNotFoundError:
        logger.error("ChromaDB vector store not found")
        return {
            "answer": (
                "I'm sorry, I could not load the knowledge base. "
                "Please ensure documents have been ingested."
            ),
            "sources": [],
        }
    except ValueError:
        logger.error("Invalid configuration for vector store")
        return {
            "answer": (
                "I'm sorry, the knowledge base configuration is invalid. "
                "Please check the application settings."
            ),
            "sources": [],
        }
    except Exception:
        logger.error("Failed to load vector store", exc_info=True)
        return {
            "answer": ("I'm sorry, an unexpected error occurred while loading the knowledge base."),
            "sources": [],
        }

    # Search for relevant documents (scores are attached to metadata)
    docs = search_vector_store(vector_store, query, k=k)
    sources = _format_sources(docs)
    context = _build_context(docs)

    # Generate response using the RAG chain with the retrieved context injected
    chat_chain = create_chat_chain()
    result = chat_chain.invoke({"input": query, "context": context})
    answer = _extract_answer(result)

    output_guard = check_output(query, answer)
    if not output_guard.allowed:
        logger.warning("Output blocked by guardrail for query: %s", query[:80])
        return {"answer": output_guard.message, "sources": []}

     # check_output may return a PII-masked copy of the answer; use that.
    return {
         "answer": output_guard.message,
         "sources": sources,
     }


def _extract_answer(result: Any) -> str:
    """Extract the answer string from a chain result."""
    if isinstance(result, str):
        return result.strip() or "No answer generated."
    if hasattr(result, "content"):
        content = result.content
        if isinstance(content, str) and content.strip():
            return content.strip()
    return "No answer generated."


def _build_context(docs: list[Document]) -> str:
    """Build a delimited context string for prompt injection."""
    parts: list[str] = []
    for i, doc in enumerate(docs, 1):
        parts.append(
            f'<document index="{i}">\n'
            f"<source>{doc.metadata.get('source', 'unknown')}</source>\n"
            f"<content>{doc.page_content}</content>\n"
            f"</document>"
        )
    return "\n\n".join(parts)


def _format_sources(
    docs: list[Document],
) -> list[dict[str, object]]:
    """Format retrieved documents into source references."""
    sources = []
    for doc in docs:
        source_name = doc.metadata.get("source", "unknown")
        content = doc.page_content[:500]
        sources.append(
              {
                  "content": content,
                  "source": source_name,
                  "score": float(doc.metadata.get("score", 0.0)),
                  "page": doc.metadata.get("page"),
              }
          )
    return sources
