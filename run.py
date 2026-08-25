#!/usr/bin/env python3
"""Bootstrap Simple Scratchpad into a local virtual environment and run it."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
FINGERPRINT = VENV / ".scratchpad-fingerprint.json"


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def desired_fingerprint(extras: tuple[str, ...]) -> dict[str, object]:
    return {
        "schema": 1,
        "bootstrap_python": str(Path(sys.executable).resolve()),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "extras": list(extras),
        "pyproject_sha256": hashlib.sha256((ROOT / "pyproject.toml").read_bytes()).hexdigest(),
    }


def environment_usable() -> bool:
    python = venv_python()
    if not python.is_file():
        return False
    result = subprocess.run(
        [str(python), "-c", "import sys; raise SystemExit(0 if sys.prefix != sys.base_prefix else 1)"],
        cwd=ROOT,
        check=False,
    )
    return result.returncode == 0


def quarantine_environment() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate = ROOT / f".venv.quarantine-{stamp}"
    ordinal = 2
    while candidate.exists():
        candidate = ROOT / f".venv.quarantine-{stamp}-{ordinal}"
        ordinal += 1
    VENV.rename(candidate)
    print(f"Quarantined unusable environment at {candidate.name}")
    return candidate


def ensure_environment(extras: tuple[str, ...], *, refresh: bool = False) -> Path:
    desired = desired_fingerprint(extras)
    if VENV.exists() and not environment_usable():
        quarantine_environment()
    if not VENV.exists():
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], cwd=ROOT, check=True)
    current = None
    if FINGERPRINT.is_file():
        try:
            current = json.loads(FINGERPRINT.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            current = None
    if refresh or current != desired:
        suffix = f"[{','.join(extras)}]" if extras else ""
        subprocess.run(
            [str(venv_python()), "-m", "pip", "install", "--disable-pip-version-check", "-e", f".{suffix}"],
            cwd=ROOT,
            check=True,
        )
        FINGERPRINT.write_text(json.dumps(desired, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    else:
        print("Local environment is current; dependency installation skipped.")
    return venv_python()


def usage() -> None:
    print(
        "Usage:\n"
        "  python run.py [gui] [--root DIR]\n"
        "  python run.py web [--root DIR] [--port PORT]\n"
        "  python run.py cli [scratchpad arguments]\n"
        "  python run.py install [--cli-only]\n"
        "  python run.py test [pytest arguments]\n"
        "  python run.py canary [--output DIR]\n"
        "Add --refresh to force dependency reconciliation."
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    refresh = "--refresh" in args
    args = [arg for arg in args if arg != "--refresh"]
    command = (
        args.pop(0)
        if args and args[0] in {"gui", "web", "cli", "install", "test", "canary", "help"}
        else "gui"
    )
    if command == "help":
        usage()
        return 0
    if command == "install":
        cli_only = "--cli-only" in args
        unexpected = [arg for arg in args if arg != "--cli-only"]
        if unexpected:
            raise SystemExit(f"unexpected install arguments: {' '.join(unexpected)}")
        ensure_environment(() if cli_only else ("gui", "web"), refresh=refresh)
        print(
            "Installed the CLI-only environment."
            if cli_only
            else "Installed the CLI, desktop, and local web environments."
        )
        return 0
    if command == "cli":
        python = ensure_environment((), refresh=refresh)
        return subprocess.run([str(python), "-m", "simple_scratchpad.cli", *args], cwd=ROOT, check=False).returncode
    if command == "test":
        python = ensure_environment(("gui", "gui-test", "web", "test"), refresh=refresh)
        environment = os.environ.copy()
        environment.setdefault("QT_QPA_PLATFORM", "offscreen")
        return subprocess.run([str(python), "-m", "pytest", *args], cwd=ROOT, env=environment, check=False).returncode
    if command == "canary":
        python = ensure_environment(("gui", "web"), refresh=refresh)
        environment = os.environ.copy()
        environment.setdefault("QT_QPA_PLATFORM", "offscreen")
        result = subprocess.run([str(python), "-m", "simple_scratchpad.canary", *args], cwd=ROOT, env=environment, check=False)
        if result.returncode == 0:
            ensure_environment(("gui", "web"))
        return result.returncode
    if command == "web":
        python = ensure_environment(("web",), refresh=refresh)
        return subprocess.run(
            [str(python), "-m", "simple_scratchpad.web", *args],
            cwd=ROOT,
            check=False,
        ).returncode
    python = ensure_environment(("gui", "web"), refresh=refresh)
    return subprocess.run([str(python), "-m", "simple_scratchpad.gui", *args], cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
