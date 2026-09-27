"""RAG pipeline: document loading, chunking, embedding storage, and retrieval."""

import logging
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

import chromadb
from chromadb.api import ClientAPI
from chromadb.api.collection_configuration import CreateCollectionConfiguration
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from app.config import settings

logger = logging.getLogger(__name__)

_DEFAULT_COLLECTION_NAME = "langchain"
_COSINE_CONFIG: CreateCollectionConfiguration = {"hnsw": {"space": "cosine"}}


def _get_embedding_model() -> OllamaEmbeddings:
    """Create and return an Ollama embedding model instance."""
    return OllamaEmbeddings(
        model=settings.ollama_embedding_model,
        base_url=settings.ollama_base_url,
    )


def _load_pdf(path: Path) -> list[Document]:
    """Extract text from a PDF and return one Document per non-empty page."""
    docs: list[Document] = []
    try:
        reader = PdfReader(str(path))
    except Exception:
        logger.warning("Could not read PDF %s; skipping", path, exc_info=True)
        return docs
    for i, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        if text:
            docs.append(
                Document(
                    page_content=text,
                    metadata={"source": str(path), "page": i},
                )
            )
    return docs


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

    md_docs: list[Document] = []
    for path in sorted(data_path.rglob("*.md")):
        md_docs.append(
            Document(
                page_content=path.read_text(encoding="utf-8"),
                metadata={"source": str(path)},
            )
        )

    pdf_docs: list[Document] = []
    for path in sorted(data_path.rglob("*.pdf")):
        pdf_docs.extend(_load_pdf(path))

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
    chunks: list[Document] = splitter.split_documents(docs)
    logger.info("Split documents into %d chunks", len(chunks))
    return chunks


def _get_chroma_client() -> ClientAPI:
    """Return a ChromaDB HTTP client pointed at the configured server."""
    return chromadb.HttpClient(
        host=settings.chroma_host,
        port=settings.chroma_port,
    )


def persist_vector_store(
    chunks: list[Document],
) -> Chroma:
    """Create embeddings and persist a ChromaDB vector store on the server."""
    embeddings = _get_embedding_model()
    vector_store = Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        client=_get_chroma_client(),
        collection_name=_DEFAULT_COLLECTION_NAME,
        collection_configuration=_COSINE_CONFIG,
    )
    logger.info("Persisted vector store to %s:%s", settings.chroma_host, settings.chroma_port)
    return vector_store


def get_vector_store() -> Chroma:
    """Load an existing ChromaDB vector store from the server."""
    embeddings = _get_embedding_model()
    vector_store = Chroma(
        client=_get_chroma_client(),
        collection_name=_DEFAULT_COLLECTION_NAME,
        embedding_function=embeddings,
        collection_configuration=_COSINE_CONFIG,
    )
    logger.info(
        "Loaded existing vector store from %s:%s", settings.chroma_host, settings.chroma_port
    )
    return vector_store


def search_vector_store(
    vector_store: Chroma,
    query: str,
    k: int = 4,
    filter: dict[str, Any] | None = None,  # noqa: A002 - mirror Chroma's metadata where-filter
) -> list[Document]:
    """Search the vector store for relevant documents, attaching similarity scores.

    When ``filter`` is given, only chunks matching the ChromaDB where-filter
    (e.g. ``{"space_id": "1"}``) are returned, scoping retrieval to a space.
    """
    results = vector_store.similarity_search_with_relevance_scores(query, k=k, filter=filter)
    docs: list[Document] = []
    for doc, score in results:
        doc.metadata = {**doc.metadata, "score": float(score)}
        docs.append(doc)
    logger.info("Retrieved %d relevant documents for query", len(docs))
    return docs


def _get_chroma_collection() -> chromadb.Collection:
    """Return a raw ChromaDB collection (created if missing) from the server."""
    collection = _get_chroma_client().get_or_create_collection(name=_DEFAULT_COLLECTION_NAME)
    return collection


def load_file(path: Path, space_id: int) -> list[Document]:
    """Load a single PDF or Markdown file into Documents.

    Each document carries a stable, space-scoped ``source`` of the form
    ``sp_<space_id>/<filename>`` so the same file can be re-ingested without
    creating duplicate chunks and a same-named file in another space does not
    collide in the vector store.
    """
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        docs = _load_pdf(path)
    elif suffix == ".md":
        text = path.read_text(encoding="utf-8").strip()
        docs = [Document(page_content=text, metadata={"source": path.name})] if text else []
    else:
        raise ValueError(f"Unsupported file type: {suffix}")

    # Stamp the space-scoped, stable source key + the raw space_id onto every
    # page/chunk. The space_id metadata lets retrieval filter chunks by space:
    # ChromaDB 1.5.x only supports exact-match where-filters, so we match the
    # scalar space_id rather than prefix-matching the source string.
    source = f"sp_{space_id}/{path.name}"
    for doc in docs:
        doc.metadata = {**doc.metadata, "source": source, "space_id": str(space_id)}
    return docs


def ingest_file(
    path: Path,
    space_id: int,
) -> dict[str, str | int]:
    """Load, chunk, and idempotently store a single file into the given space.

    Returns a result dict with ``status``, ``documents_loaded``, ``chunks_created``
    and ``message``. Re-ingesting the same file in the same space replaces its
    previous chunks; the ChromaDB ``source`` is space-scoped, so a same-named
    file in another space does not collide.
    """
    docs = load_file(path, space_id)
    if not docs:
        return {"status": "error", "message": "No text could be extracted from the file."}

    chunks = chunk_documents(docs)
    if not chunks:
        return {"status": "error", "message": "The file produced no chunks to store."}

    upsert_file(chunks)
    logger.info(
        "Ingested %s: %d chunks from %d document(s)",
        path.name,
        len(chunks),
        len(docs),
    )
    return {
        "status": "success",
        "documents_loaded": len(docs),
        "chunks_created": len(chunks),
    }


def upsert_file(
    chunks: list[Document],
) -> None:
    """Add chunks, replacing any existing chunks for the same source.

    Deleting by ``source`` first makes re-ingesting the same file idempotent: a
    second upload updates the knowledge base instead of creating duplicates.
    """
    collection = _get_chroma_collection()
    sources = {c.metadata["source"] for c in chunks if c.metadata.get("source")}
    for source in sources:
        collection.delete(where={"source": source})
    if chunks:
        embeddings = _get_embedding_model()
        vector_store = Chroma(
            client=_get_chroma_client(),
            collection_name=_DEFAULT_COLLECTION_NAME,
            embedding_function=embeddings,
            collection_configuration=_COSINE_CONFIG,
        )
        vector_store.add_documents(documents=chunks)
    logger.info("Upserted %d chunks across %d source(s)", len(chunks), len(sources))


def _strip_space_prefix(key: str) -> str:
    """Strip a leading ``sp_<id>/`` from a source string for display.

    Retrieval and KB listing store the source as ``sp_<space_id>/<filename>``;
    the per-space view should surface just the file name (e.g. ``notes.md``).
    """
    if key.startswith("sp_") and "/" in key:
        return key.split("/", 1)[1]
    return key


def list_knowledge_base(space_id: int | None = None) -> dict[str, Any]:
    """Summarize what is stored in the vector database.

    Reports the total number of chunks and a per-source breakdown (file name ->
    chunk count), so callers can inspect the knowledge base without the LLM.
    When ``space_id`` is given, only that space's chunks are counted and the
    ``sp_<id>/`` source prefix is stripped for display.
    """
    collection = _get_chroma_collection()
    where: dict[str, Any] | None = {"space_id": str(space_id)} if space_id is not None else None
    per_source: dict[str, int] = defaultdict(int)
    total = 0
    offset = 0
    batch = 1000
    while True:
        result = collection.get(limit=batch, offset=offset, where=where, include=["metadatas"])
        metadatas = result.get("metadatas") or []
        for meta in metadatas:
            source = (meta or {}).get("source", "unknown")
            per_source[_strip_space_prefix(str(source))] += 1
        fetched = len(metadatas)
        total += fetched
        offset += fetched
        if fetched < batch:
            break
    sources = [
        {"source": name, "chunks": count}
        for name, count in sorted(per_source.items(), key=lambda kv: kv[0])
    ]
    return {"total_chunks": total, "source_count": len(sources), "sources": sources}


def purge_source(
    source: str,
) -> int:
    """Delete all chunks for a single source (file name); returns the count removed."""
    collection = _get_chroma_collection()
    result = collection.delete(where={"source": source})
    deleted = int(result.get("deleted", 0))
    logger.info("Purged %d chunk(s) for source %s", deleted, source)
    return deleted
