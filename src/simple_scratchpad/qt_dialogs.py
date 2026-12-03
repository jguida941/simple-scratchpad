"""Focused Qt dialogs that adapt shared Scratchpad services."""

from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtWidgets

from .configuration import ConfigStore
from .core import validate_index_markers
from .desktop_commands import SHORTCUT_COMMANDS
from .github_api import GitHubApiClient
from .mode_catalog import available_mode_options
from .models import ArtifactDraft, ArtifactKind, GitHubDestination, Projection
from .qt_github import GitHubDestinationDialog
from .qt_widgets import WrappingLabel


class CaptureDialog(QtWidgets.QDialog):
    """Capture all portable artifact kinds without writing storage directly."""

    def __init__(self, parent=None, *, categories: tuple[str, ...] = ()) -> None:
        super().__init__(parent)
        self.setWindowTitle("New note")
        self.setObjectName("captureDialog")
        self.setAccessibleName("Create a new note")
        self.resize(980, 680)
        self.setMinimumSize(760, 600)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(16)
        heading = QtWidgets.QLabel("New note")
        heading.setProperty("role", "helpTitle")
        explanation = QtWidgets.QLabel(
            "Choose a note type, then capture its title and content. "
            "The result stays an ordinary Markdown or text file."
        )
        explanation.setWordWrap(True)
        outer.addWidget(heading)
        outer.addWidget(explanation)

        content_splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        content_splitter.setObjectName("captureSplitter")
        content_splitter.setChildrenCollapsible(False)
        left_scroll = QtWidgets.QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        left_panel = QtWidgets.QWidget()
        left_layout = QtWidgets.QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(16)
        left_scroll.setWidget(left_panel)

        details = QtWidgets.QGroupBox("Note details")
        form = QtWidgets.QFormLayout(details)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)

        self.kind = QtWidgets.QComboBox()
        self.kind.setObjectName("kindField")
        for label, value in (
            ("Note", ArtifactKind.NOTE.value),
            ("Task", ArtifactKind.TASK.value),
            ("Code snippet", ArtifactKind.SNIPPET.value),
            ("Research", ArtifactKind.RESEARCH.value),
        ):
            self.kind.addItem(label, value)
        self.kind.currentIndexChanged.connect(self._update_mode_fields)

        self.format = QtWidgets.QComboBox()
        self.format.setObjectName("formatField")
        self.format.addItem("Markdown", "markdown")
        self.format.addItem("Plain text", "text")

        self.category = QtWidgets.QComboBox()
        self.category.setEditable(True)
        self.category.addItems(list(categories) or ["ideas", "research", "architecture", "classes", "misc"])
        self.category.setObjectName("categoryField")
        self.course = QtWidgets.QLineEdit()
        self.course.setPlaceholderText("CS410 (class notes only)")
        self.course.setObjectName("courseField")
        self.title = QtWidgets.QLineEdit()
        self.title.setObjectName("titleField")
        self.tags = QtWidgets.QLineEdit()
        self.tags.setPlaceholderText("comma, separated, tags")
        self.tags.setObjectName("tagsField")
        self.status = QtWidgets.QLineEdit("inbox")
        self.status.setObjectName("statusField")
        self.destination = QtWidgets.QLineEdit()
        self.destination.setPlaceholderText("Optional future project or repository")
        self.destination.setObjectName("destinationField")

        form.addRow("Title", self.title)
        form.addRow("Mode", self.kind)
        form.addRow("Format", self.format)
        form.addRow("Category", self.category)
        form.addRow("Course", self.course)
        form.addRow("Status", self.status)
        form.addRow("Tags", self.tags)
        form.addRow("Destination hint", self.destination)
        left_layout.addWidget(details)

        self.mode_fields = QtWidgets.QStackedWidget()
        self.mode_fields.setObjectName("captureModeFields")
        self.mode_fields.setSizePolicy(
            QtWidgets.QSizePolicy.Preferred,
            QtWidgets.QSizePolicy.Maximum,
        )
        self.mode_fields.addWidget(QtWidgets.QWidget())

        task_page = QtWidgets.QWidget()
        task_form = QtWidgets.QFormLayout(task_page)
        self.priority = QtWidgets.QComboBox()
        self.priority.addItems(["low", "normal", "high", "urgent"])
        self.priority.setCurrentText("normal")
        self.due = QtWidgets.QDateEdit()
        self.due.setCalendarPopup(True)
        self.due.setSpecialValueText("No due date")
        self.due.setMinimumDate(QtCore.QDate(1900, 1, 1))
        self.due.setDate(self.due.minimumDate())
        task_form.addRow("Priority", self.priority)
        task_form.addRow("Due", self.due)
        self.mode_fields.addWidget(task_page)

        snippet_page = QtWidgets.QWidget()
        snippet_form = QtWidgets.QFormLayout(snippet_page)
        self.language = QtWidgets.QLineEdit("text")
        self.source_hint = QtWidgets.QLineEdit()
        self.related_path = QtWidgets.QLineEdit()
        snippet_form.addRow("Language", self.language)
        snippet_form.addRow("Source", self.source_hint)
        snippet_form.addRow("Related path", self.related_path)
        self.mode_fields.addWidget(snippet_page)

        research_page = QtWidgets.QWidget()
        research_form = QtWidgets.QFormLayout(research_page)
        self.question = QtWidgets.QLineEdit()
        self.source_urls = QtWidgets.QPlainTextEdit()
        self.source_urls.setPlaceholderText("One source URL or citation per line")
        self.related_project = QtWidgets.QLineEdit()
        research_form.addRow("Question", self.question)
        research_form.addRow("Sources", self.source_urls)
        research_form.addRow("Related project", self.related_project)
        self.mode_fields.addWidget(research_page)
        left_layout.addWidget(self.mode_fields)
        left_layout.addStretch()

        body_panel = QtWidgets.QWidget()
        body_layout = QtWidgets.QVBoxLayout(body_panel)
        body_layout.setContentsMargins(8, 0, 0, 0)
        body_layout.setSpacing(8)
        body_label = QtWidgets.QLabel("Content")
        body_label.setProperty("role", "eyebrow")
        self.body = QtWidgets.QPlainTextEdit()
        self.body.setPlaceholderText("Write the note here")
        self.body.setObjectName("bodyField")
        self.body.setAccessibleName("Note content")
        self.body.setMinimumHeight(220)
        body_label.setBuddy(self.body)
        body_layout.addWidget(body_label)
        body_layout.addWidget(self.body, 1)
        content_splitter.addWidget(left_scroll)
        content_splitter.addWidget(body_panel)
        content_splitter.setSizes([380, 560])
        outer.addWidget(content_splitter, 1)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        save_button = buttons.button(QtWidgets.QDialogButtonBox.Save)
        save_button.setText("Create note")
        save_button.setProperty("role", "primary")
        save_button.setDefault(True)
        save_button.setAccessibleName("Create note")
        outer.addWidget(buttons)
        self._update_mode_fields()

    def _update_mode_fields(self) -> None:
        indexes = {
            ArtifactKind.NOTE.value: 0,
            ArtifactKind.TASK.value: 1,
            ArtifactKind.SNIPPET.value: 2,
            ArtifactKind.RESEARCH.value: 3,
        }
        index = indexes[str(self.kind.currentData())]
        self.mode_fields.setCurrentIndex(index)
        self.mode_fields.setVisible(index != 0)
        self.mode_fields.setMaximumHeight({0: 0, 1: 112, 2: 152, 3: 210}[index])

    def _accept_if_valid(self) -> None:
        if not self.title.text().strip():
            QtWidgets.QMessageBox.warning(self, "Title required", "Enter a title before creating the note.")
            self.title.setFocus()
            return
        self.accept()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.title.setFocus(QtCore.Qt.ActiveWindowFocusReason)

    def request(self) -> ArtifactDraft:
        kind = ArtifactKind.parse(str(self.kind.currentData()))
        fields: dict[str, object] = {}
        if kind is ArtifactKind.TASK:
            fields = {
                "priority": self.priority.currentText(),
                "due": None if self.due.date() == self.due.minimumDate() else self.due.date().toString("yyyy-MM-dd"),
            }
        elif kind is ArtifactKind.SNIPPET:
            fields = {
                "language": self.language.text().strip() or "text",
                "source": self.source_hint.text().strip() or None,
                "related_path": self.related_path.text().strip() or None,
            }
        elif kind is ArtifactKind.RESEARCH:
            fields = {
                "question": self.question.text().strip() or None,
                "sources": [line.strip() for line in self.source_urls.toPlainText().splitlines() if line.strip()],
                "related_project": self.related_project.text().strip() or None,
            }
        return ArtifactDraft(
            category=self.category.currentText().strip(),
            title=self.title.text().strip(),
            body=self.body.toPlainText(),
            kind=kind,
            format=str(self.format.currentData()),
            course=self.course.text().strip() or None,
            destination=self.destination.text().strip() or None,
            tags=tuple(item.strip() for item in self.tags.text().split(",") if item.strip()),
            status=self.status.text().strip() or "inbox",
            fields=fields,
        )


class SettingsDialog(QtWidgets.QDialog):
    """Task-focused settings plus an explicit advanced TOML escape hatch."""

    def __init__(
        self,
        store: ConfigStore,
        parent=None,
        *,
        github_client: GitHubApiClient | None = None,
        focus_github: bool = False,
    ) -> None:
        super().__init__(parent)
        self.store = store
        self.github_client = github_client or GitHubApiClient()
        if not store.path.exists():
            preset = "personal"
            readme = store.root / "README.md"
            if readme.is_file():
                try:
                    start, end = validate_index_markers(readme.read_text(encoding="utf-8"))
                    if start is not None and end is not None:
                        preset = "legacy"
                except (OSError, UnicodeError, ValueError):
                    pass
            store.initialize(preset)
        self.config = store.load()
        self._initial_raw = store.raw()
        self._preferred_destination_name: str | None = None
        self.setWindowTitle("Workspace settings")
        self.setObjectName("settingsDialog")
        self.setAccessibleName("Workspace settings")
        self.resize(820, 680)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(16)
        heading = QtWidgets.QLabel("Workspace settings")
        heading.setProperty("role", "helpTitle")
        explanation = WrappingLabel("Changes apply to this workspace.")
        explanation.setProperty("role", "muted")
        outer.addWidget(heading)
        outer.addWidget(explanation)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setObjectName("settingsTabs")
        self.tabs.tabBar().setObjectName("settingsTabBar")
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.addTab(self._appearance_page(), "Appearance")
        self.tabs.addTab(self._workspace_page(), "Workspace")
        self.tabs.addTab(self._shortcuts_page(), "Shortcuts")
        self.github_page = self._github_page()
        self.tabs.addTab(self.github_page, "GitHub")
        self.tabs.addTab(self._catalogs_page(), "Catalogs")
        self.advanced_page = self._advanced_page()
        self.tabs.addTab(self.advanced_page, "Advanced TOML")
        outer.addWidget(self.tabs)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        save_button = buttons.button(QtWidgets.QDialogButtonBox.Save)
        save_button.setText("Save settings")
        save_button.setProperty("role", "primary")
        save_button.setDefault(True)
        outer.addWidget(buttons)
        if focus_github:
            QtCore.QTimer.singleShot(0, self.focus_github_destinations)

    @staticmethod
    def _task_page(
        title: str,
        explanation: str,
    ) -> tuple[QtWidgets.QWidget, QtWidgets.QVBoxLayout]:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)
        heading = QtWidgets.QLabel(title)
        heading.setProperty("role", "regionTitle")
        help_text = WrappingLabel(explanation)
        help_text.setProperty("role", "muted")
        layout.addWidget(heading)
        layout.addWidget(help_text)
        return page, layout

    def _appearance_page(self) -> QtWidgets.QWidget:
        page, layout = self._task_page(
            "Display",
            "Adjust reading size and interface size separately.",
        )
        form = QtWidgets.QFormLayout()
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        self.theme = QtWidgets.QComboBox()
        self.theme.addItems(["system", "light", "dark"])
        self.theme.setCurrentText(str(self.config.data["appearance"]["theme"]))
        self.interface_scale = QtWidgets.QDoubleSpinBox()
        self.interface_scale.setRange(0.75, 1.5)
        self.interface_scale.setSingleStep(0.05)
        self.interface_scale.setValue(
            float(self.config.data["appearance"].get("interface_scale", 1.0))
        )
        self.interface_scale.setToolTip(
            "Resize navigation, dialogs, toolbar labels, and controls"
        )
        self.font_scale = QtWidgets.QDoubleSpinBox()
        self.font_scale.setRange(0.75, 2.0)
        self.font_scale.setSingleStep(0.05)
        self.font_scale.setValue(float(self.config.data["appearance"]["font_scale"]))
        self.font_scale.setToolTip(
            "Resize note, code, and preview text without changing the interface"
        )
        self.theme.setToolTip("Use the system appearance or choose light or dark.")
        form.addRow("Theme", self.theme)
        form.addRow("Editor text size", self.font_scale)
        form.addRow("Interface scale", self.interface_scale)
        layout.addLayout(form)
        layout.addStretch()
        return page

    def _workspace_page(self) -> QtWidgets.QWidget:
        page, layout = self._task_page(
            "Workspace views",
            "Choose the file types available in your sidebar.",
        )
        self.mode_options = available_mode_options(self.config.enabled_modes)
        self.mode_checks: dict[str, QtWidgets.QCheckBox] = {}
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        for index, mode in enumerate(self.mode_options):
            check = QtWidgets.QCheckBox(mode.label)
            check.setChecked(mode.id in self.config.enabled_modes)
            check.setToolTip(mode.description or f"Enable {mode.label}")
            self.mode_checks[mode.id] = check
            grid.addWidget(check, index // 2, index % 2)
        layout.addLayout(grid)
        self.default_mode = QtWidgets.QComboBox()
        self.default_mode.setToolTip("The file view shown when the workspace opens.")
        self.categories = QtWidgets.QLineEdit(", ".join(self.config.categories))
        self.categories.setToolTip("Separate folder categories with commas.")
        form = QtWidgets.QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        form.addRow("Default view", self.default_mode)
        form.addRow("Categories", self.categories)
        layout.addLayout(form)
        layout.addStretch()
        self._sync_default_modes()
        self.default_mode.setCurrentIndex(self.default_mode.findData(self.config.default_mode))
        for check in self.mode_checks.values():
            check.toggled.connect(self._sync_default_modes)
        return page

    def _enabled_modes(self) -> tuple[str, ...]:
        # Preserve the owner's order and append newly enabled built-in modes.
        order = dict.fromkeys((*self.config.enabled_modes, *self.mode_checks))
        return tuple(
            identity for identity in order
            if identity in self.mode_checks and self.mode_checks[identity].isChecked()
        )

    def _sync_default_modes(self, *_args) -> None:
        selected = self.default_mode.currentData()
        labels = {mode.id: mode.label for mode in self.mode_options}
        self.default_mode.clear()
        for identity in self._enabled_modes():
            self.default_mode.addItem(labels[identity], identity)
        index = self.default_mode.findData(selected)
        self.default_mode.setCurrentIndex(index if index >= 0 else 0)

    def _shortcuts_page(self) -> QtWidgets.QWidget:
        page, layout = self._task_page(
            "Keyboard shortcuts",
            "Leave an override blank to use the default shortcut.",
        )
        self.shortcuts = QtWidgets.QTableWidget(0, 3)
        self.shortcuts.setObjectName("shortcutTable")
        self._configure_table(self.shortcuts)
        self.shortcuts.setHorizontalHeaderLabels(["Command", "Override", "Default"])
        self.shortcuts.horizontalHeader().setSectionResizeMode(
            0, QtWidgets.QHeaderView.Stretch
        )
        self.shortcuts.horizontalHeader().setSectionResizeMode(
            1, QtWidgets.QHeaderView.Stretch
        )
        self.shortcuts.horizontalHeader().setSectionResizeMode(
            2, QtWidgets.QHeaderView.ResizeToContents
        )
        for command in SHORTCUT_COMMANDS:
            row = self.shortcuts.rowCount()
            self.shortcuts.insertRow(row)
            label = QtWidgets.QTableWidgetItem(command.label)
            label.setData(QtCore.Qt.UserRole, command.id)
            label.setFlags(label.flags() & ~QtCore.Qt.ItemIsEditable)
            override = QtWidgets.QTableWidgetItem(
                self.config.shortcuts.get(command.id, "")
            )
            default = QtWidgets.QTableWidgetItem(command.default_display)
            default.setFlags(default.flags() & ~QtCore.Qt.ItemIsEditable)
            self.shortcuts.setItem(row, 0, label)
            self.shortcuts.setItem(row, 1, override)
            self.shortcuts.setItem(row, 2, default)
        self._clear_table_selection(self.shortcuts)
        layout.addWidget(self.shortcuts, 1)
        return page

    def _github_page(self) -> QtWidgets.QWidget:
        page, layout = self._task_page(
            "GitHub destinations",
            "Save a repository and folder for future publication.",
        )
        self.destinations = QtWidgets.QTableWidget(0, 5)
        self.destinations.setObjectName("githubDestinationsTable")
        self._configure_table(self.destinations)
        self.destinations.setHorizontalHeaderLabels(
            ["Name", "Repository", "Folder", "Branch", "Catalog"]
        )
        header = self.destinations.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Interactive)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        header.setSectionResizeMode(2, QtWidgets.QHeaderView.Interactive)
        header.setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeToContents)
        self.destinations.setColumnWidth(0, 132)
        self.destinations.setColumnWidth(2, 120)
        header.setSectionResizeMode(4, QtWidgets.QHeaderView.Interactive)
        self.destinations.setColumnWidth(4, 108)
        self.destinations.setTextElideMode(QtCore.Qt.ElideRight)
        self.destinations.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.destinations.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        for destination in self.config.destinations:
            self._append_row(
                self.destinations,
                [
                    destination.name,
                    destination.repository,
                    destination.directory,
                    destination.base_branch or "",
                    destination.catalog_path or "Off",
                ],
            )
            self.destinations.item(self.destinations.rowCount() - 1, 0).setData(
                QtCore.Qt.UserRole, destination.catalog_fields()
            )
        self._clear_table_selection(self.destinations)
        layout.addWidget(self.destinations, 1)
        destination_buttons = QtWidgets.QHBoxLayout()
        destination_buttons.addStretch()
        self.add_destination_button = QtWidgets.QPushButton("Add from GitHub…")
        self.add_destination_button.setObjectName("addGithubDestinationButton")
        self.add_destination_button.clicked.connect(self._add_github_destination)
        self.edit_destination_button = QtWidgets.QPushButton("Edit selected…")
        self.edit_destination_button.setObjectName("editGithubDestinationButton")
        self.edit_destination_button.clicked.connect(self._edit_github_destination)
        remove_destination = QtWidgets.QPushButton("Remove selected")
        remove_destination.clicked.connect(
            lambda: self.destinations.removeRow(self.destinations.currentRow())
            if self.destinations.currentRow() >= 0
            else None
        )
        destination_buttons.addWidget(self.add_destination_button)
        destination_buttons.addWidget(self.edit_destination_button)
        destination_buttons.addWidget(remove_destination)
        layout.addLayout(destination_buttons)
        return page

    def _catalogs_page(self) -> QtWidgets.QWidget:
        page, layout = self._task_page(
            "Catalog projections",
            "Choose the Markdown indexes generated from your local workspace.",
        )
        self.projections = QtWidgets.QTableWidget(0, 6)
        self.projections.setObjectName("catalogProjectionsTable")
        self._configure_table(self.projections)
        self.projections.setHorizontalHeaderLabels(["ID", "Target", "Style", "Title", "Kinds", "Tags"])
        self.projections.horizontalHeader().setStretchLastSection(True)
        for projection in self.config.projections:
            self._append_row(
                self.projections,
                [
                    projection.id,
                    projection.target.as_posix(),
                    projection.style,
                    projection.title,
                    ",".join(kind.value for kind in projection.kinds),
                    ",".join(projection.tags),
                ],
            )
        self._clear_table_selection(self.projections)
        layout.addWidget(self.projections, 1)
        layout.addLayout(self._row_buttons(self.projections))
        return page

    def focus_github_destinations(self) -> None:
        self.tabs.setCurrentWidget(self.github_page)
        self.add_destination_button.setFocus(QtCore.Qt.OtherFocusReason)

    def _add_github_destination(self) -> None:
        dialog = GitHubDestinationDialog(self.github_client, self)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        destination = dialog.destination()
        existing = {
            self._cell(self.destinations, row, 0).casefold()
            for row in range(self.destinations.rowCount())
        }
        if destination.name.casefold() in existing:
            QtWidgets.QMessageBox.warning(
                self,
                "Destination name already exists",
                f"Choose another name for {destination.name}.",
            )
            return
        self._append_row(
            self.destinations,
            [
                destination.name,
                destination.repository,
                destination.directory,
                destination.base_branch or "",
                destination.catalog_path or "Off",
            ],
        )
        row = self.destinations.rowCount() - 1
        self.destinations.item(row, 0).setData(QtCore.Qt.UserRole, destination.catalog_fields())
        self.destinations.setCurrentCell(row, 0)
        self._preferred_destination_name = destination.name

    def _edit_github_destination(self) -> None:
        row = self.destinations.currentRow()
        if row < 0:
            return
        initial = self._destination_from_row(row)
        dialog = GitHubDestinationDialog(
            self.github_client,
            self,
            initial=initial,
        )
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        destination = dialog.destination()
        existing = {
            self._cell(self.destinations, other, 0).casefold()
            for other in range(self.destinations.rowCount())
            if other != row
        }
        if destination.name.casefold() in existing:
            QtWidgets.QMessageBox.warning(
                self,
                "Destination name already exists",
                f"Choose another saved name for {destination.name}.",
            )
            return
        self._replace_row(
            self.destinations,
            row,
            [
                destination.name,
                destination.repository,
                destination.directory,
                destination.base_branch or "",
                destination.catalog_path or "Off",
            ],
        )
        self.destinations.item(row, 0).setData(QtCore.Qt.UserRole, destination.catalog_fields())
        self.destinations.setCurrentCell(row, 0)
        self._preferred_destination_name = destination.name

    def _destination_from_row(self, row: int) -> GitHubDestination:
        item = self.destinations.item(row, 0)
        fields = item.data(QtCore.Qt.UserRole) if item else None
        return GitHubDestination(
            self._cell(self.destinations, row, 0),
            self._cell(self.destinations, row, 1),
            self._cell(self.destinations, row, 2),
            self._cell(self.destinations, row, 3) or None,
            **(fields or {}),
        )

    def preferred_destination_name(self) -> str | None:
        """Return the destination most recently added or edited in this dialog."""

        return self._preferred_destination_name

    def _advanced_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        explanation = QtWidgets.QLabel(
            "Advanced mode replaces the complete validated file. A recoverable backup is written first."
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        self.raw_editor = QtWidgets.QPlainTextEdit(self._initial_raw)
        self.raw_editor.setObjectName("configEditor")
        font = self.raw_editor.font()
        font.setFamily("monospace")
        self.raw_editor.setFont(font)
        layout.addWidget(self.raw_editor)
        return page

    @staticmethod
    def _configure_table(table: QtWidgets.QTableWidget) -> None:
        """Use one quiet, theme-owned table presentation in bounded dialogs."""

        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(34)
        table.setCornerButtonEnabled(False)
        table.setShowGrid(False)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)

    @staticmethod
    def _clear_table_selection(table: QtWidgets.QTableWidget) -> None:
        table.clearSelection()
        table.setCurrentItem(None)

    @staticmethod
    def _append_row(table: QtWidgets.QTableWidget, values: list[str]) -> None:
        row = table.rowCount()
        table.insertRow(row)
        for column, value in enumerate(values):
            item = QtWidgets.QTableWidgetItem(value)
            item.setToolTip(value or "Repository root")
            table.setItem(row, column, item)

    @staticmethod
    def _replace_row(
        table: QtWidgets.QTableWidget,
        row: int,
        values: list[str],
    ) -> None:
        for column, value in enumerate(values):
            item = QtWidgets.QTableWidgetItem(value)
            item.setToolTip(value or "Repository root")
            table.setItem(row, column, item)

    def _row_buttons(self, table: QtWidgets.QTableWidget) -> QtWidgets.QHBoxLayout:
        layout = QtWidgets.QHBoxLayout()
        layout.addStretch()
        add = QtWidgets.QPushButton("Add row")
        remove = QtWidgets.QPushButton("Remove selected")
        add.clicked.connect(lambda: self._append_row(table, [""] * table.columnCount()))
        remove.clicked.connect(lambda: table.removeRow(table.currentRow()) if table.currentRow() >= 0 else None)
        layout.addWidget(add)
        layout.addWidget(remove)
        return layout

    @staticmethod
    def _cell(table: QtWidgets.QTableWidget, row: int, column: int) -> str:
        item = table.item(row, column)
        return item.text().strip() if item else ""

    @staticmethod
    def _csv(value: str) -> tuple[str, ...]:
        return tuple(item.strip() for item in value.split(",") if item.strip())

    def save(self) -> None:
        if self.tabs.currentWidget() is self.advanced_page and self.raw_editor.toPlainText() != self._initial_raw:
            self.store.save_raw(self.raw_editor.toPlainText())
            return
        destinations = [
            self._destination_from_row(row)
            for row in range(self.destinations.rowCount())
        ]
        projections = [
            Projection(
                self._cell(self.projections, row, 0),
                Path(self._cell(self.projections, row, 1)),
                self._cell(self.projections, row, 2) or "full",
                self._cell(self.projections, row, 3) or "Scratchpad Index",
                tuple(ArtifactKind.parse(value) for value in self._csv(self._cell(self.projections, row, 4))),
                self._csv(self._cell(self.projections, row, 5)),
            )
            for row in range(self.projections.rowCount())
        ]
        shortcuts = {}
        for row in range(self.shortcuts.rowCount()):
            label = self.shortcuts.item(row, 0)
            command_id = str(label.data(QtCore.Qt.UserRole))
            value = self._cell(self.shortcuts, row, 1)
            if value:
                shortcuts[command_id] = value
        self.store.update_user_settings(
            default_mode=str(self.default_mode.currentData() or ""),
            enabled_modes=self._enabled_modes(),
            categories=self._csv(self.categories.text()),
            theme=self.theme.currentText(),
            interface_scale=self.interface_scale.value(),
            font_scale=self.font_scale.value(),
            destinations=destinations,
            projections=projections,
            shortcuts=shortcuts,
        )
