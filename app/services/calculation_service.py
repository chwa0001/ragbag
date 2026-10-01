"""Safe arithmetic evaluation via ``numexpr`` for the ``calculate`` agent tool.

``numexpr`` is a sandboxed numeric expression evaluator: it has no access to
Python builtins, file I/O, or attribute access, so it can run model-supplied
expressions without the risk of arbitrary code execution. This module wraps it
behind a small ``evaluate_expression`` contract that always returns a
``{status, value, error}`` dict and never leaks a raw traceback to the caller.
"""

import logging

import numexpr  # type: ignore[import-untyped]

from app.config import settings

logger = logging.getLogger(__name__)

_MAX_LENGTH = settings.calc_max_length


def _is_zero_dim_scalar(value: object) -> bool:
    """Return True when ``value`` is a 0-d numpy scalar/ndarray result.

    ``numexpr.evaluate`` returns 0-d ``ndarray`` objects for plain arithmetic;
    ``ndim == 0`` identifies scalars so we can extract a Python number instead of
    an array object the model cannot read.
    """
    try:
        return getattr(value, "ndim", 1) == 0
    except AttributeError:
        return False


def _to_scalar(value: object) -> object:
    """Coerce a 0-d numpy result to a native Python number/bool.

    0-d ndarrays and 0-d scalars expose ``.item()``; non-scalar results (e.g. a
    length-1 list/array the model might have produced) fall back to ``str`` so
    the caller always gets a displayable value.
    """
    if _is_zero_dim_scalar(value):
        try:
            return value.item()   # type: ignore[attr-defined]
        except (AttributeError, ValueError, TypeError):
            return str(value)
    return str(value)


def evaluate_expression(expr: str) -> dict[str, object]:
    """Safely evaluate a numeric expression and return ``{status, value, error}``.

    ``status`` is ``"success"`` on a valid result (carrying the numeric
    ``value``) or ``"error"`` for empty/oversized/malformed input (carrying a
    safe ``error`` message). ``numexpr`` is sandboxed, but the length cap and
    exception handling here give a second line of defence and keep the response
    bounded.
    """
    if not isinstance(expr, str):
        return {"status": "error", "value": None, "error": "Expression must be a string."}

    text = expr.strip()
    if not text:
        return {"status": "error", "value": None, "error": "Expression is empty."}
    if len(text) > _MAX_LENGTH:
        return {
            "status": "error",
            "value": None,
            "error": "Expression is too long.",
        }

    try:
        result = numexpr.evaluate(text)
    except Exception as exc:  # noqa: BLE001 - never leak raw tracebacks
        logger.info("calculation failed for %r: %s", text, type(exc).__name__)
        return {
            "status": "error",
            "value": None,
            "error": "Could not evaluate the expression.",
        }

    return {"status": "success", "value": _to_scalar(result), "error": None}
