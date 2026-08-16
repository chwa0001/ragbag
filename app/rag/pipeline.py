"""RAG pipeline: document loading, chunking, embedding storage, and retrieval."""

import logging
import os
from pathlib import Path

from langchain_community.document_loaders import DirectoryLoader, PyPDFLoader
from langchain_community.vectorstores import Chroma
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import settings

logger = logging.getLogger(__name__)


def _get_embedding_model() -> OllamaEmbeddings:
    """Create and return an Ollama embedding model instance."""
    return OllamaEmbeddings(
        model=settings.ollama_embedding_model,
        base_url=settings.ollama_base_url,
    )


def load_documents(
    data_dir: str = settings.data_directory,
) -> list[Document] | None:
    """Load documents (.pdf, .md) from the data directory.

    The data_dir is canonicalized and must resolve within the configured
    data_directory to prevent directory traversal attacks.
    """
    allowed = Path(settings.data_directory).resolve()
    data_path = Path(data_dir).resolve()

    allowed_str = str(allowed) + os.sep
    if not str(data_path).startswith(allowed_str) and data_path != allowed:
        raise ValueError(f"data_dir ({data_dir}) must resolve within {allowed}")

    if not data_path.exists():
        logger.warning("Data directory does not exist: %s", data_dir)
        return None

    md_docs = DirectoryLoader(str(data_path), glob="**/*.md").load()
    pdf_docs = DirectoryLoader(
        str(data_path),
        glob="**/*.pdf",
        loader_cls=PyPDFLoader,  # type: ignore[arg-type]
    ).load()

    all_docs = md_docs + pdf_docs
    if not all_docs:
        logger.warning("No documents found in %s", data_dir)
        return None

    logger.info("Loaded %d documents from %s", len(all_docs), data_dir)
    return all_docs


def chunk_documents(docs: list[Document]) -> list[Document]:
    """Split documents into chunks for embedding."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = splitter.split_documents(docs)
    logger.info("Split documents into %d chunks", len(chunks))
    return chunks


def persist_vector_store(
    chunks: list[Document],
    persist_dir: str = settings.chroma_persist_directory,
) -> Chroma:
    """Create embeddings and persist a ChromaDB vector store."""
    embeddings = _get_embedding_model()
    vector_store = Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        persist_directory=persist_dir,
    )
    vector_store.persist()
    logger.info("Persisted vector store to %s", persist_dir)
    return vector_store


def get_vector_store(
    persist_dir: str = settings.chroma_persist_directory,
) -> Chroma:
    """Load an existing ChromaDB vector store from disk."""
    embeddings = _get_embedding_model()
    vector_store = Chroma(
        persist_directory=persist_dir,
        embedding_function=embeddings,
    )
    logger.info("Loaded existing vector store from %s", persist_dir)
    return vector_store


def search_vector_store(
    vector_store: Chroma,
    query: str,
    k: int = 4,
) -> list[Document]:
    """Search the vector store for relevant documents, attaching similarity scores."""
    results = vector_store.similarity_search_with_score(query, k=k)
    docs: list[Document] = []
    for doc, score in results:
        doc.metadata = {**doc.metadata, "score": float(score)}
        docs.append(doc)
    logger.info("Retrieved %d relevant documents for query", len(docs))
    return docs
