"""Pydantic models for the Agent Skills endpoints."""

from pydantic import BaseModel, Field


class SkillCreate(BaseModel):
    """Request payload for saving an Agent Skill.

    A skill is persisted on disk as ``data/skills/<name>/SKILL.md`` with YAML
    frontmatter (``name``/``description``/``license``/``compatibility``) followed by
    the instruction ``body``.
    """

    name: str = Field(..., min_length=1, max_length=64)
    description: str = Field(..., min_length=1, max_length=1024)
    body: str = ""
    license: str | None = None
    compatibility: str | None = Field(default=None, max_length=500)


class SkillSummary(BaseModel):
    """Skill metadata returned when listing saved skills."""

    name: str
    description: str
    license: str | None = None
    compatibility: str | None = None


class SkillListResponse(BaseModel):
    """Collection of saved skills."""

    total: int = 0
    skills: list[SkillSummary] = Field(default_factory=list)


class SkillDetail(BaseModel):
    """Full saved skill: frontmatter fields plus the instruction body."""

    name: str
    description: str
    body: str
    license: str | None = None
    compatibility: str | None = None
