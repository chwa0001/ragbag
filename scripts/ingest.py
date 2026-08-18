"""RAG chatbot CLI tool for ingesting documents into the vector store."""

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402
from app.services.rag_service import ingest_documents  # noqa: E402

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> None:
    """Run document ingestion from the command line."""
    data_dir = sys.argv[1] if len(sys.argv) > 1 else settings.data_directory
    logger.info("Starting document ingestion from: %s", data_dir)

    result = ingest_documents(data_dir)

    if result["status"] == "success":
        print(f"Success: {result['documents_loaded']} documents, {result['chunks_created']} chunks")
    else:
        print(f"Error: {result['message']}")
        sys.exit(1)


if __name__ == "__main__":
    main()
