"""Tests for the Agent Skill service layer."""

from pathlib import Path

from pydantic import ValidationError

from app.config import settings
from app.models.skill import SkillCreate
from app.services.skill_service import (
    get_skill,
    list_skills,
    save_skill,
)


def _valid_payload(name: str = "code-reviewer") -> SkillCreate:
    return SkillCreate(
        name=name,
        description="Reviews code for quality",
        body="Always check for off-by-one bugs.",
        license="MIT",
        compatibility="Runs anywhere",
    )


def test_save_and_get_roundtrip(tmp_path):
    original = settings.skills_directory
    settings.skills_directory = str(tmp_path)
    try:
        saved = save_skill(_valid_payload())
        assert saved.name == "code-reviewer"

        skill_file = Path(settings.skills_directory) / "code-reviewer" / "SKILL.md"
        assert skill_file.is_file()
        text = skill_file.read_text(encoding="utf-8")
        assert "name: code-reviewer" in text
        assert "description:" in text

        fetched = get_skill("code-reviewer")
        assert fetched is not None
        assert fetched.body == "Always check for off-by-one bugs."
        assert fetched.license == "MIT"
        assert fetched.compatibility == "Runs anywhere"
    finally:
        settings.skills_directory = original


def test_get_missing_skill_returns_none(tmp_path):
    original = settings.skills_directory
    settings.skills_directory = str(tmp_path)
    try:
        assert get_skill("does-not-exist") is None
    finally:
        settings.skills_directory = original


def test_list_skills_sorted(tmp_path):
    original = settings.skills_directory
    settings.skills_directory = str(tmp_path)
    try:
        save_skill(_valid_payload("zeta"))
        save_skill(_valid_payload("alpha"))

        result = list_skills()
        assert result.total == 2
        assert [s.name for s in result.skills] == ["alpha", "zeta"]
        # list_skills returns summaries only (no `body` field on the schema)
        assert "body" not in type(result.skills[0]).model_fields
    finally:
        settings.skills_directory = original


def test_save_overwrites_existing(tmp_path):
    original = settings.skills_directory
    settings.skills_directory = str(tmp_path)
    try:
        save_skill(_valid_payload("dup"))
        save_skill(
            SkillCreate(
                name="dup",
                description="Updated description",
                body="New body",
            )
        )
        fetched = get_skill("dup")
        assert fetched is not None
        assert fetched.description == "Updated description"
        assert fetched.body == "New body"
    finally:
        settings.skills_directory = original


def test_name_validation_rejects_invalid_names(tmp_path):
    original = settings.skills_directory
    settings.skills_directory = str(tmp_path)
    try:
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
                save_skill(payload)
            except (ValueError, ValidationError):
                continue
            raise AssertionError(f"Expected name {name!r} to be rejected")
    finally:
        settings.skills_directory = original


def test_optional_fields_omitted(tmp_path):
    original = settings.skills_directory
    settings.skills_directory = str(tmp_path)
    try:
        save_skill(SkillCreate(name="minimal", description="A minimal skill"))
        fetched = get_skill("minimal")
        assert fetched is not None
        assert fetched.license is None
        assert fetched.compatibility is None
        assert fetched.body == ""
    finally:
        settings.skills_directory = original
