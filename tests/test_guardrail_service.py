"""Tests for the guardrail module (input and output scanners)."""

from unittest.mock import patch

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
