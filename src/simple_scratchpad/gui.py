"""Optional native Qt launcher and root-selection policy."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from . import __version__
from .core import ScratchpadRepository, validate_index_markers


def _qt():
    try:
        from PySide6 import QtCore, QtWidgets
    except ImportError as exc:  # pragma: no cover - base-wheel contract
        raise RuntimeError(
            "The desktop app requires the 'gui' extra: pip install 'simple-scratchpad[gui]'"
        ) from exc
    return QtCore, QtWidgets


QtCore, QtWidgets = _qt()

# Public compatibility imports remain here while implementations stay focused.
from .qt_dialogs import CaptureDialog, SettingsDialog  # noqa: E402
from .qt_workbench import MainWindow  # noqa: E402


def _is_initialized_root(path: Path) -> bool:
    readme = path / "README.md"
    config = path / "scratchpad.toml"
    if not path.is_dir():
        return False
    if config.is_file():
        try:
            from .configuration import ConfigStore

            ConfigStore(path).load()
            return True
        except (OSError, UnicodeError, ValueError):
            return False
    if not readme.is_file():
        return False
    try:
        start, end = validate_index_markers(readme.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return False
    return start is not None and end is not None


def resolve_gui_root(explicit: str | None, settings: QtCore.QSettings) -> Path | None:
    for raw in (explicit, os.environ.get("SCRATCHPAD_ROOT")):
        if raw:
            path = Path(str(raw)).expanduser().resolve()
            if path.is_dir():
                return path
    for raw in (settings.value("lastRoot"), str(Path.cwd())):
        if raw:
            path = Path(str(raw)).expanduser().resolve()
            if _is_initialized_root(path):
                return path
    selected = QtWidgets.QFileDialog.getExistingDirectory(None, "Choose or initialize a Scratchpad")
    return Path(selected).resolve() if selected else None


def prepare_gui_repository(root: str | Path) -> ScratchpadRepository:
    """Open an intentionally selected root without claiming an ordinary cwd."""

    repository = ScratchpadRepository(root)
    if not repository.projection_manager.config.path.exists():
        repository.initialize()
    return repository


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Simple Scratchpad desktop app")
    parser.add_argument("--root")
    parser.add_argument("--screenshot", help=argparse.SUPPRESS)
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["scratchpad-gui"])
    app.setApplicationName("Simple Scratchpad")
    app.setOrganizationName("SimpleScratchpad")
    settings = QtCore.QSettings()
    root = resolve_gui_root(args.root, settings)
    if root is None:
        return 0
    repository = prepare_gui_repository(root)
    settings.setValue("lastRoot", str(root))
    window = MainWindow(repository)
    window.show()
    if args.screenshot:
        window.statusBar().showMessage(f"{len(repository.notes())} artifacts • {root.name}")
        app.processEvents()
        image = window.grab()
        if not image.save(args.screenshot):
            raise OSError(f"could not save screenshot: {args.screenshot}")
        window.close()
        return 0
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
