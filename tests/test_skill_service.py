"""Tests for the space-scoped, DB-backed Agent Skill service layer."""

from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Skill, SkillVersion, Transaction, TransactionChange
from app.models.skill import SkillCreate
from app.services.skill_service import get_skill, list_skills, save_skill


def _valid_payload(name: str = "code-reviewer") -> SkillCreate:
    return SkillCreate(
        name=name,
        description="Reviews code for quality",
        body="Always check for off-by-one bugs.",
        license="MIT",
        compatibility="Runs anywhere",
    )


async def test_save_and_get_roundtrip(db_session: AsyncSession, space_id: int, data_dir: str):
    saved = await save_skill(space_id, _valid_payload(), db_session)
    assert saved.name == "code-reviewer"
    assert saved.body == "Always check for off-by-one bugs."

    # The file is persisted under the space-scoped skills directory.
    skill_file = Path(data_dir) / "spaces" / str(space_id) / "skills" / "code-reviewer" / "SKILL.md"
    assert skill_file.is_file()
    text = skill_file.read_text(encoding="utf-8")
    assert "name: code-reviewer" in text
    assert "description:" in text

    fetched = await get_skill(space_id, "code-reviewer", db_session)
    assert fetched is not None
    assert fetched.body == "Always check for off-by-one bugs."
    assert fetched.license == "MIT"
    assert fetched.compatibility == "Runs anywhere"


async def test_get_missing_skill_returns_none(db_session: AsyncSession, space_id: int):
    assert await get_skill(space_id, "does-not-exist", db_session) is None


async def test_list_skills_sorted(db_session: AsyncSession, space_id: int):
    await save_skill(space_id, _valid_payload("zeta"), db_session)
    await save_skill(space_id, _valid_payload("alpha"), db_session)

    result = await list_skills(space_id, db_session)
    assert result.total == 2
    assert [s.name for s in result.skills] == ["alpha", "zeta"]
    # list returns summaries only (no `body` field on the schema)
    assert "body" not in type(result.skills[0]).model_fields


async def test_save_overwrites_and_creates_new_version(db_session: AsyncSession, space_id: int):
    await save_skill(space_id, _valid_payload("dup"), db_session)
    await save_skill(
        space_id,
        SkillCreate(name="dup", description="Updated description", body="New body"),
        db_session,
    )

    fetched = await get_skill(space_id, "dup", db_session)
    assert fetched is not None
    assert fetched.description == "Updated description"
    assert fetched.body == "New body"

    # Two saves => two immutable version snapshots.
    versions = (
        (await db_session.execute(select(SkillVersion).where(SkillVersion.skill_id.isnot(None))))
        .scalars()
        .all()
    )
    assert len(versions) == 2
    assert sorted(v.version for v in versions) == [1, 2]


async def test_each_edit_records_per_field_audit_rows(db_session: AsyncSession, space_id: int):
    await save_skill(
        space_id,
        _valid_payload(
            "audited",
        ),
        db_session,
    )
    # Create audit: 4 changed fields (body, description, license, compatibility).
    create_txn = (
        (
            await db_session.execute(
                select(Transaction).where(
                    Transaction.entity_type == "skill",
                    Transaction.action == "create",
                )
            )
        )
        .scalars()
        .all()
    )
    # Two saves happened? No: only one create so far.
    assert len(create_txn) == 1

    create_changes = (
        (
            await db_session.execute(
                select(TransactionChange).where(
                    TransactionChange.transaction_id.in_([t.id for t in create_txn])
                )
            )
        )
        .scalars()
        .all()
    )
    assert {c.field for c in create_changes} == {
        "description",
        "body",
        "license",
        "compatibility",
    }

    # Edit: change only the description; only that field gets an audit row.
    await save_skill(
        space_id,
        SkillCreate(
            name="audited",
            description="Changed description",
            body="Always check for off-by-one bugs.",
            license="MIT",
            compatibility="Runs anywhere",
        ),
        db_session,
    )
    update_txn = (
        (
            await db_session.execute(
                select(Transaction).where(
                    Transaction.entity_type == "skill",
                    Transaction.action == "update",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(update_txn) == 1
    update_changes = (
        (
            await db_session.execute(
                select(TransactionChange).where(
                    TransactionChange.transaction_id == update_txn[0].id
                )
            )
        )
        .scalars()
        .all()
    )
    assert [c.field for c in update_changes] == ["description"]
    assert update_changes[0].old_value == "Reviews code for quality"
    assert update_changes[0].new_value == "Changed description"


async def test_skills_are_isolated_between_spaces(db_session: AsyncSession, data_dir: str):
    from app.db.models import Space

    space_a = Space(name="space-A")
    space_b = Space(name="space-B")
    db_session.add(space_a)
    db_session.add(space_b)
    await db_session.flush()

    await save_skill(space_a.id, _valid_payload("shared-name"), db_session)
    await save_skill(space_b.id, _valid_payload("shared-name"), db_session)

    # Same name in both spaces resolves to two independent rows/files.
    rows = (
        (
            await db_session.execute(
                select(Skill).where(Skill.name == "shared-name").order_by(Skill.space_id)
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 2
    assert {r.space_id for r in rows} == {space_a.id, space_b.id}

    # Each space's file lives under its own space folder.
    for sp in (space_a, space_b):
        path = Path(data_dir) / "spaces" / str(sp.id) / "skills" / "shared-name" / "SKILL.md"
        assert path.is_file()

    # get_skill is space-scoped: space A does not see space B's row, and vice-versa.
    a = await get_skill(space_a.id, "shared-name", db_session)
    b = await get_skill(space_b.id, "shared-name", db_session)
    assert a is not None and b is not None


async def test_save_on_unknown_space_raises(db_session: AsyncSession, data_dir: str):
    with pytest.raises(ValueError, match=r"Space .* not found"):
        await save_skill(99999, _valid_payload(), db_session)


async def test_save_on_deleted_space_raises(db_session: AsyncSession, data_dir: str):
    from app.db.models import Space

    space = Space(name="gone", is_deleted=True)
    db_session.add(space)
    await db_session.flush()
    with pytest.raises(ValueError, match=r"Space .* not found"):
        await save_skill(space.id, _valid_payload(), db_session)


async def test_name_validation_rejects_invalid_names(
    db_session: AsyncSession, space_id: int, data_dir: str
):
    invalid_names = [
        "",
        " ",
        "Leading-Hyphen",
        "trailing-hyphen-",
        "consecutive--hyphens",
        "UPPERCASE",
        "with space",
        "with/slash",
    ]
    for name in invalid_names:
        try:
            payload = SkillCreate(name=name, description="x")
            await save_skill(space_id, payload, db_session)
        except (ValueError, ValidationError):
            continue
        raise AssertionError(f"Expected name {name!r} to be rejected")


async def test_optional_fields_omitted(db_session: AsyncSession, space_id: int, data_dir: str):
    await save_skill(
        space_id, SkillCreate(name="minimal", description="A minimal skill"), db_session
    )
    fetched = await get_skill(space_id, "minimal", db_session)
    assert fetched is not None
    assert fetched.license is None
    assert fetched.compatibility is None
    assert fetched.body == ""
