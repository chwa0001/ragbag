"""Tests for the calculation service (safe numexpr evaluation).

Covers: valid arithmetic, math functions, oversized input, empty input, and
sandbox isolation (no code execution, no attribute access).
"""

import math

from app.services.calculation_service import evaluate_expression

# ---------------------------------------------------------------------------
# Valid arithmetic
# ---------------------------------------------------------------------------


def test_integer_addition():
    result = evaluate_expression("2 + 3")
    assert result["status"] == "success"
    assert result["value"] == 5
    assert result["error"] is None


def test_multiplication_and_division():
    result = evaluate_expression("(3 + 4) * sqrt(9) / 100")
    assert result["status"] == "success"
    # (3+4)*3/100 = 21/100 = 0.21
    assert abs(float(result["value"]) - 0.21) < 1e-6


def test_power():
    result = evaluate_expression("2 ** 10")
    assert result["status"] == "success"
    assert result["value"] == 1024


def test_integer_division():
    result = evaluate_expression("10 / 3")
    assert result["status"] == "success"
    assert abs(float(result["value"]) - 10/3) < 1e-6


def test_modulo():
    result = evaluate_expression("10 % 3")
    assert result["status"] == "success"
    assert result["value"] == 1


def test_boolean_comparison():
    result = evaluate_expression("2 < 3")
    assert result["status"] == "success"
    assert result["value"] is True


# ---------------------------------------------------------------------------
# Valid math functions
# ---------------------------------------------------------------------------


def test_sqrt():
    result = evaluate_expression("sqrt(16)")
    assert result["status"] == "success"
    assert result["value"] == 4


def test_log():
    result = evaluate_expression("log(8)")
    assert result["status"] == "success"
    assert abs(float(result["value"]) - math.log(8)) < 1e-6


def test_sin():
    result = evaluate_expression("sin(0)")
    assert result["status"] == "success"
    assert result["value"] == 0.0


def test_float_arithmetic():
    result = evaluate_expression("3.14 * 2")
    assert result["status"] == "success"
    assert abs(float(result["value"]) - 6.28) < 1e-6


# ---------------------------------------------------------------------------
# Invalid / edge-case input
# ---------------------------------------------------------------------------


def test_empty_string():
    result = evaluate_expression("")
    assert result["status"] == "error"
    assert result["value"] is None
    assert result["error"] is not None


def test_whitespace_only():
    result = evaluate_expression("    ")
    assert result["status"] == "error"
    assert result["value"] is None


def test_oversized_expression():
    result = evaluate_expression("1" * 5_000)
    assert result["status"] == "error"
    assert "too long" in (result["error"] or "").lower()


def test_malformed_expression():
    # numexpr will raise on undefined names / invalid syntax
    result = evaluate_expression("2 + + + +")
    assert result["status"] == "error"
    assert result["value"] is None


def test_malformed_brackets():
    result = evaluate_expression("(1 + 2")
    assert result["status"] == "error"
    assert result["value"] is None


# ---------------------------------------------------------------------------
# Security: sandbox isolation
# ---------------------------------------------------------------------------


def test_no_import():
    result = evaluate_expression('__import__("os")')
    assert result["status"] == "error"
    assert result["value"] is None
    assert "traceback" not in (result["error"] or "").lower()


def test_no_os():
    result = evaluate_expression('os.system("ls")')
    assert result["status"] == "error"
    assert result["value"] is None


def test_no_eval():
    result = evaluate_expression("eval('1+1')")
    assert result["status"] == "error"
    assert result["value"] is None


def test_no_attribute_access():
    # numexpr blocks attribute access via its sanitiser (dot is a forbidden char
    # in bare-name context, but string literals with dots are fine — test the
    # class/dunder case which is what matters for security)
    result = evaluate_expression("().__class__.__bases__")
    assert result["status"] == "error"
    assert result["value"] is None


def test_non_string_input():
    result = evaluate_expression(123)   # type: ignore[arg-type]
    assert result["status"] == "error"
    assert result["value"] is None
    assert result["error"] is not None
