#!/usr/bin/env python3
"""Linter script for the RAG chatbot project.

Runs ruff check, ruff format check, and mypy via `uv run`.
ruff and mypy are declared as dev dependencies in pyproject.toml,
so no separate installation step is required.
"""

import os
import subprocess
import sys


def run(cmd: list[str], label: str) -> tuple[int, str]:
    print("\n" + "=" * 60)
    print(f"Running: {label}")
    print(f"Command: {' '.join(cmd)}")
    print("=" * 60)
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=os.getcwd())
    output = result.stdout
    if result.stderr:
        output += "\n" + result.stderr
    print(output)
    return result.returncode, output


def main() -> None:
    all_passed = True
    results: dict[str, tuple[str, str]] = {}

    # 1. ruff check
    rc, out = run(["uv", "run", "ruff", "check", "."], "ruff check")
    results["ruff check"] = ("pass" if rc == 0 else "fail", out)
    if rc != 0:
        all_passed = False

    # 2. ruff format --check
    rc, out = run(["uv", "run", "ruff", "format", "--check", "."], "ruff format (check)")
    results["ruff format"] = ("pass" if rc == 0 else "fail", out)
    if rc != 0:
        all_passed = False

    # 3. mypy
    rc, out = run(["uv", "run", "mypy", "."], "mypy")
    results["mypy"] = ("pass" if rc == 0 else "fail", out)
    if rc != 0:
        all_passed = False

    # Print summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    for tool, (status, _) in results.items():
        print(f"    {tool}: {status.upper()}")

    if all_passed:
        print("\nAll lint checks passed.")
        sys.exit(0)
    else:
        print("\nSome lint checks failed.")
        sys.exit(1)


if __name__ == "__main__":
    main()
