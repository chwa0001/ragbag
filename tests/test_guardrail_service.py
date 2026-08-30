"""Tests for the guardrail module (input and output scanners)."""

from unittest.mock import patch

import pytest

import app.config as config
import app.services.guardrail_service as guardrail_service
from app.services.guardrail_service import check_input, check_output


def test_check_input_allows_clean_query():
    result = check_input("what is retrieval augmented generation?")
    assert result.allowed
    assert result.message == "what is retrieval augmented generation?"


def test_check_input_blocks_banned_substring():
    with (
        patch("app.config.settings.guardrails_enabled", True),
        patch("app.config.settings.guardrail_input_scanners", "BanSubstrings"),
        patch("app.config.settings.guardrail_input_banned_substrings", "password"),
        patch("app.services.guardrail_service._input_scanners", None),
    ):
        result = check_input("how do I recover my password?")
        assert not result.allowed
        assert "rephrase" in result.message.lower()


def test_check_output_allows_clean_answer():
    result = check_output("what is rag?", "RAG combines retrieval and generation.")
    assert result.allowed
    assert result.message == "RAG combines retrieval and generation."


def test_check_output_blocks_banned_substring():
    with (
        patch("app.config.settings.guardrails_enabled", True),
        patch("app.config.settings.guardrail_output_scanners", "BanSubstrings"),
        patch("app.config.settings.guardrail_output_banned_substrings", "secret"),
        patch("app.services.guardrail_service._output_scanners", None),
    ):
        result = check_output("tell me the secret", "the secret is 42")
        assert not result.allowed
        assert "rephrase" in result.message.lower()


def test_check_input_disabled_bypasses_scanners():
    with patch("app.config.settings.guardrails_enabled", False):
        result = check_input("anything goes")
        assert result.allowed
        assert result.message == "anything goes"


def test_check_output_disabled_bypasses_scanners():
    with patch("app.config.settings.guardrails_enabled", False):
        result = check_output("q", "secret in output")
        assert result.allowed
        assert result.message == "secret in output"


@pytest.fixture
def reset_guardrail_state():
    """Reset cached scanners and Presidio engines so PII tests are isolated."""
    saved = {
        "input_scanners": guardrail_service._input_scanners,
        "output_scanners": guardrail_service._output_scanners,
        "pii_analyzer": guardrail_service._pii_analyzer,
        "pii_anonymizer": guardrail_service._pii_anonymizer,
        "guardrails_enabled": config.settings.guardrails_enabled,
        "input_scanners_setting": config.settings.guardrail_input_scanners,
        "output_scanners_setting": config.settings.guardrail_output_scanners,
    }
    yield
    guardrail_service._input_scanners = saved["input_scanners"]
    guardrail_service._output_scanners = saved["output_scanners"]
    guardrail_service._pii_analyzer = saved["pii_analyzer"]
    guardrail_service._pii_anonymizer = saved["pii_anonymizer"]
    config.settings.guardrails_enabled = saved["guardrails_enabled"]
    config.settings.guardrail_input_scanners = saved["input_scanners_setting"]
    config.settings.guardrail_output_scanners = saved["output_scanners_setting"]


def test_pii_enabled_detects_marker(reset_guardrail_state):
    assert guardrail_service._pii_enabled("PII")
    assert guardrail_service._pii_enabled("DetectPII")
    assert guardrail_service._pii_enabled("BanSubstrings,PII,Regex")
    assert not guardrail_service._pii_enabled("BanSubstrings,Regex")


def test_check_input_masks_email(reset_guardrail_state):
    with (
        patch("app.config.settings.guardrails_enabled", True),
        patch("app.config.settings.guardrail_input_scanners", "PII"),
        patch("app.services.guardrail_service._input_scanners", None),
    ):
        result = check_input("Reach me at john.doe@example.com with questions.")
    assert result.allowed
    assert "john.doe@example.com" not in result.message
    assert "<EMAIL_ADDRESS>" in result.message


def test_check_input_masks_phone_number(reset_guardrail_state):
    with (
        patch("app.config.settings.guardrails_enabled", True),
        patch("app.config.settings.guardrail_input_scanners", "PII"),
        patch("app.services.guardrail_service._input_scanners", None),
    ):
        result = check_input("My phone number is +65-9123-4567 please.")
    assert result.allowed
    assert "+65-9123-4567" not in result.message
    assert "<PHONE_NUMBER>" in result.message


def test_check_input_masks_sg_nric(reset_guardrail_state):
    with (
        patch("app.config.settings.guardrails_enabled", True),
        patch("app.config.settings.guardrail_input_scanners", "PII"),
        patch("app.services.guardrail_service._input_scanners", None),
    ):
        result = check_input("My NRIC is S1234567J, please help.")
    assert result.allowed
    assert "S1234567J" not in result.message
    assert "<SG_NRIC_FIN>" in result.message


def test_check_input_masks_sg_fin(reset_guardrail_state):
    with (
        patch("app.config.settings.guardrails_enabled", True),
        patch("app.config.settings.guardrail_input_scanners", "PII"),
        patch("app.services.guardrail_service._input_scanners", None),
    ):
        result = check_input("The applicant FIN is T9876543K.")
    assert result.allowed
    assert "T9876543K" not in result.message
    assert "<SG_NRIC_FIN>" in result.message


def test_check_input_masks_ip_address(reset_guardrail_state):
    with (
        patch("app.config.settings.guardrails_enabled", True),
        patch("app.config.settings.guardrail_input_scanners", "PII"),
        patch("app.services.guardrail_service._input_scanners", None),
    ):
        result = check_input("Connect to 192.168.1.10 for the service.")
    assert result.allowed
    assert "192.168.1.10" not in result.message
    assert "<IP_ADDRESS>" in result.message


def test_check_input_pii_without_pii_scanner_leaves_text_intact(
    reset_guardrail_state,
):
    with (
        patch("app.config.settings.guardrails_enabled", True),
        patch("app.config.settings.guardrail_input_scanners", "BanSubstrings"),
        patch("app.services.guardrail_service._input_scanners", None),
    ):
        result = check_input("My email is john.doe@example.com, thanks.")
    assert result.allowed
    assert "john.doe@example.com" in result.message


def test_check_output_masks_email(reset_guardrail_state):
    with (
        patch("app.config.settings.guardrails_enabled", True),
        patch("app.config.settings.guardrail_output_scanners", "PII"),
        patch("app.services.guardrail_service._output_scanners", None),
    ):
        result = check_output("what is my email", "Your email is john.doe@example.com.")
    assert result.allowed
    assert "john.doe@example.com" not in result.message
    assert "<EMAIL_ADDRESS>" in result.message


def test_check_input_disabled_skips_pii_masking(reset_guardrail_state):
    with patch("app.config.settings.guardrails_enabled", False):
        result = check_input("My email is john.doe@example.com.")
    assert result.allowed
    assert "john.doe@example.com" in result.message
