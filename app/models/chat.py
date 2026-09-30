"""Pydantic models for API requests and responses."""

from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """A single prior turn sent as conversation context (excludes the current one)."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4096)


class ChatRequest(BaseModel):
    """Request payload for the chat endpoint."""

    message: str = Field(..., min_length=1, max_length=4096)
    history: list[ChatMessage] = Field(default_factory=list, max_length=50)


class SourceDoc(BaseModel):
    """Source document reference returned with the response."""

    content: str
    source: str
    score: float
    page: int | None = None


class ChatResponse(BaseModel):
    """Response from the chat endpoint."""

    answer: str
    sources: list[SourceDoc] = Field(default_factory=list)


class IngestResponse(BaseModel):
    """Response from the document ingestion endpoint."""

    status: str
    documents_loaded: int = 0
    chunks_created: int = 0
    message: str = ""


class SourceSummary(BaseModel):
    """Per-source (file) chunk count inside the knowledge base."""

    source: str
    chunks: int


class KnowledgeBaseResponse(BaseModel):
    """Response describing the contents of the vector store."""

    total_chunks: int = 0
    source_count: int = 0
    sources: list[SourceSummary] = Field(default_factory=list)
