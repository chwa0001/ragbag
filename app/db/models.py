"""SQLAlchemy 2.0 async ORM models for the tenant-space and transaction schema.

The schema introduces a tenant "space" concept so that uploaded documents and
saved Agent Skills are scoped to a space, plus an append-only ``transactions``
audit log (with per-field changes) that survives hard deletions.

Storage layout (one folder per space):
    <data_directory>/spaces/<space_id>/documents/<filename>
    <data_directory>/spaces/<space_id>/skills/<name>/SKILL.md

ChromaDB chunk ``source`` is space-scoped as ``sp_<space_id>/<filename>`` so
two spaces can hold a file of the same name without collision.

Deletion is hard (the entity and its files/vectors are removed) but the
``transactions`` audit log is never purged, so a deleted space still leaves a
record of what it contained.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class Space(Base):
    """A tenant space that owns a set of documents and skills."""

    __tablename__ = "spaces"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    documents: Mapped[list[Document]] = relationship(
        back_populates="space", cascade="all, delete-orphan"
    )
    skills: Mapped[list[Skill]] = relationship(back_populates="space", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("name", name="uq_spaces_name"),)


class Document(Base):
    """An uploaded document (PDF or Markdown) belonging to a space."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    space_id: Mapped[int] = mapped_column(
        ForeignKey("spaces.id", ondelete="CASCADE"), nullable=False
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    chroma_source: Mapped[str] = mapped_column(String(300), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    space: Mapped[Space] = relationship(back_populates="documents")

    __table_args__ = (UniqueConstraint("space_id", "filename", name="uq_documents_space_filename"),)


class Skill(Base):
    """Current state of an Agent Skill within a space.

    A skill is also persisted on disk at ``<skills_dir>/<name>/SKILL.md``; this
    row is the source of truth for metadata and the current version pointer.
    """

    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(primary_key=True)
    space_id: Mapped[int] = mapped_column(
        ForeignKey("spaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    license: Mapped[str | None] = mapped_column(String(128), nullable=True)
    compatibility: Mapped[str | None] = mapped_column(String(500), nullable=True)
    skill_dir: Mapped[str] = mapped_column(Text, nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    version_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    space: Mapped[Space] = relationship(back_populates="skills")
    versions: Mapped[list[SkillVersion]] = relationship(
        back_populates="skill", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("space_id", "name", name="uq_skills_space_name"),)


class SkillVersion(Base):
    """An immutable snapshot of a skill at a given version.

    Every save or edit creates a new row, so any past version can be restored
    from the history even after the current skill is modified or deleted.
    """

    __tablename__ = "skill_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    skill_id: Mapped[int] = mapped_column(
        ForeignKey("skills.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    license: Mapped[str | None] = mapped_column(String(128), nullable=True)
    compatibility: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    skill: Mapped[Skill] = relationship(back_populates="versions")


class Transaction(Base):
    """An append-only audit-log entry recording one action against an entity.

    These rows are never purged, even when the referenced space/document/skill is
    hard-deleted, so deleted spaces still leave a record of what they contained.
    """

    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    space_id: Mapped[int] = mapped_column(
        ForeignKey("spaces.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(16), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False, default="user")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    changes: Mapped[list[TransactionChange]] = relationship(
        back_populates="transaction", cascade="all, delete-orphan"
    )


class TransactionChange(Base):
    """A single field-level change belonging to a :class:`Transaction`.

    ``old_value`` is null on create actions; ``new_value`` is null on delete
    actions.
    """

    __tablename__ = "transaction_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False
    )
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)

    transaction: Mapped[Transaction] = relationship(back_populates="changes")
