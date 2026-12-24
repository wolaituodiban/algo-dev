"""Command-line handling for document checks."""

import argparse
from collections.abc import Callable
from pathlib import Path
import sys


def run_document_checks(description: str | None, check: Callable[[Path], int]) -> int:
    """Check every input in argument order and return the highest exit status."""
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("documents", nargs="+", type=Path)
    args = parser.parse_args()
    return max(map(check, args.documents), default=0)
