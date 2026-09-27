"""Service layer for Agent Skills (space-scoped, DB-backed, audit-tracked).

A skill is stored on disk at ``<data_directory>/spaces/<space_id>/skills/<name>/
SKILL.md`` (the Agent Skills specification). The file has a small YAML
frontmatter block (``name``, ``description``, optional ``license`` /
``compatibility``) followed by a Markdown body of instructions. The frontmatter
is serialized with a tiny purpose-built renderer so no extra YAML dependency is
needed.

Every save also persists the current state to the ``skills`` table, appends an
immutable snapshot to ``skill_versions``, and records a per-field ``transactions``
audit entry (``transaction_changes``). The audit log survives hard deletion of
the skill or its space.
"""

import json
import logging
import os
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import Skill, SkillVersion, Space, Transaction, TransactionChange
from app.models.skill import (
    SkillCreate,
    SkillDetail,
    SkillListResponse,
    SkillSummary,
)

logger = logging.getLogger(__name__)

_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_FM_DELIMITER = "---"

# Mutable content fields recorded in the transaction audit log.
_AUDITED_FIELDS = ("description", "body", "license", "compatibility")


def _space_skills_dir(space_id: int) -> Path:
    """Return the (created) skills directory for a space, as a resolved path."""
    base = Path(settings.data_directory).resolve() / "spaces" / str(space_id) / "skills"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _validate_name(name: str) -> None:
    """Raise ``ValueError`` if the skill name violates the Agent Skills spec."""
    if not (1 <= len(name) <= 64):
        raise ValueError("Skill name must be 1-64 characters long.")
    if name != name.strip() or "\n" in name or "\t" in name:
        raise ValueError("Skill name must not contain whitespace.")
    if name.startswith("-") or name.endswith("-"):
        raise ValueError("Skill name must not start or end with a hyphen.")
    if "--" in name:
        raise ValueError("Skill name must not contain consecutive hyphens.")
    if not _NAME_RE.match(name):
        raise ValueError(
            "Skill name may only contain lowercase letters, digits, and single hyphens."
        )


def _format_field(value: str) -> str:
    """Quote a field value if it contains characters that need escaping."""
    if any(ch in value for ch in ":#{}[],&*?|<>=!%@`\"'") or " " in value or "\n" in value:
        return json.dumps(value, ensure_ascii=False)
    return value


def _render_skill_md(payload: SkillCreate) -> str:
    """Render a SKILL.md document from a SkillCreate payload."""
    lines = [
        "---",
        f"name: {_format_field(payload.name)}",
        f"description: {_format_field(payload.description)}",
    ]
    if payload.license:
        lines.append(f"license: {_format_field(payload.license)}")
    if payload.compatibility:
        lines.append(f"compatibility: {_format_field(payload.compatibility)}")
    lines.append("---")
    lines.append("")
    lines.append(payload.body or "")
    return "\n".join(lines) + "\n"


async def save_skill(space_id: int, payload: SkillCreate, session: AsyncSession) -> SkillDetail:
    """Validate, persist, and audit a skill within a space.

    The skill is written to disk at ``<data_directory>/spaces/<space_id>/skills/
    <name>/SKILL.md`` and its current state is recorded in the ``skills`` table.
    Each save appends a new ``skill_versions`` snapshot and a ``transactions``
    audit entry with per-field changes. Raises ``ValueError`` on an invalid name
    or an unknown/deleted space.
    """
    _validate_name(payload.name)

    space = (await session.execute(select(Space).where(Space.id == space_id))).scalar_one_or_none()
    if space is None or space.is_deleted:
        raise ValueError(f"Space {space_id} not found or has been deleted.")

    # Resolve the on-disk location and guard against path traversal.
    skills_dir = _space_skills_dir(space_id)
    skill_dir = (skills_dir / payload.name).resolve()
    if not str(skill_dir).startswith(str(skills_dir) + os.sep):
        raise ValueError("Invalid skill path.")
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(_render_skill_md(payload), encoding="utf-8")
    logger.info("Saved skill '%s' in space %s", payload.name, space_id)

    existing = (
        await session.execute(
            select(Skill).where(Skill.space_id == space_id, Skill.name == payload.name)
        )
    ).scalar_one_or_none()
    is_create = existing is None

    # Capture the pre-edit values before mutating the row, for the audit log.
    old_values = {
        field: (getattr(existing, field) if existing is not None else None)
        for field in _AUDITED_FIELDS
    }

    if existing is None:
        skill = Skill(
            space_id=space_id,
            name=payload.name,
            description=payload.description,
            body=payload.body,
            license=payload.license,
            compatibility=payload.compatibility,
            skill_dir=str(skill_dir),
        )
        session.add(skill)
    else:
        skill = existing
    await session.flush()  # populate skill.id (needed for create)

    new_version = 1 if is_create else skill.version_count + 1
    skill.description = payload.description
    skill.body = payload.body
    skill.license = payload.license
    skill.compatibility = payload.compatibility
    skill.skill_dir = str(skill_dir)
    skill.current_version = new_version
    skill.version_count = new_version

    # Append an immutable version snapshot of the just-saved state.
    session.add(
        SkillVersion(
            skill_id=skill.id,
            version=new_version,
            description=payload.description,
            body=payload.body,
            license=payload.license,
            compatibility=payload.compatibility,
        )
    )

    # Record a per-field audit transaction.
    transaction = Transaction(
        space_id=space_id,
        action="create" if is_create else "update",
        entity_type="skill",
        entity_id=skill.id,
        actor="user",
    )
    session.add(transaction)
    await session.flush()  # populate transaction.id

    for field in _AUDITED_FIELDS:
        old = old_values[field]
        new = getattr(payload, field)
        if is_create or old != new:
            session.add(
                TransactionChange(
                    transaction_id=transaction.id,
                    field=field,
                    old_value=None if old is None else str(old),
                    new_value=None if new is None else str(new),
                )
            )
    await session.flush()

    return SkillDetail(
        name=skill.name,
        description=skill.description,
        body=skill.body,
        license=skill.license,
        compatibility=skill.compatibility,
    )


async def list_skills(space_id: int, session: AsyncSession) -> SkillListResponse:
    """Return summary metadata for every skill in a space, sorted by name."""
    rows = (
        (
            await session.execute(
                select(Skill).where(Skill.space_id == space_id).order_by(Skill.name)
            )
        )
        .scalars()
        .all()
    )
    summaries = [
        SkillSummary(
            name=row.name,
            description=row.description,
            license=row.license,
            compatibility=row.compatibility,
        )
        for row in rows
    ]
    return SkillListResponse(total=len(summaries), skills=summaries)


async def get_skill(space_id: int, name: str, session: AsyncSession) -> SkillDetail | None:
    """Return the full detail for a skill in a space, or ``None`` if not found."""
    row = (
        await session.execute(select(Skill).where(Skill.space_id == space_id, Skill.name == name))
    ).scalar_one_or_none()
    if row is None:
        return None
    return SkillDetail(
        name=row.name,
        description=row.description,
        body=row.body,
        license=row.license,
        compatibility=row.compatibility,
    )
