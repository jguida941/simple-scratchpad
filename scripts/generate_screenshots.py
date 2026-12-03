#!/usr/bin/env python3
"""Regenerate README screenshots from a disposable synthetic NodePad workspace."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))


def ensure_gui_interpreter() -> None:
    """Use the project environment created by ``run.py`` when necessary."""

    if importlib.util.find_spec("PySide6") is not None:
        return

    relative = Path("Scripts/python.exe") if os.name == "nt" else Path("bin/python")
    project_python = ROOT / ".venv" / relative
    if project_python.is_file() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        os.execv(
            str(project_python),
            [str(project_python), str(Path(__file__).resolve()), *sys.argv[1:]],
        )

    raise SystemExit("PySide6 is unavailable; run `python run.py install` first.")


ensure_gui_interpreter()

from PySide6 import QtCore, QtGui, QtWidgets

from nodepad import CreateNoteRequest, NodePadRepository
from nodepad.desktop_design import apply_desktop_theme
from nodepad.gui import CaptureDialog, MainWindow
from nodepad.models import GitHubDestination
from nodepad.promotion import PromotionService
from nodepad.qt_dialogs import SettingsDialog


class TerminalShot(QtWidgets.QWidget):
    def __init__(self, title: str, text: str) -> None:
        super().__init__()
        self.resize(1040, 560)
        self.setWindowTitle(title)
        layout = QtWidgets.QVBoxLayout(self)
        header = QtWidgets.QLabel(f"  ●  ●  ●     {title}")
        header.setStyleSheet("background:#252a34;color:#e6e8ee;padding:10px;font-weight:600")
        output = QtWidgets.QPlainTextEdit(text.rstrip())
        output.setReadOnly(True)
        output.setStyleSheet("background:#11151c;color:#dbe5f5;border:0;padding:14px")
        font = QtGui.QFont("Menlo")
        font.setStyleHint(QtGui.QFont.Monospace)
        font.setPointSize(14)
        output.setFont(font)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(header)
        layout.addWidget(output)


def save(
    widget: QtWidgets.QWidget,
    path: Path,
    app: QtWidgets.QApplication,
    *,
    size: tuple[int, int] | None = None,
) -> None:
    widget.show()
    app.processEvents()
    if size is not None:
        widget.resize(*size)
        app.processEvents()
    if not widget.grab().save(str(path)):
        raise OSError(f"could not save {path}")
    widget.close()


def trash_workflow_text(
    trashed: str,
    listing: str,
    restored: str,
    entry_id: str,
) -> str:
    """Build a stable transcript without painting a run-specific trash id."""

    placeholder = "<entry-id>"

    def stable(text: str) -> str:
        without_id = text.replace(entry_id, placeholder)
        return re.sub(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",
            "<deleted-at>",
            without_id,
        )

    return (
        "$ nodepad trash put ideas/capture-latency.md\n"
        + stable(trashed)
        + "\n$ nodepad trash list\n"
        + stable(listing)
        + f"\n$ nodepad trash restore {placeholder}\n"
        + stable(restored)
    )


def stage_publication_example(window: MainWindow, target: Path) -> None:
    """Preview an actual Git diff using a local destination repository."""

    def git(*arguments: str) -> None:
        subprocess.run(["git", *arguments], cwd=target, capture_output=True, check=True)

    target.mkdir()
    git("init", "-b", "main")
    (target / "README.md").write_text(
        "# Course notes\n\nReference material for the study group.\n",
        encoding="utf-8",
    )
    git("add", "README.md")
    git(
        "-c", "user.name=NodePad Demo", "-c", "user.email=demo@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-m", "Add course README",
    )

    def run(arguments: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        if arguments[:4] == ["gh", "repo", "clone", "octocat/course-notes"]:
            _, _, _, _, checkout, _, *clone_options = arguments
            arguments = ["git", "clone", *clone_options, target.as_uri(), checkout]
        return subprocess.run(arguments, **kwargs)

    service = PromotionService(window.application, runner=run)
    panel = window.promotion_panel
    paths = {"ideas/backyard-project.md", "research/local-first-knowledge.md"}
    for row in range(panel.note_selector.count()):
        item = panel.note_selector.item(row)
        checked = item.data(QtCore.Qt.UserRole) in paths
        item.setCheckState(QtCore.Qt.Checked if checked else QtCore.Qt.Unchecked)
    plan = service.prepare(panel.selected_paths(), "course-docs")
    diff = service.preview(plan.id)
    panel.show_prepared(service.read(plan.id), diff)


def main() -> int:
    output = ROOT / "docs" / "images"
    output.mkdir(parents=True, exist_ok=True)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["screenshot-generator"])
    with tempfile.TemporaryDirectory(prefix="nodepad-screenshots-") as raw:
        demo = Path(raw) / "demo-nodepad"
        demo.mkdir()
        repo = NodePadRepository(demo)
        repo.initialize("Demo NodePad")
        repo.create(CreateNoteRequest("classes", "Control-flow Recovery", "## Lecture notes\n\nDominators reveal natural loops.\n\n- Identify leaders\n- Build basic blocks\n- Recover edges", "CS410"))
        repo.create(CreateNoteRequest("research", "Local-first Knowledge", "## Finding\n\nMarkdown stays canonical while the README is a replaceable view."))
        repo.create(
            CreateNoteRequest(
                "ideas",
                "Backyard Project",
                "## Sketch\n\nList materials and choose a planting weekend.",
            )
        )

        window = MainWindow(repo)
        window.activate_view("all")
        window.resize(1440, 900)
        window.show()
        app.processEvents()
        window.notes_tree.setCurrentItem(window.notes_tree.topLevelItem(0).child(0))
        app.processEvents()
        window.preview_action.trigger()
        window.statusBar().showMessage("3 notes • demo-nodepad")
        save(window, output / "gui-overview.png", app)

        compact_window = MainWindow(repo)
        compact_window.notes_tree.setCurrentItem(
            compact_window.notes_tree.topLevelItem(0).child(0)
        )
        save(
            compact_window,
            output / "gui-compact.png",
            app,
            size=(1040, 680),
        )

        repo.projection_manager.config.add_destination(
            GitHubDestination(
                "course-docs",
                "octocat/course-notes",
                "docs/notes",
                "main",
                catalog_path="README.md",
                catalog_create=True,
                catalog_preserve_categories=True,
            )
        )
        github_window = MainWindow(repo)
        github_window.activate_view("promotions")
        stage_publication_example(github_window, Path(raw) / "course-notes")
        save(github_window, output / "gui-github.png", app, size=(1440, 900))

        repo.projection_manager.config.set("appearance.theme", "dark")
        dark_window = MainWindow(repo)
        dark_window.activate_view("all")
        save(dark_window, output / "gui-dark.png", app, size=(1440, 900))

        settings = SettingsDialog(repo.projection_manager.config)
        settings.tabs.setCurrentIndex(
            next(index for index in range(settings.tabs.count())
                 if settings.tabs.tabText(index) == "Workspace")
        )
        save(settings, output / "gui-settings.png", app, size=(900, 700))

        repo.projection_manager.config.set("appearance.theme", "light")
        apply_desktop_theme(app, "light")

        capture = CaptureDialog()
        capture.category.setCurrentText("research")
        capture.title.setText("Release checklist notes")
        capture.destination.setText("binary-workbench")
        capture.body.setPlainText(
            "## Follow-up\n\nReview the release checklist before publishing.\n\n"
            "- Confirm the version\n- Run the supported commands"
        )
        save(capture, output / "gui-capture.png", app)

        env = os.environ.copy()
        env["PYTHONPATH"] = str(SRC)

        def cli(*arguments: str, input_text: str | None = None) -> str:
            result = subprocess.run(
                [sys.executable, "-m", "nodepad.cli", "--root", str(demo), *arguments],
                input=input_text,
                text=True,
                capture_output=True,
                env=env,
                check=True,
            )
            return result.stdout

        interactive_input = "4\nCapture latency\ny\nFast capture keeps ideas alive.\n::end\n"
        created = cli("add", input_text=interactive_input).strip().splitlines()[-1]
        capture_text = (
            "$ nodepad add\n\nWhat are you adding?\n"
            "  1. Class note\n  2. Architecture/design\n  3. Research\n"
            "  4. Idea\n  5. Misc\n  6. Custom folder\n> 4\n"
            "Title: Capture latency\nAdd the text now? [y/N]: y\n"
            "Paste text below.\nEnter a line containing only ::end when finished.\n\n"
            "Fast capture keeps ideas alive.\n::end\n\n" + created
        )
        save(TerminalShot("Interactive capture | demo-nodepad", capture_text), output / "cli-capture.png", app)

        workflow = (
            "$ nodepad list\n" + cli("list") + "\n"
            "$ nodepad search canonical\n" + cli("search", "canonical") + "\n"
            "$ nodepad doctor\n" + cli("doctor")
        )
        save(TerminalShot("List, search, and doctor | demo-nodepad", workflow), output / "cli-workflow.png", app)

        trashed = cli("trash", "put", "ideas/capture-latency.md")
        entry_id = trashed.strip().rsplit(" ", 1)[-1]
        trash_listing = cli("trash", "list")
        restored = cli("trash", "restore", entry_id)
        trash_workflow = trash_workflow_text(trashed, trash_listing, restored, entry_id)
        save(TerminalShot("Recoverable trash | demo-nodepad", trash_workflow), output / "cli-trash-restore.png", app)
    print(f"Wrote nine synthetic screenshots to {output.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
