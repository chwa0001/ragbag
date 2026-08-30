"""Input/output guardrails backed by Guardrails-AI validators and Presidio PII masking.

Guardrails-AI validators are used for deterministic blocking checks.
Presidio is used to detect and anonymize PII before configured blocking scanners run.

Validators and Presidio engines are built once and cached for the lifetime of the
process.

Mapping from configured scanner name to implementation:
    BanSubstrings     -> ContainsString, one validator per banned substring
    TokenLimit        -> ValidLength, max length in characters
    InvisibleText     -> RegexMatch over a hidden-character pattern
    Regex             -> RegexMatch, search over configured patterns
    PII / DetectPII   -> Presidio AnalyzerEngine + AnonymizerEngine masking

PII is masked, not blocked. All other scanners preserve the existing block
behavior.
"""

import logging
from dataclasses import dataclass
from typing import Any

from guardrails.validator_base import Validator  # type: ignore[import-untyped]
from guardrails_ai.contains_string import ContainsString  # type: ignore[import-untyped]
from guardrails_ai.regex_match import RegexMatch  # type: ignore[import-untyped]
from guardrails_ai.types.validation_result import Outcome  # type: ignore[import-untyped]
from guardrails_ai.valid_length import ValidLength  # type: ignore[import-untyped]
from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.predefined_recognizers import SgFinRecognizer
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig

from app.config import settings

logger = logging.getLogger(__name__)

# Hidden / invisible characters, zero-width, bidi control, etc., that are common
# in prompt-injection attempts.
_INVISIBLE_TEXT_PATTERN = "[\u200b\u200c\u200d\u2060\u2061-\u2064\u202a-\u202e\ufeff]"

_DEFAULT_PII_ENTITIES: list[str] = [
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "PERSON",
    "LOCATION",
    "CREDIT_CARD",
    "IP_ADDRESS",
    "URL",
    "US_SSN",
    "SG_NRIC_FIN",
]


@dataclass
class GuardResult:
    """Outcome of a guardrail check."""

    allowed: bool
    message: str


@dataclass
class _Scanner:
    """A single blocking validator plus the outcome that means text is blocked.

    For "block if present" validators, such as ContainsString and RegexMatch,
    PASS means the bad pattern is present, so we block on PASS.

    For ValidLength, FAIL means the length exceeded the limit, so we block on
    FAIL.
    """

    name: str
    validator: Validator
    block_on: Outcome


_input_scanners: list[_Scanner] | None = None
_output_scanners: list[_Scanner] | None = None
_pii_analyzer: AnalyzerEngine | None = None
_pii_anonymizer: AnonymizerEngine | None = None


def _split_names(raw: str) -> set[str]:
    """Split a comma-separated scanner/entity setting into clean names."""

    return {name.strip() for name in raw.split(",") if name.strip()}


def _pii_enabled(raw_scanners: str) -> bool:
    """Return True when PII masking is configured for a scanner list."""

    names = _split_names(raw_scanners)
    return "PII" in names or "DetectPII" in names


def _get_pii_entities() -> list[str]:
    """Return the configured PII entities, or the default entity list."""

    raw_entities: Any = getattr(settings, "guardrail_pii_entities", None)

    if not raw_entities:
        return list(_DEFAULT_PII_ENTITIES)

    if isinstance(raw_entities, str):
        return sorted(_split_names(raw_entities))

    return list(raw_entities)


def _get_pii_analyzer() -> AnalyzerEngine:
    """Return a cached Presidio AnalyzerEngine."""

    global _pii_analyzer

    if _pii_analyzer is None:
        _pii_analyzer = AnalyzerEngine()
        _pii_analyzer.registry.add_recognizer(SgFinRecognizer())
        logger.info("Loaded Presidio AnalyzerEngine")

    return _pii_analyzer


def _get_pii_anonymizer() -> AnonymizerEngine:
    """Return a cached Presidio AnonymizerEngine."""

    global _pii_anonymizer

    if _pii_anonymizer is None:
        _pii_anonymizer = AnonymizerEngine()  # type: ignore[no-untyped-call]
        logger.info("Loaded Presidio AnonymizerEngine")

    return _pii_anonymizer


def _build_pii_operators() -> dict[str, OperatorConfig]:
    """Build anonymization operators for supported PII entity types."""

    return {
        "DEFAULT": OperatorConfig(
            "replace",
            {
                "new_value": "<PII>",
            },
        ),
        "EMAIL_ADDRESS": OperatorConfig(
            "replace",
            {
                "new_value": "<EMAIL_ADDRESS>",
            },
        ),
        "PHONE_NUMBER": OperatorConfig(
            "replace",
            {
                "new_value": "<PHONE_NUMBER>",
            },
        ),
        "PERSON": OperatorConfig(
            "replace",
            {
                "new_value": "<PERSON>",
            },
        ),
        "LOCATION": OperatorConfig(
            "replace",
            {
                "new_value": "<LOCATION>",
            },
        ),
        "CREDIT_CARD": OperatorConfig(
            "mask",
            {
                "type": "mask",
                "masking_char": "*",
                "chars_to_mask": 12,
                "from_end": False,
            },
        ),
        "IP_ADDRESS": OperatorConfig(
            "replace",
            {
                "new_value": "<IP_ADDRESS>",
            },
        ),
        "URL": OperatorConfig(
            "replace",
            {
                "new_value": "<URL>",
            },
        ),
        "US_SSN": OperatorConfig(
            "replace",
            {
                "new_value": "<US_SSN>",
            },
        ),
        "SG_NRIC_FIN": OperatorConfig(
            "replace",
            {
                "new_value": "<SG_NRIC_FIN>",
            },
        ),
    }


def _mask_pii(text: str) -> str:
    """Detect and mask PII with Presidio.

    Returns the original text if no PII is detected.
    """

    analyzer = _get_pii_analyzer()
    anonymizer = _get_pii_anonymizer()

    analyzer_results = analyzer.analyze(
        text=text,
        entities=_get_pii_entities(),
        language=settings.guardrail_pii_language,
        score_threshold=settings.guardrail_pii_score_threshold,
    )

    if not analyzer_results:
        return text

    anonymized = anonymizer.anonymize(
        text=text,
        analyzer_results=analyzer_results,  # type: ignore[arg-type]
        operators=_build_pii_operators(),
    )

    logger.info("Masked %d PII entities", len(analyzer_results))
    return anonymized.text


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
                validator=RegexMatch(
                    regex=_INVISIBLE_TEXT_PATTERN,
                    match_type="search",
                ),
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


def _get_input_scanners() -> list[_Scanner]:
    """Return cached input blocking scanners."""

    global _input_scanners

    if _input_scanners is None:
        _input_scanners = _build_input_scanners()
        logger.info("Loaded %d guardrail input scanners", len(_input_scanners))

    return _input_scanners


def _get_output_scanners() -> list[_Scanner]:
    """Return cached output blocking scanners."""

    global _output_scanners

    if _output_scanners is None:
        _output_scanners = _build_output_scanners()
        logger.info("Loaded %d guardrail output scanners", len(_output_scanners))

    return _output_scanners


def _run_blocking_scanners(
    text: str,
    scanners: list[_Scanner],
    log_prefix: str,
) -> GuardResult:
    """Run blocking scanners against text."""

    for scanner in scanners:
        result = scanner.validator.validate(text, {})

        if result.outcome == scanner.block_on:
            logger.warning("Blocked %s by %s", log_prefix, scanner.name)
            return GuardResult(
                allowed=False,
                message=settings.guardrail_blocked_message,
            )

    return GuardResult(allowed=True, message=text)


def check_input(text: str) -> GuardResult:
    """Validate and mask a user message before retrieval.

    If PII / DetectPII is configured, PII is masked before the blocking scanners
    run. Returns ``GuardResult(allowed=False, ...)`` if any blocking scanner
    flags the masked text.
    """

    if not settings.guardrails_enabled:
        return GuardResult(allowed=True, message=text)

    checked_text = text

    if _pii_enabled(settings.guardrail_input_scanners):
        checked_text = _mask_pii(checked_text)

    return _run_blocking_scanners(
        text=checked_text,
        scanners=_get_input_scanners(),
        log_prefix="input",
    )


def check_output(prompt: str, output: str) -> GuardResult:
    """Validate and mask an LLM response before it reaches the caller.

    If PII / DetectPII is configured, PII is masked before the blocking scanners
    run. Returns ``GuardResult(allowed=False, ...)`` if any blocking scanner
    flags the masked output.
    """

    if not settings.guardrails_enabled:
        return GuardResult(allowed=True, message=output)

    checked_output = output

    if _pii_enabled(settings.guardrail_output_scanners):
        checked_output = _mask_pii(checked_output)

    return _run_blocking_scanners(
        text=checked_output,
        scanners=_get_output_scanners(),
        log_prefix="output",
    )
