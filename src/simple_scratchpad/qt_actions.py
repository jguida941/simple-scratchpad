"""Reusable QAction, menu, toolbar, and shortcut ownership for the desktop app."""

from __future__ import annotations

from collections.abc import Mapping

from PySide6 import QtCore, QtGui, QtWidgets

from .desktop_design import TOOLBAR_CONTROL_HEIGHT, TOOLBAR_HEIGHT


class _CompactToolbarButton(QtWidgets.QToolButton):
    """Size a text-only toolbar button from its actual label metrics."""

    _HORIZONTAL_CHROME = 8
    _MINIMUM_WIDTH = 36

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802 - Qt virtual name
        native = super().sizeHint()
        label_width = self.fontMetrics().horizontalAdvance(self.text())
        return QtCore.QSize(
            max(self._MINIMUM_WIDTH, label_width + self._HORIZONTAL_CHROME),
            native.height(),
        )

    def minimumSizeHint(self) -> QtCore.QSize:  # noqa: N802 - Qt virtual name
        return self.sizeHint()


class DesktopCommands:
    """Build each command once, then project it into native Qt chrome."""

    _ALIASES = {
        "new": "new_action",
        "save": "save_action",
        "revert": "revert_action",
        "attach": "attach_action",
        "openFile": "open_file_action",
        "openFolder": "open_folder_action",
        "close": "close_action",
        "find": "find_action",
        "focusList": "focus_list_action",
        "focusEditor": "focus_editor_action",
        "focusInspector": "focus_inspector_action",
        "move": "move_action",
        "trash": "trash_action",
        "writeView": "write_action",
        "previewView": "preview_action",
        "toggleLibrary": "toggle_library_action",
        "toggleInspector": "toggle_inspector_action",
        "trashView": "trash_view_action",
        "githubView": "github_view_action",
        "refresh": "refresh_action",
        "reindex": "reindex_action",
        "doctor": "doctor_action",
        "settings": "settings_action",
        "help": "help_action",
        "shortcuts": "shortcuts_action",
        "about": "about_action",
    }

    def __init__(
        self,
        window: QtWidgets.QMainWindow,
        shortcut_overrides: Mapping[str, str],
        interface_scale: float = 1.0,
    ) -> None:
        self.window = window
        self.shortcut_overrides = dict(shortcut_overrides)
        self.interface_scale = interface_scale
        self.actions: dict[str, QtGui.QAction] = {}
        self.defaults: dict[str, QtGui.QKeySequence.StandardKey | str | None] = {}
        self._build_actions()
        for identity, attribute in self._ALIASES.items():
            setattr(window, attribute, self.actions[identity])
        window.actions = self.actions

    def _make(
        self,
        identity: str,
        text: str,
        slot,
        *,
        tip: str,
        shortcut: QtGui.QKeySequence.StandardKey | str | None = None,
        checkable: bool = False,
    ) -> QtGui.QAction:
        action = QtGui.QAction(text, self.window)
        action.setObjectName(f"{identity}Action")
        action.setToolTip(tip)
        action.setStatusTip(tip)
        action.setCheckable(checkable)
        action.triggered.connect(slot)
        self.actions[identity] = action
        self.defaults[identity] = shortcut
        self._apply_shortcut(action, identity)
        return action

    def _build_actions(self) -> None:
        window = self.window
        standard = QtGui.QKeySequence.StandardKey
        self._make(
            "new",
            "New Note",
            window.capture_note,
            tip="Create a note, task, code snippet, or research entry",
            shortcut=standard.New,
        )
        self._make(
            "save",
            "Save",
            window.save_current,
            tip="Save the selected note",
            shortcut=standard.Save,
        )
        self._make(
            "revert",
            "Revert",
            window.revert_current,
            tip="Reload the selected note and discard its draft",
        )
        self._make(
            "attach",
            "Attach File…",
            window.attach_selected,
            tip="Copy a file into the selected note's attachment folder",
        )
        self._make(
            "openFile",
            "Open File",
            window.open_file,
            tip="Open the selected note in its default external application",
        )
        self._make(
            "openFolder",
            "Open Containing Folder",
            window.open_folder,
            tip="Open the selected note's folder, or the workspace folder",
        )
        self._make(
            "close",
            "Close Window",
            window.close,
            tip="Close Simple Scratchpad",
            shortcut=standard.Close,
        )
        self._make(
            "find",
            "Find",
            window.focus_search,
            tip="Focus note search",
            shortcut=standard.Find,
        )
        self._make(
            "focusList",
            "Focus Note List",
            window.focus_artifact_list,
            tip="Move keyboard focus to the note list",
            shortcut="Ctrl+Shift+L",
        )
        self._make(
            "focusEditor",
            "Focus Editor",
            window.focus_editor,
            tip="Move keyboard focus to the document editor",
            shortcut="Ctrl+Alt+E",
        )
        self._make(
            "focusInspector",
            "Focus Inspector",
            window.focus_inspector,
            tip="Show the Inspector and focus its first editable field",
            shortcut="Ctrl+Alt+I",
        )
        self._make(
            "move",
            "Move Note…",
            window.move_selected,
            tip="Move the selected note to another safe workspace path",
        )
        self._make(
            "trash",
            "Move to Trash…",
            window.trash_selected,
            tip="Move the selected note to recoverable Trash",
        )
        write = self._make(
            "writeView",
            "Write",
            lambda: window.note_tabs.setCurrentIndex(0),
            tip="Show the full document editor",
            shortcut="Ctrl+1",
            checkable=True,
        )
        preview = self._make(
            "previewView",
            "Preview",
            lambda: window.note_tabs.setCurrentIndex(1),
            tip="Show rendered Markdown preview",
            shortcut="Ctrl+2",
            checkable=True,
        )
        self.document_view_group = QtGui.QActionGroup(window)
        self.document_view_group.setExclusive(True)
        self.document_view_group.addAction(write)
        self.document_view_group.addAction(preview)
        write.setChecked(True)
        window.document_view_actions = self.document_view_group
        library = self._make(
            "toggleLibrary",
            "Library",
            lambda: window.toggle_supporting_panel("library"),
            tip="Show or hide workspace navigation",
            checkable=True,
        )
        inspector = self._make(
            "toggleInspector",
            "Inspector",
            lambda: window.toggle_supporting_panel("inspector"),
            tip="Show or hide note details",
            checkable=True,
        )
        library.setChecked(not window.library_panel.isHidden())
        inspector.setChecked(not window.inspector_panel.isHidden())
        self._make(
            "trashView",
            "Trash",
            lambda: window.activate_view("trash"),
            tip="Open recoverable Trash",
        )
        self._make(
            "githubView",
            "Send to GitHub",
            lambda: window.activate_view("promotions"),
            tip="Choose notes and prepare an exact GitHub destination preview",
        )
        self._make(
            "refresh",
            "Refresh",
            window.refresh,
            tip="Refresh notes changed outside the app",
            shortcut=standard.Refresh,
        )
        self._make(
            "reindex",
            "Reindex Catalogs",
            window.reindex,
            tip="Refresh every configured Markdown catalog",
            shortcut="Ctrl+Shift+R",
        )
        self._make(
            "doctor",
            "Doctor",
            window.doctor,
            tip="Check paths, catalogs, metadata, and Trash",
        )
        self._make(
            "settings",
            "Settings…",
            window.settings,
            tip="Customize this workspace",
            shortcut="Ctrl+,",
        )
        self._make(
            "help",
            "Getting Started",
            window.show_help,
            tip="Open in-app help and keyboard shortcuts",
            shortcut="F1",
        )
        self._make(
            "shortcuts",
            "Keyboard Shortcuts",
            window.show_help,
            tip="Open the keyboard shortcuts section in Getting Started",
        )
        self._make(
            "about",
            "About Simple Scratchpad",
            window.show_about,
            tip="Show application, Python, and Qt versions",
        )

    def _apply_shortcut(self, action: QtGui.QAction, identity: str) -> None:
        override = self.shortcut_overrides.get(identity)
        fallback = self.defaults.get(identity)
        if override:
            sequence = QtGui.QKeySequence(override)
            if sequence.isEmpty():
                raise ValueError(
                    f"invalid shortcut override for {identity}: {override!r}"
                )
            action.setShortcut(sequence)
        elif fallback is not None:
            action.setShortcut(QtGui.QKeySequence(fallback))
        else:
            action.setShortcut(QtGui.QKeySequence())

    def apply_shortcut_overrides(self, overrides: Mapping[str, str]) -> None:
        self.shortcut_overrides = dict(overrides)
        for identity, action in self.actions.items():
            self._apply_shortcut(action, identity)

    def build_menus(self) -> None:
        window = self.window
        action = self.actions.__getitem__
        file_menu = window.menuBar().addMenu("&File")
        file_menu.setObjectName("fileMenu")
        file_menu.addActions([action("new"), action("save"), action("revert")])
        file_menu.addSeparator()
        file_menu.addAction(action("attach"))
        file_menu.addSeparator()
        file_menu.addActions([action("openFile"), action("openFolder")])
        file_menu.addSeparator()
        file_menu.addAction(action("close"))

        edit_menu = window.menuBar().addMenu("&Edit")
        edit_menu.setObjectName("editMenu")
        edit_menu.addActions(
            [
                action("find"),
                action("focusList"),
                action("focusEditor"),
                action("focusInspector"),
            ]
        )
        edit_menu.addSeparator()
        edit_menu.addActions([action("move"), action("trash")])

        view_menu = window.menuBar().addMenu("&View")
        view_menu.setObjectName("viewMenu")
        view_menu.addActions([action("writeView"), action("previewView")])
        view_menu.addSeparator()
        view_menu.addActions(
            [action("toggleLibrary"), action("toggleInspector")]
        )
        view_menu.addSeparator()
        view_menu.addActions(
            [action("trashView"), action("githubView"), action("refresh")]
        )

        tools_menu = window.menuBar().addMenu("&Tools")
        tools_menu.setObjectName("toolsMenu")
        tools_menu.addActions([action("reindex"), action("doctor")])
        tools_menu.addSeparator()
        tools_menu.addAction(action("settings"))

        help_menu = window.menuBar().addMenu("&Help")
        help_menu.setObjectName("helpMenu")
        help_menu.addActions([action("help"), action("shortcuts")])
        help_menu.addSeparator()
        help_menu.addAction(action("about"))

    def build_toolbar(self) -> QtWidgets.QToolBar:
        toolbar = self.window.addToolBar("Quick actions")
        self.toolbar = toolbar
        toolbar.setObjectName("primaryToolbar")
        toolbar.setAccessibleName("Quick actions")
        toolbar.setMovable(False)
        toolbar.setFloatable(False)
        toolbar.setFixedHeight(
            max(
                TOOLBAR_HEIGHT,
                round(TOOLBAR_CONTROL_HEIGHT * self.interface_scale) + 12,
            )
        )
        toolbar.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)

        def add_compact_action(identity: str, label: str) -> QtWidgets.QToolButton:
            """Project one shared QAction with a toolbar-sized label."""

            action = self.actions[identity]
            button = _CompactToolbarButton(toolbar)
            button.setObjectName(f"toolbar{identity[0].upper()}{identity[1:]}Button")
            button.setDefaultAction(action)
            button.setText(label)
            button.setAccessibleName(action.text().replace("&", ""))
            button.setAccessibleDescription(action.toolTip())
            button.setToolTip(action.toolTip())
            button.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
            button.setAutoRaise(True)
            action.changed.connect(lambda label=label, button=button: button.setText(label))
            toolbar.addWidget(button)
            return button

        add_compact_action("toggleLibrary", "Library")
        add_compact_action("new", "New")

        search = QtWidgets.QLineEdit(toolbar)
        search.setObjectName("toolbarSearchField")
        search.setAccessibleName("Search notes")
        search.setAccessibleDescription("Search note titles, paths, content, and tags")
        search.setPlaceholderText("Search notes")
        search.setClearButtonEnabled(True)
        search.setMinimumWidth(80)
        search.setMaximumWidth(300)
        search.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        toolbar.addWidget(search)
        self.window.search = search

        for identity, label in (
            ("save", "Save"),
            ("revert", "Revert"),
            ("move", "Move"),
            ("attach", "Attach"),
            ("trash", "Trash"),
            ("githubView", "GitHub"),
            ("refresh", "Refresh"),
            ("openFile", "Open"),
            ("openFolder", "Folder"),
            ("settings", "Settings"),
            ("reindex", "Reindex"),
            ("doctor", "Doctor"),
            ("help", "Help"),
        ):
            add_compact_action(identity, label)
        return toolbar

    def apply_interface_scale(self, interface_scale: float) -> None:
        """Keep fixed toolbar geometry aligned with the current chrome scale."""

        self.interface_scale = interface_scale
        if hasattr(self, "toolbar"):
            self.toolbar.setFixedHeight(
                max(
                    TOOLBAR_HEIGHT,
                    round(TOOLBAR_CONTROL_HEIGHT * interface_scale) + 12,
                )
            )
