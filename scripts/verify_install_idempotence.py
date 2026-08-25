#!/usr/bin/env python3
"""Verify a second repository setup skips dependency installation."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "canary-artifacts" / "second-install.log"
EXPECTED = "dependency installation skipped"


def refresh_checksum_manifest(directory: Path) -> None:
    manifest = directory / "SHA256SUMS"
    payloads = sorted(
        path
        for path in directory.iterdir()
        if path.is_file() and path != manifest
    )
    manifest.write_text(
        "".join(
            f"{sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
            for path in payloads
        ),
        encoding="utf-8",
        newline="\n",
    )


def main() -> int:
    result = subprocess.run(
        [sys.executable, "run.py", "install"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    output = f"{result.stdout}{result.stderr}"
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(output, encoding="utf-8", newline="")
    refresh_checksum_manifest(LOG.parent)
    print(output, end="")
    if result.returncode != 0:
        return result.returncode
    if EXPECTED not in output:
        print(f"Expected setup receipt was missing: {EXPECTED}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
