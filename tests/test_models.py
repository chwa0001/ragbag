"""Tests for Pydantic models."""

import pytest
from pydantic import ValidationError

from app.models.chat import ChatRequest, ChatResponse, SourceDoc


def test_chat_request_valid():
    """Valid request should create successfully."""
    req = ChatRequest(message="What is RAG?")
    assert req.message == "What is RAG?"


def test_chat_request_empty_message():
    """Empty message should raise validation error."""
    with pytest.raises(ValidationError):
        ChatRequest(message="")


def test_chat_request_too_long():
    """Message over 4096 chars should raise validation error."""
    with pytest.raises(ValidationError):
        ChatRequest(message="x" * 4097)


def test_chat_request_none_message():
    """Missing message should raise validation error."""
    with pytest.raises(ValidationError):
        ChatRequest(message=None)  # type: ignore[arg-type]  # intentional invalid input


def test_source_doc():
    """SourceDoc should accept valid fields."""
    src = SourceDoc(content="Hello world", source="doc.pdf", score=0.95)
    assert src.content == "Hello world"
    assert src.source == "doc.pdf"
    assert src.score == 0.95


def test_chat_response_empty_sources():
    """ChatResponse should work with no sources."""
    resp = ChatResponse(answer="Some answer")
    assert resp.answer == "Some answer"
    assert resp.sources == []


def test_chat_response_with_sources():
    """ChatResponse should accept sources."""
    sources = [
        SourceDoc(content="First source", source="a.pdf", score=0.9),
        SourceDoc(content="Second source", source="b.pdf", score=0.7),
    ]
    resp = ChatResponse(answer="Answer", sources=sources)
    assert len(resp.sources) == 2
    assert resp.sources[0].source == "a.pdf"
