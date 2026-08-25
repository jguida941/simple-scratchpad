"""In-app onboarding and help for the native Scratchpad interface."""

from __future__ import annotations

import platform

from PySide6 import QtCore, QtWidgets

from . import __version__


HELP_TOPICS = (
    "Create a note",
    "Find your work",
    "Write and preview",
    "Save and recover",
    "Modes and portable files",
    "Catalogs and README ownership",
    "GitHub promotions",
    "Workspace roots",
    "Keyboard shortcuts",
)


class HelpPage(QtWidgets.QWidget):
    """A discoverable Getting Started surface rather than README-only help."""

    newRequested = QtCore.Signal()
    settingsRequested = QtCore.Signal()
    openFolderRequested = QtCore.Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("helpPage")
        self.setAccessibleName("Getting Started")

        page_layout = QtWidgets.QVBoxLayout(self)
        page_layout.setContentsMargins(24, 24, 24, 24)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setObjectName("helpScroll")
        page_layout.addWidget(scroll)

        content = QtWidgets.QWidget()
        content.setObjectName("helpContent")
        content.setMaximumWidth(820)
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(32, 24, 32, 32)
        layout.setSpacing(24)

        eyebrow = QtWidgets.QLabel("SIMPLE SCRATCHPAD")
        eyebrow.setProperty("role", "eyebrow")
        title = QtWidgets.QLabel("Getting Started")
        title.setProperty("role", "helpTitle")
        intro = QtWidgets.QLabel(
            "Capture notes, tasks, code, and research as ordinary local files. "
            "The desktop, web, and CLI interfaces all use the same workspace rules."
        )
        intro.setWordWrap(True)
        intro.setMaximumWidth(720)
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(intro)

        actions = QtWidgets.QHBoxLayout()
        create = QtWidgets.QPushButton("Create a note")
        create.setObjectName("helpCreateButton")
        create.setProperty("role", "primary")
        create.setAccessibleName("Create a new note")
        create.clicked.connect(self.newRequested)
        settings = QtWidgets.QPushButton("Workspace settings")
        settings.clicked.connect(self.settingsRequested)
        folder = QtWidgets.QPushButton("Open workspace folder")
        folder.clicked.connect(self.openFolderRequested)
        actions.addWidget(create)
        actions.addWidget(settings)
        actions.addWidget(folder)
        actions.addStretch()
        layout.addLayout(actions)

        layout.addWidget(self._section("1. Create, find, and write", (
            "Use New Note to choose a mode, format, category, and title. Search checks titles, "
            "paths, content, and tags. The Write tab is the full-height editor; Markdown also has a "
            "Preview tab. Changes stay in the draft until you choose Save Changes.",
        )))
        layout.addWidget(self._section("2. Modes and portable source", (
            "Notes are flexible. Tasks add priority and due date. Code adds language and source. "
            "Research adds a question and related project. Markdown and plain text remain readable "
            "without Simple Scratchpad.",
        )))
        layout.addWidget(self._section("3. Save, Trash, and recovery", (
            "Save detects outside changes before overwriting. Move to Trash is recoverable and Trash "
            "never expires automatically. Permanent emptying names the number of entries and asks "
            "again before removal.",
        )))
        layout.addWidget(self._section("4. Catalogs and GitHub", (
            "Catalog projections can build one INDEX.md, project indexes, or a small README summary. "
            "Scratchpad changes only its marker blocks. GitHub promotions prepare an exact diff first "
            "and create a draft pull request only after separate confirmation; source stays here.",
        )))
        layout.addWidget(self._section("5. Workspace roots and privacy", (
            "The selected folder is the workspace root. Files, metadata, Trash, and configuration are "
            "local. The web interface binds to this computer only. Credentials do not belong in "
            "scratchpad.toml.",
        )))

        shortcuts = QtWidgets.QGroupBox("Keyboard shortcuts")
        shortcut_layout = QtWidgets.QFormLayout(shortcuts)
        for label, value in (
            ("New note", "Ctrl/Cmd+N"),
            ("Save", "Ctrl/Cmd+S"),
            ("Find", "Ctrl/Cmd+F"),
            ("Focus Library", "Ctrl/Cmd+Shift+F"),
            ("Toggle Inspector", "Ctrl/Cmd+Alt+I"),
            ("Getting Started", "F1"),
        ):
            shortcut_layout.addRow(label, QtWidgets.QLabel(value))
        layout.addWidget(shortcuts)
        layout.addStretch()

        holder = QtWidgets.QWidget()
        holder_layout = QtWidgets.QHBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.addStretch()
        holder_layout.addWidget(content)
        holder_layout.addStretch()
        scroll.setWidget(holder)

    @staticmethod
    def _section(title: str, paragraphs: tuple[str, ...]) -> QtWidgets.QGroupBox:
        section = QtWidgets.QGroupBox(title)
        layout = QtWidgets.QVBoxLayout(section)
        for paragraph in paragraphs:
            label = QtWidgets.QLabel(paragraph)
            label.setWordWrap(True)
            label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            layout.addWidget(label)
        return section


class AboutDialog(QtWidgets.QMessageBox):
    """Bounded product/version facts without personal filesystem paths."""

    def __init__(self, qt_version: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("About Simple Scratchpad")
        self.setIcon(QtWidgets.QMessageBox.Information)
        self.setText(f"Simple Scratchpad {__version__}")
        self.setInformativeText(
            "A local-first workspace for portable notes, tasks, code, and research.\n\n"
            f"Python {platform.python_version()} • Qt {qt_version}"
        )
        self.setStandardButtons(QtWidgets.QMessageBox.Ok)
