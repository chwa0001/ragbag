#!/usr/bin/env python3
"""Linter script for the RAG chatbot project.
Runs ruff check, ruff format check, and mypy.
Installs missing tools via pip install if needed.
"""

import os
import shutil
import subprocess
import sys


def is_available(name: str) -> bool:
    return shutil.which(name) is not None


def install(name: str) -> None:
    print(f"\nInstalling {name} via pip install...")
    subprocess.run([sys.executable, "-m", "pip", "install", name], check=True)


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
    # Install missing tools
    for tool in ["ruff", "mypy"]:
        if not is_available(tool):
            print(f"\n{tool} not found in PATH, installing...")
            install(tool)

    if not is_available("ruff"):
        install("ruff")

    all_passed = True
    results = {}

    # 1. ruff check
    rc, out = run(["ruff", "check", "."], "ruff check")
    results["ruff check"] = ("pass" if rc == 0 else "fail", out)
    if rc != 0:
        all_passed = False

    # Ensure ruff format is available before running
    if not is_available("ruff"):
        install("ruff")

    # 2. ruff format --check
    rc, out = run(["ruff", "format", "--check", "."], "ruff format (check)")
    results["ruff format"] = ("pass" if rc == 0 else "fail", out)
    if rc != 0:
        all_passed = False

    # 3. mypy
    rc, out = run(["mypy", "."], "mypy")
    results["mypy"] = ("pass" if rc == 0 else "fail", out)
    if rc != 0:
        all_passed = False

    # Print summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    for tool, (status, _) in results.items():
        print(f"   {tool}: {status.upper()}")

    if all_passed:
        print("\nAll lint checks passed.")
        sys.exit(0)
    else:
        print("\nSome lint checks failed.")
        sys.exit(1)


if __name__ == "__main__":
    main()
