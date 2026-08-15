"""Pydantic models for API requests and responses."""

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """Request payload for the chat endpoint."""

    message: str = Field(..., min_length=1, max_length=4096)


class SourceDoc(BaseModel):
    """Source document reference returned with the response."""

    content: str
    source: str
    score: float


class ChatResponse(BaseModel):
    """Response from the chat endpoint."""

    answer: str
    sources: list[SourceDoc] = Field(default_factory=list)
