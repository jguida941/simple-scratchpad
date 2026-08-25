#!/usr/bin/env python3
"""Compatibility front door for the historical Scratchpad workflow."""

from __future__ import annotations

from pathlib import Path
import sys

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
SOURCE = REPOSITORY_ROOT / "src"
if str(SOURCE) not in sys.path:
    sys.path.insert(0, str(SOURCE))

from simple_scratchpad.cli import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main(default_root=REPOSITORY_ROOT))
