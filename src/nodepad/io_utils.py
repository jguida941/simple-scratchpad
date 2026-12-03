"""Small, dependency-free filesystem primitives shared by all adapters.

The application treats captured text and configuration as user data.  Writes
therefore go through one durable replace primitive instead of letting each
frontend invent its own sequencing.
"""

from __future__ import annotations

import os
from pathlib import Path
import tempfile


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Replace *path* atomically after flushing the complete new payload."""

    path.parent.mkdir(parents=True, exist_ok=True)
    existing_mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd, raw = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(raw)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temporary, existing_mode)
        except OSError:
            pass
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))
