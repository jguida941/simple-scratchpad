#!/usr/bin/env python3
"""Bootstrap Simple Scratchpad into a local virtual environment and run it."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import tempfile
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
FINGERPRINT = VENV / ".scratchpad-fingerprint.json"
EXTRAS = ("gui", "gui-test", "web", "test")
QUARANTINE_NAME = re.compile(r"\.venv\.quarantine-\d{8}T\d{6}Z(?:-\d+)?")


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def desired_fingerprint(extras: tuple[str, ...]) -> dict[str, object]:
    return {
        "schema": 2,
        "project_root": str(ROOT.resolve()),
        "bootstrap_python": bootstrap_python(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "extras": sorted(set(extras)),
        "pyproject_sha256": hashlib.sha256((ROOT / "pyproject.toml").read_bytes()).hexdigest(),
    }


def bootstrap_python() -> str:
    return str(Path(getattr(sys, "_base_executable", sys.executable)).resolve())


def _linked(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _require_local_directory(path: Path) -> None:
    if path.parent != ROOT or _linked(path) or not path.is_dir():
        raise ValueError(f"Refusing linked or non-directory environment path: {path}")


def _regular_file(path: Path) -> bool:
    return path.is_file() and not _linked(path)


def _refuse_running_from(path: Path) -> None:
    if any(
        candidate.resolve().is_relative_to(path.resolve())
        for candidate in (Path(sys.prefix), Path.cwd())
    ):
        raise ValueError(f"Exit the environment and its directory before changing {path.name}.")


def environment_usable() -> bool:
    try:
        _require_local_directory(VENV)
        python = venv_python()
        config = VENV / "pyvenv.cfg"
        if not python.is_file() or not _regular_file(config):
            return False
        settings = dict(
            (key.strip().lower(), value.strip().lower())
            for line in config.read_text(encoding="utf-8").splitlines()
            if "=" in line
            for key, value in [line.split("=", 1)]
        )
        if settings.get("include-system-site-packages") != "false":
            return False
        result = subprocess.run(
            [
                str(python), "-I", "-c",
                "import pathlib, platform, sys; raise SystemExit(0 if "
                "sys.prefix != sys.base_prefix and "
                "pathlib.Path(sys.prefix).resolve() == pathlib.Path(sys.argv[1]).resolve() "
                "and platform.python_version() == sys.argv[2] else 1)",
                str(VENV), platform.python_version(),
            ],
            cwd=ROOT, check=False,
        )
        return result.returncode == 0
    except (OSError, UnicodeError, ValueError):
        return False


def read_fingerprint() -> dict[str, object] | None:
    try:
        if not _regular_file(FINGERPRINT):
            return None
        value = json.loads(FINGERPRINT.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def recorded_extras(fingerprint: dict[str, object] | None) -> tuple[str, ...]:
    if fingerprint is None or fingerprint.get("schema") not in (1, 2):
        return ()
    values = fingerprint.get("extras")
    if not isinstance(values, list) or not all(
        isinstance(item, str) and item in EXTRAS for item in values
    ):
        return ()
    return tuple(sorted(set(values)))


def quarantine_environment() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate = ROOT / f".venv.quarantine-{stamp}"
    ordinal = 2
    _require_local_directory(VENV)
    _refuse_running_from(VENV)
    while os.path.lexists(candidate):
        candidate = ROOT / f".venv.quarantine-{stamp}-{ordinal}"
        ordinal += 1
    VENV.rename(candidate)
    print(f"Quarantined unusable or relocated environment at {candidate.name}")
    print("Use python run.py status to inspect retained environments.")
    return candidate


def _pip_environment() -> dict[str, str]:
    # Do not let a pip target, prefix, or cache setting redirect this install.
    environment = {
        key: value for key, value in os.environ.items()
        if not key.upper().startswith("PIP_")
    }
    environment["PIP_CONFIG_FILE"] = os.devnull
    return environment


def _write_fingerprint(value: dict[str, object]) -> None:
    fd, name = tempfile.mkstemp(prefix=".scratchpad-fingerprint-", dir=VENV)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, FINGERPRINT)
    finally:
        temporary.unlink(missing_ok=True)


def ensure_environment(extras: tuple[str, ...], *, refresh: bool = False) -> Path:
    if not all(extra in EXTRAS for extra in extras):
        raise ValueError("Unknown dependency profile")
    current = None
    if os.path.lexists(VENV):
        _require_local_directory(VENV)
        current = read_fingerprint()
        relocated = (
            current is not None and current.get("schema") == 2
            and current.get("project_root") != str(ROOT.resolve())
        )
        if relocated or not environment_usable():
            quarantine_environment()
            current = None
    if not VENV.exists():
        subprocess.run(
            [bootstrap_python(), "-I", "-m", "venv", str(VENV)],
            cwd=ROOT, check=True,
        )
        if not environment_usable():
            raise ValueError("The new interpreter is not an isolated local virtual environment.")

    # A front door requests a minimum dependency set, not an exclusive profile.
    combined = tuple(sorted(set(extras) | set(recorded_extras(current))))
    desired = desired_fingerprint(combined)
    if refresh or current != desired:
        # An unsuccessful install must not leave a current setup receipt.
        FINGERPRINT.unlink(missing_ok=True)
        suffix = f"[{','.join(combined)}]" if combined else ""
        pip = [str(venv_python()), "-I", "-m", "pip", "--isolated"]
        environment = _pip_environment()
        subprocess.run(
            [*pip, "install", "--require-virtualenv", "--no-cache-dir",
             "--disable-pip-version-check", "-e", f".{suffix}"],
            cwd=ROOT, env=environment, check=True,
        )
        subprocess.run([*pip, "check"], cwd=ROOT, env=environment, check=True)
        _write_fingerprint(desired)
    else:
        print("Local environment is current; dependency installation skipped.")
    return venv_python()


def environment_paths(*, quarantines_only: bool = False) -> tuple[Path, ...]:
    return tuple(sorted(
        (path for path in ROOT.iterdir()
         if QUARANTINE_NAME.fullmatch(path.name)
         or (not quarantines_only and path == VENV)),
        key=lambda path: path.name,
    ))


def _managed_environment(path: Path) -> bool:
    try:
        _require_local_directory(path)
        return (
            _regular_file(path / "pyvenv.cfg")
            or _regular_file(path / FINGERPRINT.name)
        )
    except (OSError, ValueError):
        return False


def _directory_bytes(path: Path) -> int:
    """Count logical file bytes without traversing links or reparse points."""
    total = 0
    for child in path.iterdir():
        if _linked(child):
            continue
        if child.is_dir():
            total += _directory_bytes(child)
        elif child.is_file():
            total += child.stat().st_size
    return total


def environment_status(*, quarantines_only: bool = False) -> tuple[Path, ...]:
    print(f"Checkout: {ROOT}")
    paths = environment_paths(quarantines_only=quarantines_only)
    if not paths:
        print("No matching checkout-local environments.")
    for path in paths:
        if not _managed_environment(path):
            print(f"  {path.name}: unrecognized or linked path; cleanup will refuse it")
            continue
        size = _directory_bytes(path) / (1024 * 1024)
        print(f"  {path.name}: {size:,.1f} MiB (logical file size)")
    if not quarantines_only and VENV in paths and _managed_environment(VENV):
        extras = ", ".join(recorded_extras(read_fingerprint())) or "none recorded"
        print(f"Requested extras in setup receipt: {extras}")
        print("The receipt does not establish that no other packages are installed.")
    print("Other checkouts and shared pip caches are outside this cleanup scope.")
    return paths


def clean_environments(*, confirmed: bool, quarantines_only: bool = False) -> int:
    paths = environment_status(quarantines_only=quarantines_only)
    if not confirmed:
        print("Preview only. Close Scratchpad and rerun with --yes to remove these environments.")
        return 0
    # Validate the entire selection before deleting any directory.
    for path in paths:
        if not _managed_environment(path):
            raise ValueError(f"Refusing to delete unrecognized environment: {path}")
        _refuse_running_from(path)
    for path in paths:
        if not _managed_environment(path):
            raise ValueError(f"Environment changed during cleanup: {path}")
        shutil.rmtree(path)
        print(f"Removed {path.name}")
    if any(os.path.lexists(path) for path in paths):
        raise OSError("Cleanup incomplete: an environment directory remains.")
    print("Uninstall finished. Environments were deleted directly, not moved to Trash.")
    print("Notes and workspace configuration were retained.")
    print("Run an install or launch command to recreate dependencies when needed.")
    return 0


def usage() -> None:
    print(
        "Usage:\n"
        "  python run.py [gui] [--root DIR]\n"
        "  python run.py web [--root DIR] [--port PORT]\n"
        "  python run.py cli [scratchpad arguments]\n"
        "  python run.py install [--cli-only | --gui-only | --web-only]\n"
        "  python run.py test [pytest arguments]\n"
        "  python run.py canary [--output DIR]\n"
        "  python run.py status\n"
        "  python run.py uninstall [--quarantines-only] [--yes]\n"
        "  python run.py clean [--quarantines-only] [--yes]  (alias for uninstall)\n"
        "Uninstall previews by default; --yes permanently removes the local dependencies.\n"
        "Add --refresh to force dependency reconciliation on an install or launch."
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    refresh = "--refresh" in args
    args = [arg for arg in args if arg != "--refresh"]
    commands = {"gui", "web", "cli", "install", "test", "canary", "status", "clean", "uninstall", "help"}
    if args and args[0] in commands:
        command = args.pop(0)
    elif not args or args[0].startswith("-"):
        command = "gui"
    else:
        raise ValueError(f"Unknown command {args[0]!r}. See python run.py help.")
    if command == "help" or (
        command in {"gui", "install", "status", "clean", "uninstall"}
        and args in (["--help"], ["-h"])
    ):
        usage()
        return 0
    if command == "status":
        if args or refresh:
            raise ValueError("status does not take arguments")
        environment_status()
        return 0
    if command in {"clean", "uninstall"}:
        if refresh or any(arg not in {"--yes", "--quarantines-only"} for arg in args):
            raise ValueError(f"{command} accepts only --yes and --quarantines-only")
        return clean_environments(
            confirmed="--yes" in args,
            quarantines_only="--quarantines-only" in args,
        )
    if command == "install":
        profiles = {
            "--cli-only": (),
            "--gui-only": ("gui",),
            "--web-only": ("web",),
        }
        if len(args) > 1 or (args and args[0] not in profiles):
            raise ValueError("install accepts at most one of --cli-only, --gui-only, --web-only")
        extras = profiles[args[0]] if args else ("gui", "web")
        ensure_environment(extras, refresh=refresh)
        print(f"Installed requested profile: {', '.join(extras) or 'CLI only'}.")
        if args:
            print("Existing extras are retained; uninstall first to start with a minimal environment.")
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
        return subprocess.run(
            [str(python), "-m", "simple_scratchpad.canary", *args],
            cwd=ROOT, env=environment, check=False,
        ).returncode
    if command == "web":
        python = ensure_environment(("web",), refresh=refresh)
        return subprocess.run(
            [str(python), "-m", "simple_scratchpad.web", *args],
            cwd=ROOT,
            check=False,
        ).returncode
    python = ensure_environment(("gui",), refresh=refresh)
    return subprocess.run([str(python), "-m", "simple_scratchpad.gui", *args], cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
