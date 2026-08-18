#!/usr/bin/env python3
"""Inspect and clean the ChromaDB knowledge base from the command line.

Usage:
    uv run python scripts/kb_inspect.py             # list sources and chunk counts
    uv run python scripts/kb_inspect.py --purge NOTE.md    # remove one source's chunks
"""

import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402
from app.rag.pipeline import list_knowledge_base, purge_source  # noqa: E402


def print_summary(summary: dict[str, Any]) -> None:
    """Print a human-readable view of the knowledge base contents."""
    total = int(summary.get("total_chunks", 0))
    source_count = int(summary.get("source_count", 0))
    sources = summary.get("sources", [])

    print("=" * 60)
    print(f"Knowledge base: {source_count} source(s), {total} chunk(s)")
    print("=" * 60)
    if not sources:
        print("(empty)")
        return
    for entry in sources:
        print(f"  {entry['source']:<40} {int(entry['chunks'])} chunk(s)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect or purge the knowledge base.")
    parser.add_argument(
        "--purge",
        metavar="SOURCE",
        help="Delete all chunks for the given source (file name), e.g. note.md",
    )
    args = parser.parse_args()

    persist_dir = settings.chroma_persist_directory

    if args.purge:
        deleted = purge_source(args.purge, persist_dir=persist_dir)
        print(f"Purged {deleted} chunk(s) for source: {args.purge}")
    else:
        print_summary(list_knowledge_base(persist_dir=persist_dir))


if __name__ == "__main__":
    main()
