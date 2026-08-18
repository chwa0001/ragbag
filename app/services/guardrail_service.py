"""Input/output guardrails backed by Guardrails-AI rule-based validators.

Only rule-based validators are used so that no ML model download is required.
Validators are built once and cached for the lifetime of the process.

Mapping from configured scanner name to Guardrails-AI validator:
    BanSubstrings    -> ContainsString (one validator per banned substring)
    TokenLimit       -> ValidLength (max length, in characters)
    InvisibleText    -> RegexMatch over a hidden-character pattern
    Regex            -> RegexMatch (search) over the configured patterns
"""

import logging
from dataclasses import dataclass

from guardrails.validator_base import Validator  # type: ignore[import-untyped]
from guardrails_ai.contains_string import ContainsString  # type: ignore[import-untyped]
from guardrails_ai.regex_match import RegexMatch  # type: ignore[import-untyped]
from guardrails_ai.types.validation_result import Outcome  # type: ignore[import-untyped]
from guardrails_ai.valid_length import ValidLength  # type: ignore[import-untyped]

from app.config import settings

logger = logging.getLogger(__name__)

# Hidden / invisible characters (zero-width, bidi control, etc.) that are common
# in prompt-injection attempts.
_INVISIBLE_TEXT_PATTERN = "[\u200b\u200c\u200d\u2060\u2061-\u2064\u202a-\u202e\ufeff]"


@dataclass
class GuardResult:
    """Outcome of a guardrail check."""

    allowed: bool
    message: str


@dataclass
class _Scanner:
    """A single validator plus the outcome that means the text should be blocked.

    For "block if present" validators (ContainsString, RegexMatch) a PASS means the
    bad pattern is present, so we block on PASS. For ValidLength a FAIL means the
    length exceeded the limit, so we block on FAIL.
    """

    name: str
    validator: Validator
    block_on: Outcome


def _split_names(raw: str) -> set[str]:
    return {name.strip() for name in raw.split(",") if name.strip()}


def _build_input_scanners() -> list[_Scanner]:
    names = _split_names(settings.guardrail_input_scanners)
    scanners: list[_Scanner] = []
    if "BanSubstrings" in names:
        for substring in settings.input_banned_substrings:
            scanners.append(
                _Scanner(
                    name="BanSubstrings",
                    validator=ContainsString(substring),
                    block_on=Outcome.PASS,
                )
            )
    if "TokenLimit" in names:
        scanners.append(
            _Scanner(
                name="TokenLimit",
                validator=ValidLength(max=settings.guardrail_input_max_tokens),
                block_on=Outcome.FAIL,
            )
        )
    if "InvisibleText" in names:
        scanners.append(
            _Scanner(
                name="InvisibleText",
                validator=RegexMatch(regex=_INVISIBLE_TEXT_PATTERN, match_type="search"),
                block_on=Outcome.PASS,
            )
        )
    if "Regex" in names:
        for pattern in settings.input_blocked_patterns:
            scanners.append(
                _Scanner(
                    name="Regex",
                    validator=RegexMatch(regex=pattern, match_type="search"),
                    block_on=Outcome.PASS,
                )
            )
    return scanners


def _build_output_scanners() -> list[_Scanner]:
    names = _split_names(settings.guardrail_output_scanners)
    scanners: list[_Scanner] = []
    if "BanSubstrings" in names:
        for substring in settings.output_banned_substrings:
            scanners.append(
                _Scanner(
                    name="BanSubstrings",
                    validator=ContainsString(substring),
                    block_on=Outcome.PASS,
                )
            )
    if "Regex" in names:
        for pattern in settings.output_blocked_patterns:
            scanners.append(
                _Scanner(
                    name="Regex",
                    validator=RegexMatch(regex=pattern, match_type="search"),
                    block_on=Outcome.PASS,
                )
            )
    return scanners


_input_scanners: list[_Scanner] | None = None
_output_scanners: list[_Scanner] | None = None


def _get_input_scanners() -> list[_Scanner]:
    global _input_scanners
    if _input_scanners is None:
        _input_scanners = _build_input_scanners()
        logger.info("Loaded %d guardrail input scanners", len(_input_scanners))
    assert _input_scanners is not None
    return _input_scanners


def _get_output_scanners() -> list[_Scanner]:
    global _output_scanners
    if _output_scanners is None:
        _output_scanners = _build_output_scanners()
        logger.info("Loaded %d guardrail output scanners", len(_output_scanners))
    assert _output_scanners is not None
    return _output_scanners


def check_input(text: str) -> GuardResult:
    """Validate a user message before retrieval.

    Returns ``GuardResult(allowed=False, ...)`` if any scanner flags the text.
    """
    if not settings.guardrails_enabled:
        return GuardResult(allowed=True, message=text)

    for scanner in _get_input_scanners():
        result = scanner.validator.validate(text, {})
        if result.outcome == scanner.block_on:
            logger.warning("Blocked input by %s", scanner.name)
            return GuardResult(allowed=False, message=settings.guardrail_blocked_message)
    return GuardResult(allowed=True, message=text)


def check_output(prompt: str, output: str) -> GuardResult:
    """Validate an LLM response before it reaches the caller.

    Returns ``GuardResult(allowed=False, ...)`` if any scanner flags the output.
    """
    if not settings.guardrails_enabled:
        return GuardResult(allowed=True, message=output)

    for scanner in _get_output_scanners():
        result = scanner.validator.validate(output, {})
        if result.outcome == scanner.block_on:
            logger.warning("Blocked output by %s", scanner.name)
            return GuardResult(allowed=False, message=settings.guardrail_blocked_message)
    return GuardResult(allowed=True, message=output)
