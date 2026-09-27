"""Tests for the space (tenant) service: CRUD, audit log, hard-delete.

Uses conftest fixtures (db_session, data_dir) against an isolated
async SQLite database. The ChromaDB purge in delete_space is mocked so
no live server is needed.
"""

from pathlib import Path
from unittest.mock import Mock

from sqlalchemy import select

from app.db.models import Document, Space, Transaction, TransactionChange
from app.models.space import SpaceCreate
from app.services import space_service


async def test_create_space_returns_detail_and_writes_audit(db_session):
    """Create a space returns its detail and records a create audit row."""
    detail = await space_service.create_space(
        SpaceCreate(name="acme", description="ACME docs"),
        db_session,
    )

    assert detail.id > 0
    assert detail.name == "acme"
    assert detail.description == "ACME docs"

    txns = (
        (await db_session.execute(select(Transaction).where(Transaction.action == "create")))
        .scalars()
        .all()
    )
    assert len(txns) == 1
    assert txns[0].entity_type == "space"
    assert txns[0].entity_id == detail.id

    changes = (
        (
            await db_session.execute(
                select(TransactionChange).where(TransactionChange.transaction_id == txns[0].id)
            )
        )
        .scalars()
        .all()
    )
    fields = {c.field: c.new_value for c in changes}
    assert fields["name"] == "acme"
    assert fields["description"] == "ACME docs"


async def test_create_space_rejects_duplicate_name(db_session):
    """Creating a space with an already-used name raises ValueError."""
    await space_service.create_space(SpaceCreate(name="acme"), db_session)
    try:
        await space_service.create_space(SpaceCreate(name="acme"), db_session)
    except ValueError as exc:
        assert "already in use" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError for duplicate name")


async def test_create_space_rejects_blank_name(db_session):
    """Creating a space with a blank (whitespace-only) name raises ValueError."""
    try:
        await space_service.create_space(SpaceCreate(name="     "), db_session)
    except ValueError as exc:
        assert "1-255" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError for blank name")


async def test_list_spaces_excludes_deleted(db_session):
    """list_spaces returns only non-deleted spaces, ordered by id."""
    a = await space_service.create_space(SpaceCreate(name="beta"), db_session)
    b = await space_service.create_space(SpaceCreate(name="alpha"), db_session)
    await db_session.commit()

    space = await space_service.get_space(a.id, db_session)
    assert space is not None
    space.is_deleted = True
    await db_session.commit()

    listing = await space_service.list_spaces(db_session)
    names = [s.name for s in listing]
    assert names == ["alpha"]
    assert a.id not in [s.id for s in listing]
    assert b.id in [s.id for s in listing]


async def test_delete_space_hard_deletes_and_keeps_audit(db_session, data_dir, monkeypatch):
    """Hard-deleting a space removes files + child rows but keeps the audit log.

    The ChromaDB purge is mocked so no live server is required.
    """
    space = await space_service.create_space(
        SpaceCreate(name="acme", description="docs"), db_session
    )

    space_root = Path(data_dir) / "spaces" / str(space.id) / "documents"
    space_root.mkdir(parents=True, exist_ok=True)
    (space_root / "note.md").write_text("hello")

    db_session.add(
        Document(
            space_id=space.id,
            filename="note.md",
            file_path=str(space_root / "note.md"),
            size_bytes=10,
            mime_type=None,
            content_hash="0" * 64,
            chroma_source=f"sp_{space.id}/note.md",
        )
    )
    await db_session.commit()

    fake_collection = Mock()
    fake_collection.delete = Mock(return_value={"deleted": 0})
    monkeypatch.setattr(
        space_service.rag_pipeline, "_get_chroma_collection", lambda: fake_collection
    )

    await space_service.delete_space(space.id, db_session)
    await db_session.commit()

    space_gone = (
        await db_session.execute(select(Space).where(Space.id == space.id))
    ).scalar_one_or_none()
    assert space_gone is None

    docs = (
        (await db_session.execute(select(Document).where(Document.space_id == space.id)))
        .scalars()
        .all()
    )
    assert docs == []

    assert not (space_root / "note.md").exists()

    delete_txns = (
        (await db_session.execute(select(Transaction).where(Transaction.action == "delete")))
        .scalars()
        .all()
    )
    assert len(delete_txns) == 1
    assert delete_txns[0].entity_id == space.id

    changes = (
        (
            await db_session.execute(
                select(TransactionChange).where(
                    TransactionChange.transaction_id == delete_txns[0].id
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(changes) == 1
    assert changes[0].old_value == "acme"
    assert changes[0].new_value is None


async def test_delete_unknown_space_raises(db_session):
    """Deleting a non-existent space id raises ValueError."""
    try:
        await space_service.delete_space(9999, db_session)
    except ValueError as exc:
        assert "not found" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError for unknown space")
