"""Focused native panels for the Simple Scratchpad desktop window.

These widgets own presentation structure only.  They emit user intent and
expose fields; :mod:`qt_workbench` remains the adapter that calls the shared
application service.
"""

from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from .desktop_design import (
    EDITOR_MIN_HEIGHT,
    EDITOR_MIN_WIDTH,
    INSPECTOR_WIDTH,
    LIBRARY_WIDTH,
    NAVIGATION_ROW_HEIGHT,
)
from .mode_catalog import ModeDefinition, navigation_definitions
from .qt_widgets import ElidedLabel, WrappingLabel
from .models import (
    ArtifactKind,
    ArtifactRecord,
    GitHubDestination,
    PromotionPlan,
)


def _accessible(widget: QtWidgets.QWidget, name: str, help_text: str = "") -> None:
    widget.setAccessibleName(name)
    if help_text:
        widget.setAccessibleDescription(help_text)
        widget.setToolTip(help_text)


class ModeNavigation(QtWidgets.QListWidget):
    """Whole-row navigation with a small compatibility surface for older tests."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("modeNavigation")
        self.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setSpacing(0)
        _accessible(self, "Workspace sections", "Switch between note modes, Trash, GitHub, and Help")

    def add_definition(self, definition: ModeDefinition) -> None:
        item = QtWidgets.QListWidgetItem(definition.label)
        item.setData(QtCore.Qt.UserRole, definition)
        item.setSizeHint(QtCore.QSize(0, NAVIGATION_ROW_HEIGHT))
        item.setToolTip(definition.description or f"Open {definition.label}")
        self.addItem(item)

    def currentData(self) -> str | None:  # noqa: N802 - QComboBox compatibility
        item = self.currentItem()
        definition = item.data(QtCore.Qt.UserRole) if item else None
        if isinstance(definition, ModeDefinition) and definition.artifact_kind:
            return definition.artifact_kind.value
        return None

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 - compatibility
        self.setCurrentRow(index)


class LibraryPanel(QtWidgets.QWidget):
    """One coherent sidebar for workspace, views, and the note collection."""

    def __init__(
        self,
        root_name: str,
        root_path: str,
        enabled_modes: tuple[str, ...],
        default_mode: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("libraryPanel")
        self.setMinimumWidth(288)
        self.setMaximumWidth(360)
        self.resize(LIBRARY_WIDTH, 720)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        orientation = QtWidgets.QVBoxLayout()
        orientation.setSpacing(4)
        eyebrow = QtWidgets.QLabel("WORKSPACE")
        eyebrow.setProperty("role", "eyebrow")
        self.workspace_name = ElidedLabel(root_name)
        self.workspace_name.setObjectName("workspaceName")
        self.workspace_name.setProperty("role", "regionTitle")
        self.workspace_name.setToolTip(root_path)
        self.local_badge = QtWidgets.QLabel("Local files")
        self.local_badge.setObjectName("localBadge")
        self.local_badge.setToolTip("Notes are stored in this workspace on your computer")
        orientation.addWidget(eyebrow)
        orientation.addWidget(self.workspace_name)
        orientation.addWidget(self.local_badge, alignment=QtCore.Qt.AlignLeft)
        layout.addLayout(orientation)

        self.library_views = QtWidgets.QWidget()
        self.library_views.setObjectName("libraryViews")
        views_layout = QtWidgets.QVBoxLayout(self.library_views)
        views_layout.setContentsMargins(0, 0, 0, 0)
        views_layout.setSpacing(8)
        library_label = QtWidgets.QLabel("VIEWS")
        library_label.setProperty("role", "eyebrow")
        views_layout.addWidget(library_label)
        self.mode_navigation = ModeNavigation()
        for definition in navigation_definitions(enabled_modes, include_help=True):
            self.mode_navigation.add_definition(definition)
        navigation_height = min(
            self.mode_navigation.count() * NAVIGATION_ROW_HEIGHT + 2,
            NAVIGATION_ROW_HEIGHT * 8 + 2,
        )
        self.mode_navigation.setMinimumHeight(NAVIGATION_ROW_HEIGHT * 2 + 2)
        views_layout.addWidget(self.mode_navigation, 1)

        self.collection_panel = CollectionPanel()
        self.collection_panel.setMinimumHeight(160)
        self.library_splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.library_splitter.setObjectName("librarySplitter")
        self.library_splitter.setAccessibleName("Library views and files divider")
        self.library_splitter.setChildrenCollapsible(False)
        self.library_splitter.setHandleWidth(6)
        self.library_splitter.addWidget(self.library_views)
        self.library_splitter.addWidget(self.collection_panel)
        self.library_splitter.setStretchFactor(0, 0)
        self.library_splitter.setStretchFactor(1, 1)
        self.library_splitter.setSizes([navigation_height + 28, 360])
        layout.addWidget(self.library_splitter, 1)

        selected_row = 0
        for row in range(self.mode_navigation.count()):
            definition = self.mode_navigation.item(row).data(QtCore.Qt.UserRole)
            if isinstance(definition, ModeDefinition) and definition.id == default_mode:
                selected_row = row
                break
        self.mode_navigation.setCurrentRow(selected_row)

    def current_definition(self) -> ModeDefinition | None:
        item = self.mode_navigation.currentItem()
        definition = item.data(QtCore.Qt.UserRole) if item else None
        return definition if isinstance(definition, ModeDefinition) else None



class CollectionPanel(QtWidgets.QWidget):
    """Result count and sole note tree embedded in the Library sidebar."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("noteCollection")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        heading = QtWidgets.QLabel("FILES")
        heading.setProperty("role", "eyebrow")
        self.result_count = QtWidgets.QLabel("0 notes")
        self.result_count.setObjectName("resultCount")
        self.result_count.setAccessibleName("Note result count")
        heading_row = QtWidgets.QHBoxLayout()
        heading_row.addWidget(heading)
        heading_row.addStretch()
        heading_row.addWidget(self.result_count)
        layout.addLayout(heading_row)

        self.notes_tree = QtWidgets.QTreeWidget()
        self.notes_tree.setObjectName("notesTree")
        self.notes_tree.setHeaderLabels(["Note"])
        self.notes_tree.setRootIsDecorated(True)
        self.notes_tree.setUniformRowHeights(True)
        self.notes_tree.setAlternatingRowColors(False)
        self.notes_tree.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.notes_tree.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.notes_tree.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        _accessible(self.notes_tree, "Notes", "Choose a note to write or preview")
        header = self.notes_tree.header()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        layout.addWidget(self.notes_tree, 1)

    def set_result_count(self, count: int, *, query: bool = False, all_files: bool = False) -> None:
        singular = "file" if all_files else "note"
        noun = singular if count == 1 else f"{singular}s"
        suffix = " found" if query else ""
        self.result_count.setText(f"{count} {noun}{suffix}")


class EditorPanel(QtWidgets.QWidget):
    """Dominant writing and Markdown-reading surface."""

    newRequested = QtCore.Signal()
    helpRequested = QtCore.Signal()
    saveRequested = QtCore.Signal()
    revertRequested = QtCore.Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("documentPage")
        self.setMinimumWidth(EDITOR_MIN_WIDTH)
        self.setMinimumHeight(EDITOR_MIN_HEIGHT)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 16)
        outer.setSpacing(16)

        self.surface = QtWidgets.QStackedWidget()
        self.surface.setObjectName("documentSurface")
        self.surface.addWidget(self._welcome_page())
        self.surface.addWidget(self._document_page())
        outer.addWidget(self.surface, 1)

    def _welcome_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        page.setObjectName("welcomeState")
        page_layout = QtWidgets.QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QtWidgets.QScrollArea()
        scroll.setObjectName("welcomeScroll")
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        body = QtWidgets.QWidget()
        body.setObjectName("welcomeState")
        layout = QtWidgets.QVBoxLayout(body)
        layout.setContentsMargins(24, 32, 24, 32)
        layout.addStretch(1)
        centered = QtWidgets.QHBoxLayout()
        centered.setContentsMargins(0, 0, 0, 0)
        centered.addStretch(1)
        content = QtWidgets.QWidget()
        content.setMaximumWidth(680)
        content.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Minimum)
        content_layout = QtWidgets.QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(16)
        eyebrow = QtWidgets.QLabel("LOCAL-FIRST NOTES")
        eyebrow.setProperty("role", "eyebrow")
        self.empty_title = WrappingLabel("Your writing space is ready")
        self.empty_title.setObjectName("emptyStateTitle")
        self.empty_title.setProperty("role", "helpTitle")
        self.empty_message = WrappingLabel(
            "Create a note, task, code snippet, or research entry. Your source remains an "
            "ordinary Markdown or text file in this workspace."
        )
        self.empty_message.setObjectName("emptyStateMessage")
        actions = QtWidgets.QHBoxLayout()
        create = QtWidgets.QPushButton("Create a note")
        create.setProperty("role", "primary")
        create.clicked.connect(self.newRequested)
        help_button = QtWidgets.QPushButton("Open Getting Started")
        help_button.clicked.connect(self.helpRequested)
        actions.addWidget(create)
        actions.addWidget(help_button)
        actions.addStretch()
        content_layout.addWidget(eyebrow)
        content_layout.addWidget(self.empty_title)
        content_layout.addWidget(self.empty_message)
        content_layout.addLayout(actions)
        centered.addWidget(content, 8)
        centered.addStretch(1)
        layout.addLayout(centered)
        layout.addStretch(1)
        scroll.setWidget(body)
        page_layout.addWidget(scroll)
        return page

    def _document_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        page.setObjectName("activeDocument")
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        context = QtWidgets.QHBoxLayout()
        self.path_label = QtWidgets.QLabel("No note selected")
        self.path_label.setObjectName("pathLabel")
        self.path_label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.kind_badge = QtWidgets.QLabel("No mode")
        self.kind_badge.setObjectName("kindBadge")
        context.addWidget(self.path_label, 1)
        context.addWidget(self.kind_badge)
        layout.addLayout(context)

        self.title_field = QtWidgets.QLineEdit()
        self.title_field.setObjectName("artifactTitleField")
        self.title_field.setProperty("surfaceBoundary", "persistent")
        self.title_field.setPlaceholderText("Note title")
        _accessible(self.title_field, "Note title", "Edit the selected note title")
        layout.addWidget(self.title_field)

        self.note_tabs = QtWidgets.QTabWidget()
        self.note_tabs.setObjectName("noteTabs")
        self.note_tabs.setProperty("surfaceBoundary", "persistent")
        self.note_tabs.setDocumentMode(True)
        self.note_tabs.tabBar().setObjectName("documentTabBar")
        self.note_tabs.tabBar().setDrawBase(False)

        self.editor = QtWidgets.QPlainTextEdit()
        self.editor.setObjectName("markdownEditor")
        self.editor.setPlaceholderText("Write here…")
        self.editor.setMinimumSize(EDITOR_MIN_WIDTH, EDITOR_MIN_HEIGHT)
        self.editor.setLineWrapMode(QtWidgets.QPlainTextEdit.WidgetWidth)
        _accessible(self.editor, "Note editor", "Write the selected note; save explicitly")
        self.note_tabs.addTab(self.editor, "Write")

        self.preview = QtWidgets.QTextBrowser()
        self.preview.setOpenExternalLinks(True)
        self.preview.setObjectName("markdownPreview")
        self.preview.setMinimumSize(EDITOR_MIN_WIDTH, EDITOR_MIN_HEIGHT)
        self.preview.document().setDocumentMargin(32)
        _accessible(self.preview, "Note preview", "Rendered Markdown preview of the selected note")
        self.note_tabs.addTab(self.preview, "Preview")
        layout.addWidget(self.note_tabs, 1)

        footer = QtWidgets.QHBoxLayout()
        self.editor_state = QtWidgets.QLabel("No note selected")
        self.editor_state.setObjectName("editorState")
        self.editor_state.setAccessibleName("Editor save state")
        self.word_count = QtWidgets.QLabel("0 words • 0 characters")
        self.word_count.setObjectName("wordCount")
        self.word_count.setAccessibleName("Document length")
        footer.addWidget(self.editor_state)
        footer.addWidget(self.word_count)
        footer.addStretch()
        self.revert_button = QtWidgets.QPushButton("Revert")
        self.revert_button.setObjectName("revertEditButton")
        self.revert_button.clicked.connect(self.revertRequested)
        self.save_button = QtWidgets.QPushButton("Save changes")
        self.save_button.setObjectName("saveEditButton")
        self.save_button.setProperty("role", "primary")
        self.save_button.clicked.connect(self.saveRequested)
        footer.addWidget(self.revert_button)
        footer.addWidget(self.save_button)
        layout.addLayout(footer)
        return page

    def show_welcome(self, *, no_results: bool = False) -> None:
        if no_results:
            self.empty_title.setText("No matching notes")
            self.empty_message.setText(
                "Try a different search or clear the filter. Your files have not been changed."
            )
        else:
            self.empty_title.setText("Your writing space is ready")
            self.empty_message.setText(
                "Create a note, task, code snippet, or research entry. Your source remains an "
                "ordinary Markdown or text file in this workspace."
            )
        self.surface.setCurrentIndex(0)

    def show_document(self) -> None:
        self.surface.setCurrentIndex(1)

    def update_count(self, text: str) -> None:
        words = len(text.split())
        characters = len(text)
        word_label = "word" if words == 1 else "words"
        character_label = "character" if characters == 1 else "characters"
        self.word_count.setText(f"{words} {word_label} • {characters} {character_label}")

    def apply_readable_line_spacing(self) -> None:
        """Apply the contract's 1.45 writing rhythm without changing source bytes."""

        cursor = self.editor.textCursor()
        position = cursor.position()
        cursor.select(QtGui.QTextCursor.SelectionType.Document)
        block_format = QtGui.QTextBlockFormat()
        block_format.setLineHeight(
            145.0,
            QtGui.QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
        )
        cursor.mergeBlockFormat(block_format)
        cursor.clearSelection()
        cursor.setPosition(min(position, len(self.editor.toPlainText())))
        self.editor.setTextCursor(cursor)


class InspectorPanel(QtWidgets.QWidget):
    """Secondary metadata and mode fields kept out of the writing surface."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("inspectorPanel")
        self.setMinimumWidth(240)
        self.resize(INSPECTOR_WIDTH, 720)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(16)
        eyebrow = QtWidgets.QLabel("NOTE DETAILS")
        eyebrow.setProperty("role", "eyebrow")
        outer.addWidget(eyebrow)

        form = QtWidgets.QFormLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(8)
        self.kind_label = QtWidgets.QLabel("No selection")
        self.kind_label.setObjectName("artifactKindLabel")
        self.status_field = QtWidgets.QLineEdit()
        self.status_field.setObjectName("artifactStatusField")
        self.tags_field = QtWidgets.QLineEdit()
        self.tags_field.setObjectName("artifactTagsField")
        self.tags_field.setPlaceholderText("comma, separated")
        self.format_label = QtWidgets.QLabel("—")
        self.format_label.setObjectName("artifactFormatLabel")
        self.path_value = QtWidgets.QLabel("—")
        self.path_value.setObjectName("artifactPathLabel")
        self.path_value.setWordWrap(True)
        self.path_value.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        _accessible(self.status_field, "Note status")
        _accessible(self.tags_field, "Note tags", "Comma-separated tags")
        form.addRow("Mode", self.kind_label)
        form.addRow("Status", self.status_field)
        form.addRow("Tags", self.tags_field)
        form.addRow("Format", self.format_label)
        form.addRow("Path", self.path_value)
        outer.addLayout(form)

        self.mode_fields = QtWidgets.QStackedWidget()
        self.mode_fields.setObjectName("editorModeFields")
        self.mode_fields.addWidget(self._note_page())
        self.mode_fields.addWidget(self._task_page())
        self.mode_fields.addWidget(self._snippet_page())
        self.mode_fields.addWidget(self._research_page())
        outer.addWidget(self.mode_fields)
        outer.addStretch()

    @staticmethod
    def _note_page() -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        note = QtWidgets.QLabel("Notes use the common status and tag fields above.")
        note.setProperty("role", "muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        return page

    def _task_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QGroupBox("Task")
        form = QtWidgets.QFormLayout(page)
        self.task_priority = QtWidgets.QComboBox()
        self.task_priority.addItems(["low", "normal", "high", "urgent"])
        self.task_due = QtWidgets.QDateEdit()
        self.task_due.setCalendarPopup(True)
        self.task_due.setMinimumDate(QtCore.QDate(1900, 1, 1))
        self.task_due.setSpecialValueText("No due date")
        _accessible(self.task_priority, "Task priority")
        _accessible(self.task_due, "Task due date")
        form.addRow("Priority", self.task_priority)
        form.addRow("Due", self.task_due)
        return page

    def _snippet_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QGroupBox("Code")
        form = QtWidgets.QFormLayout(page)
        self.snippet_language = QtWidgets.QLineEdit()
        self.snippet_source = QtWidgets.QLineEdit()
        _accessible(self.snippet_language, "Code language")
        _accessible(self.snippet_source, "Code source or related path")
        form.addRow("Language", self.snippet_language)
        form.addRow("Source", self.snippet_source)
        return page

    def _research_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QGroupBox("Research")
        form = QtWidgets.QFormLayout(page)
        self.research_question = QtWidgets.QLineEdit()
        self.related_project = QtWidgets.QLineEdit()
        _accessible(self.research_question, "Research question")
        _accessible(self.related_project, "Related project")
        form.addRow("Question", self.research_question)
        form.addRow("Related project", self.related_project)
        return page

    def set_mode(self, kind: ArtifactKind) -> None:
        indexes = {
            ArtifactKind.NOTE: 0,
            ArtifactKind.TASK: 1,
            ArtifactKind.SNIPPET: 2,
            ArtifactKind.RESEARCH: 3,
        }
        self.mode_fields.setCurrentIndex(indexes[kind])


class TrashPanel(QtWidgets.QWidget):
    """Recoverable Trash view with restore-first command hierarchy."""

    restoreRequested = QtCore.Signal()
    emptyRequested = QtCore.Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("trashPage")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(32, 32, 32, 24)
        layout.setSpacing(16)
        title = QtWidgets.QLabel("Trash")
        title.setProperty("role", "helpTitle")
        explanation = QtWidgets.QLabel(
            "Notes here are recoverable and never expire automatically. Restore an entry or "
            "permanently empty Trash with explicit confirmation."
        )
        explanation.setWordWrap(True)
        explanation.setMaximumWidth(760)
        layout.addWidget(title)
        layout.addWidget(explanation)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["Title", "Original path", "Deleted (UTC)", "ID"])
        self.tree.setObjectName("trashTree")
        self.tree.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        _accessible(self.tree, "Recoverable Trash entries")
        layout.addWidget(self.tree, 1)
        actions = QtWidgets.QHBoxLayout()
        self.restore_button = QtWidgets.QPushButton("Restore selected")
        self.restore_button.setProperty("role", "primary")
        self.restore_button.clicked.connect(self.restoreRequested)
        self.empty_button = QtWidgets.QPushButton("Permanently empty Trash…")
        self.empty_button.setObjectName("emptyTrashButton")
        self.empty_button.setProperty("role", "danger")
        self.empty_button.clicked.connect(self.emptyRequested)
        actions.addWidget(self.restore_button)
        actions.addStretch()
        actions.addWidget(self.empty_button)
        layout.addLayout(actions)


class PromotionPanel(QtWidgets.QWidget):
    """Exact-preview GitHub publication view."""

    prepareRequested = QtCore.Signal()
    submitRequested = QtCore.Signal()
    recoverRequested = QtCore.Signal()
    newPublicationRequested = QtCore.Signal()
    manageDestinationsRequested = QtCore.Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("promotionPage")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(32, 32, 32, 24)
        layout.setSpacing(16)
        title = QtWidgets.QLabel("Send notes to GitHub")
        title.setProperty("role", "helpTitle")
        explanation = QtWidgets.QLabel(
            "Choose a saved repository destination, review the exact file changes, then separately "
            "confirm a draft pull request. Your Scratchpad notes stay in this workspace."
        )
        explanation.setWordWrap(True)
        explanation.setMaximumWidth(820)
        layout.addWidget(title)
        layout.addWidget(explanation)
        self.workflow_splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.workflow_splitter.setObjectName("promotionWorkflowSplitter")
        self.workflow_splitter.setChildrenCollapsible(False)
        self.workflow_splitter.setHandleWidth(16)

        setup = QtWidgets.QWidget()
        setup.setObjectName("promotionSetup")
        setup.setMinimumWidth(288)
        setup.setMaximumWidth(400)
        setup_layout = QtWidgets.QVBoxLayout(setup)
        setup_layout.setContentsMargins(0, 0, 0, 0)
        setup_layout.setSpacing(8)

        destination_heading = QtWidgets.QLabel("DESTINATION")
        destination_heading.setProperty("role", "eyebrow")
        setup_layout.addWidget(destination_heading)
        self.destination_stack = QtWidgets.QStackedWidget()
        self.destination_stack.setMinimumHeight(144)
        self.empty_state = QtWidgets.QWidget()
        empty_layout = QtWidgets.QVBoxLayout(self.empty_state)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_message = QtWidgets.QLabel(
            "No GitHub destinations are configured. Add a repository and target folder in "
            "Workspace Settings first."
        )
        empty_message.setWordWrap(True)
        empty_message.setProperty("role", "muted")
        self.manage_destinations_button = QtWidgets.QPushButton("Manage destinations…")
        self.manage_destinations_button.clicked.connect(self.manageDestinationsRequested)
        empty_layout.addWidget(empty_message)
        empty_layout.addWidget(
            self.manage_destinations_button,
            alignment=QtCore.Qt.AlignLeft,
        )
        empty_layout.addStretch()
        self.destination_stack.addWidget(self.empty_state)

        configured = QtWidgets.QWidget()
        configured_layout = QtWidgets.QVBoxLayout(configured)
        configured_layout.setContentsMargins(0, 0, 0, 0)
        configured_layout.setSpacing(8)
        destination_label = QtWidgets.QLabel("Saved destination")
        self.destination_choice = QtWidgets.QStackedWidget()
        self.destination_choice.setObjectName("promotionDestinationChoice")
        self.single_destination_summary = QtWidgets.QLabel()
        self.single_destination_summary.setObjectName("promotionDestinationSummary")
        self.single_destination_summary.setProperty("role", "selectionSummary")
        self.single_destination_summary.setWordWrap(True)
        self.single_destination_summary.setTextInteractionFlags(
            QtCore.Qt.TextSelectableByMouse
        )
        self.destination = QtWidgets.QComboBox()
        self.destination.setObjectName("promotionDestination")
        self.destination.currentIndexChanged.connect(self._show_destination_details)
        self.destination_choice.addWidget(self.single_destination_summary)
        self.destination_choice.addWidget(self.destination)
        self.destination_details = QtWidgets.QLabel()
        self.destination_details.setObjectName("destinationDetails")
        self.destination_details.setWordWrap(True)
        self.destination_details.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.destination_details.setProperty("role", "muted")
        manage = QtWidgets.QPushButton("Manage destinations…")
        manage.clicked.connect(self.manageDestinationsRequested)
        destination_label.setBuddy(self.destination)
        _accessible(
            self.destination,
            "GitHub destination",
            "Choose a saved repository and target folder",
        )
        configured_layout.addWidget(destination_label)
        configured_layout.addWidget(self.destination_choice)
        configured_layout.addWidget(self.destination_details)
        configured_layout.addWidget(manage, alignment=QtCore.Qt.AlignLeft)
        self.destination_stack.addWidget(configured)
        setup_layout.addWidget(self.destination_stack)

        notes_heading = QtWidgets.QLabel("NOTES TO SEND")
        notes_heading.setProperty("role", "eyebrow")
        setup_layout.addWidget(notes_heading)
        notes_help = QtWidgets.QLabel(
            "Choose notes from this workspace. Their destination filenames are shown in the exact preview."
        )
        notes_help.setWordWrap(True)
        notes_help.setProperty("role", "muted")
        self.note_selector = QtWidgets.QListWidget()
        self.note_selector.setObjectName("promotionNoteSelector")
        self.note_selector.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.note_selector.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.note_selector.setWordWrap(True)
        self.note_selector.setMinimumHeight(152)
        self.note_selector.itemChanged.connect(self._update_prepare_enabled)
        self.selection_state = QtWidgets.QLabel("No notes selected")
        self.selection_state.setObjectName("promotionSelectionState")
        self.selection_state.setProperty("role", "muted")
        _accessible(
            self.note_selector,
            "Notes to send",
            "Check one or more Scratchpad notes to include in the GitHub preview",
        )
        setup_layout.addWidget(notes_help)
        setup_layout.addWidget(self.note_selector)
        setup_layout.addWidget(self.selection_state)

        self.prepare_button = QtWidgets.QPushButton("Prepare exact changes")
        self.prepare_button.setProperty("role", "primary")
        self.prepare_button.setMaximumWidth(280)
        self.prepare_button.setSizePolicy(
            QtWidgets.QSizePolicy.Maximum,
            QtWidgets.QSizePolicy.Fixed,
        )
        self.prepare_button.clicked.connect(self.prepareRequested)
        setup_layout.addWidget(
            self.prepare_button,
            alignment=QtCore.Qt.AlignLeft,
        )
        setup_layout.addStretch()

        review = QtWidgets.QWidget()
        review.setObjectName("promotionReview")
        review_layout = QtWidgets.QVBoxLayout(review)
        review_layout.setContentsMargins(0, 0, 0, 0)
        review_layout.setSpacing(8)
        self.preview_label = QtWidgets.QLabel("Exact changes")
        self.preview_label.setProperty("role", "regionTitle")
        self.preview_state = WrappingLabel(
            "Nothing has been prepared. Choose a destination and notes, then prepare the exact changes."
        )
        self.preview_state.setObjectName("promotionState")
        self.preview_state.setTextFormat(QtCore.Qt.PlainText)
        self.preview_state.setProperty("role", "muted")
        self.preview = QtWidgets.QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setObjectName("promotionPreview")
        self.preview.setPlaceholderText("The exact destination diff will appear here.")
        self.preview.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        _accessible(self.preview, "Exact GitHub diff preview")
        self.submit_button = QtWidgets.QPushButton("Create draft pull request…")
        self.submit_button.setEnabled(False)
        self.submit_button.clicked.connect(self.submitRequested)
        review_layout.addWidget(self.preview_label)
        review_layout.addWidget(self.preview_state)
        self.recover_button = QtWidgets.QPushButton("Resume incomplete publication…")
        self.recover_button.setObjectName("promotionRecoverButton")
        self.recover_button.setToolTip("Reopen a saved publication without preparing or pushing a different commit.")
        self.recover_button.clicked.connect(self.recoverRequested)
        self.recover_button.hide()
        review_layout.addWidget(self.recover_button, alignment=QtCore.Qt.AlignLeft)
        review_layout.addWidget(self.preview, 1)
        review_layout.addWidget(self.submit_button, alignment=QtCore.Qt.AlignRight)

        self.setup_scroll = QtWidgets.QScrollArea()
        self.setup_scroll.setObjectName("promotionSetupScroll")
        self.setup_scroll.setWidgetResizable(True)
        self.setup_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setup_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setup_scroll.setMinimumWidth(304)
        self.setup_scroll.setMaximumWidth(416)
        self.setup_pages = QtWidgets.QStackedWidget()
        self.setup_pages.addWidget(setup)
        self.saved_setup = QtWidgets.QWidget()
        self.saved_setup.setObjectName("promotionSavedSetup")
        saved_layout = QtWidgets.QVBoxLayout(self.saved_setup)
        saved_layout.setContentsMargins(0, 0, 0, 0)
        saved_layout.setSpacing(8)
        heading = QtWidgets.QLabel("Saved destination")
        heading.setProperty("role", "regionTitle")
        self.saved_details = WrappingLabel("")
        self.saved_details.setObjectName("promotionSavedDetails")
        self.saved_details.setTextFormat(QtCore.Qt.PlainText)
        self.saved_details.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.saved_details.setProperty("role", "muted")
        files_heading = QtWidgets.QLabel("Reviewed files")
        files_heading.setProperty("role", "regionTitle")
        self.saved_files = QtWidgets.QListWidget()
        self.saved_files.setObjectName("promotionSavedFiles")
        self.saved_files.setWordWrap(True)
        self.saved_files.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.saved_files.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.saved_files.setMinimumHeight(120)
        help_text = WrappingLabel("Recovery uses the saved publication, not current destination settings.")
        help_text.setProperty("role", "muted")
        self.new_publication_button = QtWidgets.QPushButton("Back to new publication")
        self.new_publication_button.clicked.connect(self.newPublicationRequested)
        for widget in (heading, self.saved_details, files_heading, self.saved_files, help_text):
            saved_layout.addWidget(widget)
        saved_layout.addWidget(self.new_publication_button, alignment=QtCore.Qt.AlignLeft)
        saved_layout.addStretch()
        self.setup_pages.addWidget(self.saved_setup)
        self.setup_scroll.setWidget(self.setup_pages)

        self.workflow_splitter.addWidget(self.setup_scroll)
        self.workflow_splitter.addWidget(review)
        self.workflow_splitter.setStretchFactor(0, 0)
        self.workflow_splitter.setStretchFactor(1, 1)
        self.workflow_splitter.setSizes([336, 760])
        layout.addWidget(self.workflow_splitter, 1)
        self._destinations: tuple[GitHubDestination, ...] = ()
        self.set_destinations(())

    def set_notes(
        self,
        notes: tuple[ArtifactRecord, ...],
        *,
        selected: Path | None = None,
    ) -> None:
        """Project library records as choices while preserving selection."""

        selected_paths = {path.as_posix() for path in self.selected_paths()}
        if selected is not None:
            selected_paths.add(selected.as_posix())
        blocker = QtCore.QSignalBlocker(self.note_selector)
        self.note_selector.clear()
        for note in notes:
            path = note.path.as_posix()
            item = QtWidgets.QListWidgetItem(f"{note.title}\n{path}")
            item.setData(QtCore.Qt.UserRole, path)
            item.setToolTip(path)
            item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
            item.setCheckState(
                QtCore.Qt.Checked if path in selected_paths else QtCore.Qt.Unchecked
            )
            item.setSizeHint(QtCore.QSize(0, 52))
            self.note_selector.addItem(item)
        del blocker
        self._update_prepare_enabled()

    def selected_paths(self) -> tuple[Path, ...]:
        return tuple(
            Path(str(self.note_selector.item(row).data(QtCore.Qt.UserRole)))
            for row in range(self.note_selector.count())
            if self.note_selector.item(row).checkState() == QtCore.Qt.Checked
        )

    def check_note(self, path: Path) -> bool:
        """Make one editor-selected note the sole explicit quick selection."""

        target = path.as_posix()
        blocker = QtCore.QSignalBlocker(self.note_selector)
        for row in range(self.note_selector.count()):
            item = self.note_selector.item(row)
            matches = item.data(QtCore.Qt.UserRole) == target
            item.setCheckState(QtCore.Qt.Checked if matches else QtCore.Qt.Unchecked)
            if matches:
                self.note_selector.setCurrentItem(
                    item,
                    QtCore.QItemSelectionModel.NoUpdate,
                )
                self.note_selector.scrollToItem(item)
        del blocker
        self._update_prepare_enabled()
        return any(
            self.note_selector.item(row).data(QtCore.Qt.UserRole) == target
            for row in range(self.note_selector.count())
        )

    def _update_prepare_enabled(self, *_args) -> None:
        count = len(self.selected_paths())
        noun = "note" if count == 1 else "notes"
        self.selection_state.setText(
            f"{count} {noun} selected" if count else "No notes selected"
        )
        self.prepare_button.setEnabled(
            bool(self._destinations) and bool(count)
        )

    def set_destinations(
        self,
        destinations: tuple[GitHubDestination, ...],
        *,
        selected: str | None = None,
    ) -> None:
        """Project validated destination truth without owning configuration."""

        self._destinations = destinations
        blocker = QtCore.QSignalBlocker(self.destination)
        self.destination.clear()
        for destination in destinations:
            target = destination.repository
            if destination.directory:
                target = f"{target}/{destination.directory.strip('/')}"
            else:
                target = f"{target} — repository root"
            label = f"{destination.name} — {target}"
            self.destination.addItem(label, destination.name)
            self.destination.setItemData(
                self.destination.count() - 1,
                label,
                QtCore.Qt.ToolTipRole,
            )
        if selected:
            index = self.destination.findData(selected)
            if index >= 0:
                self.destination.setCurrentIndex(index)
        if len(destinations) == 1:
            self.destination.setCurrentIndex(0)
            self.single_destination_summary.setText(self.destination.itemText(0))
            self.single_destination_summary.setToolTip(self.destination.itemText(0))
            self.destination_choice.setCurrentWidget(self.single_destination_summary)
        else:
            self.single_destination_summary.clear()
            self.destination_choice.setCurrentWidget(self.destination)
        del blocker
        self.destination_stack.setCurrentIndex(1 if destinations else 0)
        self._update_prepare_enabled()
        self._show_destination_details()

    def _show_destination_details(self, *_args) -> None:
        index = self.destination.currentIndex()
        if index < 0 or index >= len(self._destinations):
            self.destination_details.clear()
            return
        destination = self._destinations[index]
        folder = destination.directory or "repository root"
        branch = destination.base_branch or "repository default"
        catalog = f"\nCatalog: {destination.catalog_path}" if destination.catalog_path else ""
        if destination.catalog_preserve_categories:
            catalog += "\nOrganization: preserve categories"
        self.destination_details.setText(
            f"Repository: {destination.repository}\n"
            f"Exact folder: {folder}\nBase branch: {branch}{catalog}"
        )
        self.prepare_button.setText("Prepare exact changes")

    def show_prepared(self, plan: PromotionPlan, preview: str) -> None:
        self.preview.setPlainText(preview)
        folder = plan.destination.directory or "repository root (explicit)"
        targets = ", ".join(item.target_path.as_posix() for item in plan.files)
        branch = plan.preview_base_branch or plan.destination.base_branch or "repository default"
        catalog = f"Catalog: {plan.destination.catalog_path}. " if plan.destination.catalog_path else ""
        if plan.destination.catalog_preserve_categories:
            catalog += "Categories preserved. "
        self.preview_state.setText(
            f"Prepared {plan.id} for {plan.destination.repository}. "
            f"Base branch: {branch}. Exact folder: {folder}. Exact target files: {targets}. "
            f"{catalog}Inspect every change before continuing."
        )
        self.submit_button.setText(
            "Resume draft pull request…" if plan.state.recoverable else "Create draft pull request…"
        )
        self.submit_button.setEnabled(True)
        if plan.state.recoverable:
            lines = [
                plan.destination.name,
                plan.destination.repository,
                f"Folder: {folder}",
                f"Base: {branch}",
            ]
            if plan.destination.catalog_path:
                lines.append(f"Catalog: {plan.destination.catalog_path}")
            if plan.destination.catalog_preserve_categories:
                lines.append("Preserve note categories")
            self.saved_details.setText("\n".join(lines))
            self.saved_files.clear()
            for item in plan.files:
                self.saved_files.addItem(item.target_path.as_posix())
            if plan.destination.catalog_path:
                self.saved_files.addItem(plan.destination.catalog_path)
            self.setup_pages.setCurrentWidget(self.saved_setup)
            self.preview_state.setText(
                f"Incomplete publication ({plan.state})\n"
                f"Branch: {plan.branch}\nCommit: {plan.publication_commit}"
            )
        else:
            self.setup_pages.setCurrentIndex(0)

    def clear_prepared(self) -> None:
        self.setup_pages.setCurrentIndex(0)
        self.saved_details.clear()
        self.saved_files.clear()
        self.submit_button.setText("Create draft pull request…")
        self.preview.clear()
        self.preview_state.setText(
            "Nothing has been prepared. Choose a destination and notes, then prepare the exact changes."
        )
        self.submit_button.setEnabled(False)
