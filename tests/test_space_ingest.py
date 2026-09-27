"""Tests for space-scoped document ingestion (Step 1 of the tenant-space plan).

These prove that the ChromaDB ``source`` is scoped per space so a same-named file
in one space never collides with the same name in another space, and that the
service layer forwards ``space_id`` down into the pipeline.
"""

from pathlib import Path
from unittest.mock import patch

from app.rag.pipeline import load_file
from app.services.rag_service import ingest_single_file


def test_load_file_scopes_source_per_space(tmp_path):
    """Two spaces with the same filename get distinct, space-scoped sources."""
    file_path = tmp_path / "report.md"
    file_path.write_text("# Same name, different space\n\ncontent", encoding="utf-8")

    docs_space_1 = load_file(file_path, space_id=1)
    docs_space_2 = load_file(file_path, space_id=2)

    assert docs_space_1[0].metadata["source"] == "sp_1/report.md"
    assert docs_space_2[0].metadata["source"] == "sp_2/report.md"
    assert docs_space_1[0].metadata["source"] != docs_space_2[0].metadata["source"]


def test_ingest_single_file_forwards_space_id(tmp_path):
    """ingest_single_file must pass space_id through to the pipeline."""
    file_path = tmp_path / "note.md"
    file_path.write_text("# note", encoding="utf-8")

    with patch("app.services.rag_service.ingest_file") as mock_ingest:
        mock_ingest.return_value = {
            "status": "success",
            "documents_loaded": 1,
            "chunks_created": 1,
        }

        result = ingest_single_file(file_path, space_id=7)

    mock_ingest.assert_called_once_with(file_path, 7)
    assert result["status"] == "success"


def test_load_file_pdf_scopes_source_per_space(tmp_path, monkeypatch):
    """PDF ingestion also stamps a space-scoped source onto every page."""
    file_path = tmp_path / "scan.pdf"

    captured: dict[str, list] = {}

    def _fake_load_pdf(path: Path) -> list[object]:
        from langchain_core.documents import Document

        doc = Document(page_content="page text", metadata={"source": "x", "page": 1})
        captured["doc"] = doc
        return [doc]

    with patch("app.rag.pipeline._load_pdf", side_effect=_fake_load_pdf):
        docs = load_file(file_path, space_id=3)

    assert docs[0].metadata["source"] == "sp_3/scan.pdf"
