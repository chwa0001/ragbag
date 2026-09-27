"""Pydantic models for the tenant-space (Space CRUD) endpoints."""

from datetime import datetime

from pydantic import BaseModel, Field


class SpaceCreate(BaseModel):
    """Request payload for creating a new space."""

    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)


class SpaceDetail(BaseModel):
    """Full metadata for a space."""

    id: int
    name: str
    description: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SpaceListResponse(BaseModel):
    """Collection of spaces."""

    total: int = 0
    spaces: list[SpaceDetail] = Field(default_factory=list)
