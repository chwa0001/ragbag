"""Service layer for Agent Skills: save, list, and read skills on disk.

A skill is stored as ``<skills_directory>/<name>/SKILL.md`` (the Agent Skills
specification). The file has a small YAML frontmatter block (``name``,
``description``, optional ``license`` / ``compatibility``) followed by a Markdown
body of instructions. The frontmatter is parsed/serialized with a tiny
purpose-built reader so no extra YAML dependency is needed.
"""

import json
import logging
import re
from pathlib import Path

from app.config import settings
from app.models.skill import (
    SkillCreate,
    SkillDetail,
    SkillListResponse,
    SkillSummary,
)

logger = logging.getLogger(__name__)

_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_FM_DELIMITER = "---"


def _skills_dir() -> Path:
    """Return the (created) skills directory as a resolved path."""
    base = Path(settings.skills_directory).resolve()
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
            "Skill name may only contain lowercase letters, digits, and single hyphens.",
        )


def _strip_quotes(value: str) -> str:
    """Remove a single pair of matching surrounding quotes, if present."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Split a SKILL.md into (frontmatter dict, body string).

    Returns an empty dict and the raw text if no frontmatter block is found.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != _FM_DELIMITER:
        return {}, text

    close_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == _FM_DELIMITER:
            close_idx = i
            break
    if close_idx is None:
        return {}, text

    fm: dict[str, str] = {}
    metadata: dict[str, str] = {}
    current_metadata = False
    for line in lines[1:close_idx]:
        if not line.strip():
            continue
        if line.startswith((" ", "\t")):
            # Indented line => part of the metadata mapping.
            if current_metadata and ":" in line:
                key, _, val = line.strip().partition(":")
                metadata[_strip_quotes(key)] = _strip_quotes(val)
            continue
        key, sep, val = line.partition(":")
        if not sep:
            continue
        key = key.strip()
        val = _strip_quotes(val.strip())
        if key == "metadata":
            current_metadata = True
            continue
        current_metadata = False
        fm[key] = val

    if metadata:
        fm["metadata"] = json.dumps(metadata, ensure_ascii=False)
    body = "\n".join(lines[close_idx + 1 :]).lstrip("\n")
    return fm, body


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


def _format_field(value: str) -> str:
    """Quote a field value if it contains characters that need escaping."""
    if any(ch in value for ch in ":#{}[],&*?|<>=!%@`\"'") or " " in value or "\n" in value:
        return json.dumps(value, ensure_ascii=False)
    return value


def save_skill(payload: SkillCreate) -> SkillDetail:
    """Validate and persist a skill, overwriting any existing skill with the name.

    Returns the saved ``SkillDetail``. Raises ``ValueError`` on an invalid name.
    """
    _validate_name(payload.name)

    skills_dir = _skills_dir()
    skill_dir = (skills_dir / payload.name).resolve()
    if not str(skill_dir).startswith(str(skills_dir) + "/"):
        raise ValueError("Invalid skill path.")

    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(_render_skill_md(payload), encoding="utf-8")
    logger.info("Saved skill '%s'", payload.name)

    return SkillDetail(
        name=payload.name,
        description=payload.description,
        body=payload.body,
        license=payload.license,
        compatibility=payload.compatibility,
    )


def list_skills() -> SkillListResponse:
    """Return summary metadata for every saved skill, sorted by name."""
    skills_dir = _skills_dir()
    summaries: list[SkillSummary] = []
    for entry in sorted(skills_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_dir():
            continue
        skill_file = entry / "SKILL.md"
        if not skill_file.exists():
            continue
        fm, _ = _parse_frontmatter(skill_file.read_text(encoding="utf-8"))
        summaries.append(
            SkillSummary(
                name=fm.get("name", entry.name),
                description=fm.get("description", ""),
                license=fm.get("license"),
                compatibility=fm.get("compatibility"),
            )
        )
    return SkillListResponse(total=len(summaries), skills=summaries)


def get_skill(name: str) -> SkillDetail | None:
    """Return the full detail for a saved skill, or ``None`` if not found."""
    skills_dir = _skills_dir()
    skill_file = skills_dir / name / "SKILL.md"
    if not skill_file.is_file():
        return None
    fm, body = _parse_frontmatter(skill_file.read_text(encoding="utf-8"))
    if not fm.get("name"):
        return None
    return SkillDetail(
        name=fm["name"],
        description=fm.get("description", ""),
        body=body,
        license=fm.get("license"),
        compatibility=fm.get("compatibility"),
    )
