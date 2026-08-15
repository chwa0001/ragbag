"""Services layer: orchestrates RAG pipeline and LLM chain to answer user queries."""

import logging
from typing import Any

from langchain_core.documents import Document

from app.rag.chain import create_chat_chain
from app.rag.pipeline import (
    get_vector_store,
    persist_vector_store,
    search_vector_store,
)

logger = logging.getLogger(__name__)


def ingest_documents(
    data_dir: str = "data",
) -> dict[str, str | int]:
    """Ingest documents from the data directory into the vector store.

    Returns metadata about the ingestion process.
    """
    from app.rag.pipeline import chunk_documents, load_documents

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


def answer_question(
    query: str,
    k: int = 4,
) -> dict[str, Any]:
    """Answer a question using the RAG pipeline.

    Returns a dict with 'answer' and 'sources'.
    """
    try:
        vector_store = get_vector_store()
    except FileNotFoundError:
        logger.error("ChromaDB vector store not found")
        return {
            "answer": (
                "I'm sorry, I could not load "
                "the knowledge base. Please ensure "
                "documents have been ingested."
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

    # Search for relevant documents
    docs = search_vector_store(vector_store, query, k=k)
    sources = _format_sources(docs)

    # Generate response using the RAG chain
    chat_chain = create_chat_chain()
    result = chat_chain.invoke({"input": query})

    answer = _extract_answer_from_result(result)

    return {
        "answer": answer,
        "sources": sources,
    }


def _extract_answer_from_result(result: dict[str, Any]) -> str:
    """Extract the final answer string from a langgraph result dict."""
    from langchain_core.messages import AIMessage

    if not isinstance(result, dict):
        return "No answer generated."
    messages_raw = result.get("messages", [])
    if not isinstance(messages_raw, list):
        return "No answer generated."
    for entry in reversed(messages_raw):
        if isinstance(entry, AIMessage) and entry.content.strip():
            return entry.content.strip()
    return "No answer generated."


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
            }
        )
    return sources
