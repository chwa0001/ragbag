"""Space (tenant) service: CRUD over spaces with an append-only audit log.

A space is a tenant that owns a set of uploaded documents and saved Agent Skills.
Creating and deleting spaces are hard operations: deleting a space removes its
files (documents + skills on disk) and its ChromaDB chunks, but the
``transactions`` audit log is preserved so a deleted space still leaves a record
of what it contained.
"""

import logging
import shutil
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import (
    Document,
    Skill,
    SkillVersion,
    Space,
    Transaction,
    TransactionChange,
)
from app.models.space import SpaceCreate, SpaceDetail
from app.rag import pipeline as rag_pipeline

logger = logging.getLogger(__name__)


def _to_detail(space: Space) -> SpaceDetail:
    """Build a SpaceDetail response model from a Space ORM row."""
    return SpaceDetail(
        id=space.id,
        name=space.name,
        description=space.description,
        created_at=space.created_at,
        updated_at=space.updated_at,
    )


async def get_space(space_id: int, session: AsyncSession) -> Space | None:
    """Return a space by id (including soft-deleted ones), or ``None`` if absent."""
    return (await session.execute(select(Space).where(Space.id == space_id))).scalar_one_or_none()


async def list_spaces(session: AsyncSession) -> list[SpaceDetail]:
    """Return all non-deleted spaces ordered by id."""
    rows = (
        (await session.execute(select(Space).where(Space.is_deleted.is_(False)).order_by(Space.id)))
        .scalars()
        .all()
    )
    return [_to_detail(row) for row in rows]


async def create_space(payload: SpaceCreate, session: AsyncSession) -> SpaceDetail:
    """Create a new space and record a ``create`` audit transaction.

    Raises ``ValueError`` if the name is blank, out of range, or already used.
    """
    name = payload.name.strip()
    if not 1 <= len(name) <= 255:
        raise ValueError("Space name must be 1-255 characters long.")

    existing = (await session.execute(select(Space).where(Space.name == name))).scalar_one_or_none()
    if existing is not None and not existing.is_deleted:
        raise ValueError(f"Space name {name!r} is already in use.")

    space = Space(
        name=name,
        description=(payload.description.strip() or None) if payload.description else None,
    )
    session.add(space)
    await session.flush()  # populate space.id

    transaction = Transaction(
        space_id=space.id,
        action="create",
        entity_type="space",
        entity_id=space.id,
        actor="user",
    )
    session.add(transaction)
    await session.flush()  # populate transaction.id

    changes = [
        TransactionChange(
            transaction_id=transaction.id, field="name", old_value=None, new_value=name
        ),
    ]
    if space.description:
        changes.append(
            TransactionChange(
                transaction_id=transaction.id,
                field="description",
                old_value=None,
                new_value=space.description,
            )
        )
    session.add_all(changes)
    await session.flush()

    logger.info("Created space %s (%s)", space.id, space.name)
    return _to_detail(space)


async def delete_space(space_id: int, session: AsyncSession) -> None:
    """Hard-delete a space: files, ChromaDB chunks, and child rows; keep audit.

    The ``transactions`` audit log is never purged (it keeps the space's id and
    the deleted entity metadata) so a removed space still leaves a record of what
    it contained. Raises ``ValueError`` if the space is unknown or already deleted.
    """
    space = await get_space(space_id, session)
    if space is None or space.is_deleted:
        raise ValueError(f"Space {space_id} not found or has been deleted.")

    space_name = space.name

    # Record the delete audit first, while the space row still exists so the
    # ``space_id`` foreign key is valid at insert time (it survives the cascade).
    transaction = Transaction(
        space_id=space_id,
        action="delete",
        entity_type="space",
        entity_id=space.id,
        actor="user",
    )
    session.add(transaction)
    await session.flush()  # populate transaction.id
    session.add(
        TransactionChange(
            transaction_id=transaction.id, field="name", old_value=space_name, new_value=None
        )
    )
    await session.flush()

    # Remove the space's files on disk (documents + skills) in one shot.
    space_root = Path(settings.data_directory).resolve() / "spaces" / str(space_id)
    if space_root.is_dir():
        shutil.rmtree(space_root, ignore_errors=True)

    # Remove the space's ChromaDB chunks (keyed by the space_id metadata field).
    try:
        rag_pipeline._get_chroma_collection().delete(where={"space_id": str(space_id)})
    except Exception:  # noqa: BLE001 - a purge failure must not block the DB delete
        logger.warning("Failed to purge ChromaDB chunks for space %s", space_id, exc_info=True)

    # Bulk-delete the child rows (explicit, to avoid async lazy-load cascade).
    await session.execute(
        delete(SkillVersion).where(
            SkillVersion.skill_id.in_(select(Skill.id).where(Skill.space_id == space_id))
        )
    )
    await session.execute(delete(Skill).where(Skill.space_id == space_id))
    await session.execute(delete(Document).where(Document.space_id == space_id))
    await session.execute(delete(Space).where(Space.id == space_id))
    await session.flush()

    logger.info("Deleted space %s (%s)", space_id, space_name)
