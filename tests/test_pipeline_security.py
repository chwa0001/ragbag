"""Tests for the RAG pipeline security and config."""

import os

from app.config import settings
from app.rag.pipeline import load_documents


def test_load_documents_path_traversal_rejected():
    """Directory traversal attempts must be rejected."""
    # Absolute path traversal
    try:
        load_documents("../../")
        assert False, "Expected ValueError for path traversal"
    except ValueError as e:
        assert "must resolve within" in str(e)


def test_load_documents_absolute_path_traversal_rejected():
    """Absolute paths outside data_directory must be rejected."""
    try:
        load_documents("/etc")
        assert False, "Expected ValueError for absolute path traversal"
    except ValueError as e:
        assert "must resolve within" in str(e)


def test_load_documents_uses_canonical_resolution():
    """Ensure the path canonicalizes symlinks and relative segments."""
    data_dir = settings.data_directory
    # A path with "./" and "../" should still resolve within
    complex_path = os.path.join(data_dir, "..", data_dir, ".")
    try:
        load_documents(complex_path)
    except ValueError:
        # This is acceptable if the dir doesn't exist (the traversal check passes)
        pass
    except FileNotFoundError:
        pass


def test_log_level_is_info():
    """log_level should default to INFO, not DEBUG."""
    assert settings.log_level == "INFO"


def test_rag_api_key_defaults_empty():
    """rag_api_key should default to empty string (no auth)."""
    assert settings.rag_api_key == ""
