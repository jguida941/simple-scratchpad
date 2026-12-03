"""Native Simple Scratchpad window backed only by shared application services."""

from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from . import __version__
from .application import ContentConflict, ScratchpadApplication
from .core import NoteRecord, ScratchpadRepository
from .desktop_design import (
    INSPECTOR_WIDTH,
    LIBRARY_WIDTH,
    WINDOW_DEFAULT_HEIGHT,
    WINDOW_DEFAULT_WIDTH,
    WINDOW_MIN_HEIGHT,
    WINDOW_MIN_WIDTH,
    apply_desktop_theme,
)
from .mode_catalog import ModeDefinition, navigation_definitions
from .models import ArtifactKind, ArtifactRecord
from .github_api import GitHubApiClient
from .promotion import PromotionService
from .qt_actions import DesktopCommands
from .qt_dialogs import CaptureDialog, SettingsDialog
from .qt_help import AboutDialog, HelpPage
from .qt_panels import (
    CollectionPanel,
    EditorPanel,
    InspectorPanel,
    LibraryPanel,
    PromotionPanel,
    TrashPanel,
)


class MainWindow(QtWidgets.QMainWindow):
    """Native editor for portable artifacts, recovery, and reviewed publication."""

    _STATE_PREFIX = "desktop/v3"

    def __init__(
        self,
        repository: ScratchpadRepository | ScratchpadApplication,
        *,
        settings: QtCore.QSettings | None = None,
    ) -> None:
        super().__init__()
        self.application = (
            repository
            if isinstance(repository, ScratchpadApplication)
            else ScratchpadApplication(repository)
        )
        self.repository = self.application.repository
        self.promotions = PromotionService(self.application)
        self.github = GitHubApiClient()
        state_path = self.repository.root / ".scratchpad" / "desktop-state.ini"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_store = settings or QtCore.QSettings(
            str(state_path),
            QtCore.QSettings.IniFormat,
        )
        self._loaded_path: Path | None = None
        self._loaded_artifact: ArtifactRecord | None = None
        self._editor_loading = False
        self._editor_dirty = False
        self._visible_notes: dict[Path, ArtifactRecord] = {}
        self._promotion_id: str | None = None
        self._navigation_guard = False

        self.setWindowTitle(f"Simple Scratchpad {__version__} — {self.repository.root.name}")
        self.setObjectName("scratchpadWindow")
        self.setProperty("archetype", "writing-workbench")
        self.setMinimumSize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)
        self.resize(WINDOW_DEFAULT_WIDTH, WINDOW_DEFAULT_HEIGHT)

        config = self.application.config.load()
        interface_scale = float(config.appearance.get("interface_scale", 1.0))
        editor_font_scale = float(config.appearance["font_scale"])
        app = QtWidgets.QApplication.instance()
        if isinstance(app, QtWidgets.QApplication):
            self.theme = apply_desktop_theme(
                app,
                str(config.appearance["theme"]),
                interface_scale,
                editor_font_scale,
            )
        self._build_ui(config.enabled_modes, config.default_mode)
        self.commands = DesktopCommands(
            self,
            config.shortcuts,
            interface_scale,
        )
        self.commands.build_menus()
        self.commands.build_toolbar(self.theme)
        self._connect_editor_fields()
        self._restore_layout_state()
        # Startup navigation is a workspace preference, not a window-layout
        # projection. Old last-view values must not override the default.
        self._set_navigation(config.default_mode)
        self.refresh()

    # ------------------------------------------------------------------ shell

    def _build_ui(self, enabled_modes: tuple[str, ...], default_mode: str) -> None:
        self.editor_panel = EditorPanel()
        self.editor_panel.newRequested.connect(self.capture_note)
        self.editor_panel.helpRequested.connect(self.show_help)
        self.editor_panel.saveRequested.connect(self.save_current)
        self.editor_panel.revertRequested.connect(self.revert_current)
        self.trash_panel = TrashPanel()
        self.trash_panel.restoreRequested.connect(self.restore_selected)
        self.trash_panel.emptyRequested.connect(self.empty_trash)
        self.promotion_panel = PromotionPanel()
        self.promotion_panel.prepareRequested.connect(self.prepare_promotion)
        self.promotion_panel.submitRequested.connect(self.submit_promotion)
        self.promotion_panel.recoverRequested.connect(self.recover_promotion)
        self.promotion_panel.newPublicationRequested.connect(self._invalidate_promotion_preview)
        self.promotion_panel.manageDestinationsRequested.connect(
            lambda: self.settings(focus_github=True)
        )
        self.help_page = HelpPage()
        self.help_page.newRequested.connect(self.capture_note)
        self.help_page.settingsRequested.connect(self.settings)
        self.help_page.openFolderRequested.connect(self.open_folder)

        self.tabs = QtWidgets.QStackedWidget()
        self.tabs.setObjectName("views")
        self.tabs.addWidget(self.editor_panel)
        self.tabs.addWidget(self.trash_panel)
        self.tabs.addWidget(self.promotion_panel)
        self.tabs.addWidget(self.help_page)
        center = QtWidgets.QWidget()
        center.setObjectName("documentCenter")
        center.setAccessibleName("Document work area")
        center_layout = QtWidgets.QVBoxLayout(center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.addWidget(self.tabs)
        self.library_panel = LibraryPanel(
            self.repository.root.name,
            str(self.repository.root),
            enabled_modes,
            default_mode,
        )
        self.library_panel.mode_navigation.currentItemChanged.connect(self._navigation_changed)
        self.collection_panel = self.library_panel.collection_panel
        self.inspector_panel = InspectorPanel()

        self.workspace_splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.workspace_splitter.setObjectName("workspaceSplitter")
        self.workspace_splitter.setAccessibleName("Library and document divider")
        self.workspace_splitter.setChildrenCollapsible(True)
        self.workspace_splitter.setHandleWidth(6)
        for widget in (
            self.library_panel,
            center,
            self.inspector_panel,
        ):
            self.workspace_splitter.addWidget(widget)
        self.workspace_splitter.setCollapsible(1, False)
        self.workspace_splitter.setStretchFactor(0, 0)
        self.workspace_splitter.setStretchFactor(1, 1)
        self.workspace_splitter.setStretchFactor(2, 0)
        self.workspace_splitter.setSizes(
            [LIBRARY_WIDTH, WINDOW_DEFAULT_WIDTH - LIBRARY_WIDTH, 0]
        )
        self.workspace_splitter.splitterMoved.connect(
            self._workspace_splitter_moved
        )
        self.inspector_panel.hide()

        shell = QtWidgets.QWidget()
        shell.setObjectName("workspaceShell")
        shell.setAccessibleName("Scratchpad workspace")
        shell_layout = QtWidgets.QVBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        shell_layout.addWidget(self.workspace_splitter)
        self.setCentralWidget(shell)

        self._expose_panel_fields()
        self.statusBar().setObjectName("workspaceStatus")
        self.statusBar().setAccessibleName("Workspace status")
        self.statusBar().setToolTip(str(self.repository.root))

    def _expose_panel_fields(self) -> None:
        """Keep the established GUI test/plugin surface while panels own layout."""

        self.mode_filter = self.library_panel.mode_navigation
        self.notes_tree = self.collection_panel.notes_tree
        self.title_field = self.editor_panel.title_field
        self.note_tabs = self.editor_panel.note_tabs
        self.editor = self.editor_panel.editor
        self.preview = self.editor_panel.preview
        self.editor_state = self.editor_panel.editor_state
        self.kind_label = self.inspector_panel.kind_label
        self.status_field = self.inspector_panel.status_field
        self.tags_field = self.inspector_panel.tags_field
        self.mode_fields = self.inspector_panel.mode_fields
        self.task_priority = self.inspector_panel.task_priority
        self.task_due = self.inspector_panel.task_due
        self.snippet_language = self.inspector_panel.snippet_language
        self.snippet_source = self.inspector_panel.snippet_source
        self.research_question = self.inspector_panel.research_question
        self.related_project = self.inspector_panel.related_project
        self.trash_tree = self.trash_panel.tree
        self.promotion_destination = self.promotion_panel.destination
        self.promotion_preview = self.promotion_panel.preview
        self.submit_promotion_button = self.promotion_panel.submit_button

    def _connect_editor_fields(self) -> None:
        self.search.textEdited.connect(self._search_edited)
        self.search.textChanged.connect(self.refresh_notes)
        self.notes_tree.currentItemChanged.connect(self.note_selection_changed)
        self.title_field.textEdited.connect(self._mark_editor_dirty)
        self.status_field.textEdited.connect(self._mark_editor_dirty)
        self.tags_field.textEdited.connect(self._mark_editor_dirty)
        self.task_priority.currentIndexChanged.connect(self._mark_editor_dirty)
        self.task_due.dateChanged.connect(self._mark_editor_dirty)
        self.snippet_language.textEdited.connect(self._mark_editor_dirty)
        self.snippet_source.textEdited.connect(self._mark_editor_dirty)
        self.research_question.textEdited.connect(self._mark_editor_dirty)
        self.related_project.textEdited.connect(self._mark_editor_dirty)
        self.editor.textChanged.connect(self._editor_text_changed)
        self.note_tabs.currentChanged.connect(self._document_tab_changed)
        self.promotion_destination.currentIndexChanged.connect(
            self._invalidate_promotion_preview
        )
        self.promotion_panel.note_selector.itemChanged.connect(
            self._invalidate_promotion_preview
        )

    # ---------------------------------------------------------- navigation UI

    def _navigation_changed(self, current, previous=None) -> None:
        if self._navigation_guard or current is None:
            return
        definition = current.data(QtCore.Qt.UserRole)
        if not isinstance(definition, ModeDefinition):
            return
        if not self._confirm_pending_changes():
            self._navigation_guard = True
            try:
                if previous is not None:
                    self.mode_filter.setCurrentItem(previous)
            finally:
                self._navigation_guard = False
            return
        self._show_definition(definition)

    def _show_definition(self, definition: ModeDefinition) -> None:
        indexes = {"artifacts": 0, "trash": 1, "promotions": 2, "help": 3}
        self.tabs.setCurrentIndex(indexes.get(definition.view, 0))
        if definition.view == "artifacts":
            self.refresh_notes()
        elif definition.view == "trash":
            self.set_supporting_panel_visible("inspector", False)
            self.refresh_trash()
        elif definition.view == "promotions":
            self.set_supporting_panel_visible("inspector", False)
            self.use_selected_for_promotion(only_when_empty=True)
            self.refresh_destinations()
        elif definition.view == "help":
            self.set_supporting_panel_visible("library", True)
            self.set_supporting_panel_visible("inspector", False)
        self._sync_action_context()

    def activate_view(self, identity: str) -> None:
        if not self._confirm_pending_changes():
            return
        for row in range(self.mode_filter.count()):
            definition = self.mode_filter.item(row).data(QtCore.Qt.UserRole)
            if isinstance(definition, ModeDefinition) and definition.id == identity:
                self.mode_filter.setCurrentRow(row)
                return
        fallback = {"trash": 1, "promotions": 2, "help": 3}.get(identity, 0)
        self.tabs.setCurrentIndex(fallback)

    def show_help(self) -> None:
        self.set_supporting_panel_visible("library", True)
        self.activate_view("help")

    def _search_edited(self, _text: str) -> None:
        definition = self.library_panel.current_definition()
        if definition is None or definition.view != "artifacts":
            self.activate_view("all")

    def _sync_action_context(self) -> None:
        """Keep persistent toolbar commands honest about the active work surface."""

        if not hasattr(self, "save_action"):
            return
        document_active = (
            self.tabs.currentWidget() is self.editor_panel
            and self.editor_panel.surface.currentIndex() == 1
            and self._loaded_path is not None
        )
        for action in (
            self.revert_action,
            self.attach_action,
            self.open_file_action,
            self.move_action,
            self.trash_action,
        ):
            action.setEnabled(document_active)
        self.save_action.setEnabled(document_active and self._editor_dirty)
        self.editor_panel.revert_button.setEnabled(document_active)
        self.editor_panel.save_button.setEnabled(
            document_active and self._editor_dirty
        )

    def _supporting_panel(self, identity: str) -> tuple[int, QtWidgets.QWidget, int]:
        panels = {
            "library": (0, self.library_panel, LIBRARY_WIDTH),
            "inspector": (2, self.inspector_panel, INSPECTOR_WIDTH),
        }
        try:
            return panels[identity]
        except KeyError as exc:
            raise ValueError(f"unknown supporting panel: {identity}") from exc

    def set_supporting_panel_visible(self, identity: str, visible: bool) -> None:
        """Show/hide one secondary region while keeping the document dominant."""

        index, panel, preferred = self._supporting_panel(identity)
        panel.setVisible(visible)
        action = getattr(self, f"toggle_{identity}_action", None)
        if isinstance(action, QtGui.QAction):
            blocker = QtCore.QSignalBlocker(action)
            action.setChecked(visible)
            del blocker
        if not visible:
            return
        sizes = self.workspace_splitter.sizes()
        if sizes[index] > 0:
            return
        available = max(0, sizes[1] - self.editor.minimumWidth())
        restored = min(preferred, available)
        if restored > 0:
            sizes[index] = restored
            sizes[1] -= restored
            self.workspace_splitter.setSizes(sizes)

    def _workspace_splitter_moved(self, _position: int, _index: int) -> None:
        """Mirror a dragged-to-zero pane into its shared toggle action."""

        sizes = self.workspace_splitter.sizes()
        for identity in ("library", "inspector"):
            panel_index, panel, _preferred = self._supporting_panel(identity)
            action = getattr(self, f"toggle_{identity}_action", None)
            if not isinstance(action, QtGui.QAction):
                continue
            visible = not panel.isHidden() and sizes[panel_index] > 0
            blocker = QtCore.QSignalBlocker(action)
            action.setChecked(visible)
            del blocker

    def toggle_supporting_panel(self, identity: str) -> None:
        _index, panel, _preferred = self._supporting_panel(identity)
        action = getattr(self, f"toggle_{identity}_action", None)
        visible = action.isChecked() if isinstance(action, QtGui.QAction) else panel.isHidden()
        self.set_supporting_panel_visible(identity, visible)

    def focus_search(self) -> None:
        self.set_supporting_panel_visible("library", True)
        self.activate_view("all")
        self.search.setFocus(QtCore.Qt.ShortcutFocusReason)
        self.search.selectAll()

    def focus_artifact_list(self) -> None:
        self.set_supporting_panel_visible("library", True)
        self.notes_tree.setFocus(QtCore.Qt.ShortcutFocusReason)

    def focus_editor(self) -> None:
        self.tabs.setCurrentIndex(0)
        self.note_tabs.setCurrentIndex(0)
        self.editor.setFocus(QtCore.Qt.ShortcutFocusReason)

    def focus_inspector(self) -> None:
        self.set_supporting_panel_visible("inspector", True)
        self.status_field.setFocus(QtCore.Qt.ShortcutFocusReason)

    def _document_tab_changed(self, index: int) -> None:
        self.write_action.setChecked(index == 0)
        self.preview_action.setChecked(index == 1)

    # -------------------------------------------------------------- refreshes

    def _error(self, title: str, exc: Exception | str) -> None:
        QtWidgets.QMessageBox.critical(self, title, str(exc))

    def refresh(self) -> None:
        self.refresh_notes()
        self.refresh_trash()
        self.refresh_destinations()
        count = len(self.application.artifacts())
        noun = "note" if count == 1 else "notes"
        self.statusBar().showMessage(f"{count} {noun} • {self.repository.root.name}")

    def _active_artifact_kind(self) -> str | None:
        definition = self.library_panel.current_definition()
        if definition and definition.view == "artifacts" and definition.artifact_kind:
            return definition.artifact_kind.value
        return None

    def refresh_notes(self) -> None:
        selected = self._loaded_path or self.selected_note_path()
        query = self.search.text().strip()
        kind = self._active_artifact_kind()
        filters = {"kind": kind} if kind else {}
        artifacts = (
            self.application.search(query, **filters)
            if query
            else self.application.artifacts(**filters)
        )
        by_path = {artifact.path: artifact for artifact in artifacts}
        groups: dict[str, QtWidgets.QTreeWidgetItem] = {}
        selected_item = None
        blocker = QtCore.QSignalBlocker(self.notes_tree)
        self.notes_tree.clear()
        self.notes_tree.setRootIsDecorated(not bool(query))
        for artifact in artifacts:
            if query:
                item = QtWidgets.QTreeWidgetItem(
                    [f"{artifact.title}\n{artifact.path.as_posix()}"]
                )
                item.setData(0, QtCore.Qt.UserRole, artifact.path.as_posix())
                item.setToolTip(
                    0,
                    f"{artifact.path.as_posix()} • {artifact.kind.value} • {artifact.status}",
                )
                item.setSizeHint(0, QtCore.QSize(0, 48))
                self.notes_tree.addTopLevelItem(item)
                if selected == artifact.path:
                    selected_item = item
                continue
            group_name = (
                artifact.path.parts[0]
                if len(artifact.path.parts) > 1
                else "Unfiled"
            )
            parent = groups.get(group_name)
            if parent is None:
                parent = QtWidgets.QTreeWidgetItem(
                    [group_name.replace("-", " ").title()]
                )
                parent.setData(0, QtCore.Qt.UserRole, None)
                parent.setToolTip(0, group_name)
                groups[group_name] = parent
                self.notes_tree.addTopLevelItem(parent)
            item = QtWidgets.QTreeWidgetItem([artifact.title])
            item.setData(0, QtCore.Qt.UserRole, artifact.path.as_posix())
            item.setToolTip(
                0,
                f"{artifact.path.as_posix()} • {artifact.kind.value} • {artifact.status}",
            )
            parent.addChild(item)
            if selected == artifact.path:
                selected_item = item
        self._visible_notes = by_path
        definition = self.library_panel.current_definition()
        self.collection_panel.set_result_count(
            len(artifacts), query=bool(query),
            all_files=definition is not None and definition.id == "all",
        )
        self.promotion_panel.set_notes(tuple(self.application.artifacts()))
        if not query:
            self.notes_tree.expandAll()
        if selected_item is None and artifacts and not self._editor_dirty:
            first_item = self.notes_tree.topLevelItem(0)
            if query:
                selected_item = first_item
            elif first_item and first_item.childCount():
                selected_item = first_item.child(0)
        if selected_item is not None:
            self.notes_tree.setCurrentItem(selected_item)
            self.notes_tree.scrollToItem(
                selected_item,
                QtWidgets.QAbstractItemView.PositionAtCenter,
            )
        del blocker
        if selected_item is not None and not self._editor_dirty:
            path = Path(selected_item.data(0, QtCore.Qt.UserRole))
            self._load_note(by_path[path])
        elif not artifacts:
            self.editor_panel.show_welcome(no_results=bool(query))
            self._sync_action_context()

    def refresh_trash(self) -> None:
        self.trash_tree.clear()
        try:
            entries = self.application.trash_entries()
        except ValueError as exc:
            self._error("Trash error", exc)
            return
        for entry in entries:
            item = QtWidgets.QTreeWidgetItem(
                [entry.title, entry.original_path.as_posix(), entry.deleted_at, entry.id]
            )
            item.setData(0, QtCore.Qt.UserRole, entry.id)
            self.trash_tree.addTopLevelItem(item)
        for column in range(4):
            self.trash_tree.resizeColumnToContents(column)
        self.trash_panel.restore_button.setEnabled(bool(entries))
        self.trash_panel.empty_button.setEnabled(bool(entries))

    def refresh_destinations(self, *, selected: str | None = None) -> None:
        if selected is None:
            selected = self.promotion_destination.currentData()
        try:
            destinations = self.application.config.load().destinations
        except Exception as exc:
            self._error("Could not load GitHub destinations", exc)
            destinations = ()
        self.promotion_panel.set_destinations(destinations, selected=selected)
        self._refresh_recoverable_promotions()

    def _refresh_recoverable_promotions(self) -> None:
        try:
            pending = any(plan.state.recoverable for plan in self.promotions.plans())
            self.promotion_panel.recover_button.setVisible(pending)
        except Exception as exc:
            self.promotion_panel.recover_button.setVisible(True)
            self.promotion_panel.recover_button.setToolTip(f"Inspect saved publications: {exc}")

    def _invalidate_promotion_preview(self, *_args) -> None:
        if self._promotion_id is None:
            return
        self._promotion_id = None
        self.promotion_panel.clear_prepared()

    def use_selected_for_promotion(self, *, only_when_empty: bool = False) -> None:
        if self.promotion_panel.setup_pages.currentWidget() is self.promotion_panel.saved_setup:
            return
        relative = self.selected_note_path() or self._loaded_path
        if relative is None:
            return
        if only_when_empty and self.promotion_panel.selected_paths():
            return
        self.promotion_panel.check_note(relative)

    # --------------------------------------------------------------- selection

    def selected_note_path(self) -> Path | None:
        item = self.notes_tree.currentItem()
        raw = item.data(0, QtCore.Qt.UserRole) if item else None
        return Path(raw) if raw else None

    def selected_trash_id(self) -> str | None:
        item = self.trash_tree.currentItem()
        return str(item.data(0, QtCore.Qt.UserRole)) if item else None

    def _editor_text_changed(self) -> None:
        self.editor_panel.update_count(self.editor.toPlainText())
        self._mark_editor_dirty()

    def _mark_editor_dirty(self, *_args) -> None:
        if self._editor_loading or self._loaded_path is None:
            return
        self._editor_dirty = True
        self.editor_state.setText("Unsaved changes")
        self.editor_panel.save_button.setEnabled(True)
        self.save_action.setEnabled(True)

    def _load_note(self, note: ArtifactRecord | NoteRecord) -> None:
        artifact = (
            note
            if isinstance(note, ArtifactRecord)
            else self.application.artifact(note.path)
        )
        self._editor_loading = True
        try:
            self._loaded_path = artifact.path
            self._loaded_artifact = artifact
            self.editor_panel.show_document()
            self.editor.setPlainText(artifact.content)
            self.editor_panel.apply_readable_line_spacing()
            self.editor_panel.update_count(artifact.content)
            self.title_field.setText(artifact.title)
            self.editor_panel.path_label.setText(artifact.path.as_posix())
            self.editor_panel.path_label.setToolTip(str(self.repository.root / artifact.path))
            self.editor_panel.kind_badge.setText(artifact.kind.value.title())
            self.kind_label.setText(artifact.kind.value)
            self.status_field.setText(artifact.status)
            self.tags_field.setText(", ".join(artifact.tags))
            self.inspector_panel.format_label.setText(artifact.format)
            self.inspector_panel.path_value.setText(artifact.path.as_posix())
            self.inspector_panel.path_value.setToolTip(
                str(self.repository.root / artifact.path)
            )
            self._load_mode_fields(artifact)
            if artifact.format == "markdown":
                self.preview.setMarkdown(artifact.content)
                self.note_tabs.setTabEnabled(1, True)
                self.preview_action.setEnabled(True)
            else:
                self.preview.setPlainText(artifact.content)
                self.note_tabs.setTabEnabled(1, False)
                self.preview_action.setEnabled(False)
            self.note_tabs.setCurrentIndex(0)
            fixed = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
            if artifact.kind is ArtifactKind.SNIPPET:
                self.editor.setFont(fixed)
                self.editor.setObjectName("codeEditor")
            else:
                app = QtWidgets.QApplication.instance()
                self.editor.setFont(app.font() if app else QtGui.QFont())
                self.editor.setObjectName("markdownEditor")
            self.editor.style().unpolish(self.editor)
            self.editor.style().polish(self.editor)
            self._editor_dirty = False
            self.note_tabs.setTabText(0, "Write")
            self.editor_state.setText("Saved")
            self.editor_panel.save_button.setEnabled(False)
            self.save_action.setEnabled(False)
            for action in (
                self.revert_action,
                self.attach_action,
                self.open_file_action,
                self.move_action,
                self.trash_action,
            ):
                action.setEnabled(True)
        finally:
            self._editor_loading = False
        self._sync_action_context()

    def _load_mode_fields(self, artifact: ArtifactRecord) -> None:
        self.inspector_panel.set_mode(artifact.kind)
        fields = artifact.fields
        self.task_priority.setCurrentText(str(fields.get("priority", "normal")))
        due = QtCore.QDate.fromString(str(fields.get("due") or ""), "yyyy-MM-dd")
        self.task_due.setDate(
            due if due.isValid() else self.task_due.minimumDate()
        )
        self.snippet_language.setText(str(fields.get("language", "")))
        self.snippet_source.setText(
            str(fields.get("source") or fields.get("related_path") or "")
        )
        self.research_question.setText(str(fields.get("question") or ""))
        self.related_project.setText(str(fields.get("related_project") or ""))

    def _current_fields(self) -> dict[str, object]:
        if not self._loaded_artifact:
            return {}
        if self._loaded_artifact.kind is ArtifactKind.TASK:
            return {
                "priority": self.task_priority.currentText(),
                "due": (
                    None
                    if self.task_due.date() == self.task_due.minimumDate()
                    else self.task_due.date().toString("yyyy-MM-dd")
                ),
            }
        if self._loaded_artifact.kind is ArtifactKind.SNIPPET:
            return {
                "language": self.snippet_language.text().strip() or "text",
                "source": self.snippet_source.text().strip() or None,
            }
        if self._loaded_artifact.kind is ArtifactKind.RESEARCH:
            return {
                **self._loaded_artifact.fields,
                "question": self.research_question.text().strip() or None,
                "related_project": self.related_project.text().strip() or None,
            }
        return dict(self._loaded_artifact.fields)

    def _confirm_pending_changes(self) -> bool:
        if not self._editor_dirty:
            return True
        path = self._loaded_path.as_posix() if self._loaded_path else "this note"
        answer = QtWidgets.QMessageBox.warning(
            self,
            "Unsaved note changes",
            f"Save changes to {path}?",
            (
                QtWidgets.QMessageBox.Save
                | QtWidgets.QMessageBox.Discard
                | QtWidgets.QMessageBox.Cancel
            ),
            QtWidgets.QMessageBox.Save,
        )
        if answer == QtWidgets.QMessageBox.Save:
            return self.save_current(refresh_tree=False)
        if answer == QtWidgets.QMessageBox.Discard:
            self._editor_dirty = False
            self.note_tabs.setTabText(0, "Write")
            self.editor_state.setText("Changes discarded")
            return True
        return False

    def note_selection_changed(self, item, previous=None) -> None:
        raw = item.data(0, QtCore.Qt.UserRole) if item else None
        if not raw:
            return
        path = Path(raw)
        if (
            self._loaded_path is not None
            and path != self._loaded_path
            and not self._confirm_pending_changes()
        ):
            blocker = QtCore.QSignalBlocker(self.notes_tree)
            if previous is not None:
                self.notes_tree.setCurrentItem(previous)
            del blocker
            return
        artifact = self._visible_notes.get(path)
        if artifact:
            self._load_note(artifact)

    # -------------------------------------------------------------- mutations

    def save_current(self, _checked=False, *, refresh_tree: bool = True) -> bool:
        if self._loaded_path is None or self._loaded_artifact is None:
            return True
        self.editor_state.setText("Saving…")
        try:
            title = self.title_field.text().strip()
            title_change = title if title != self._loaded_artifact.title else None
            artifact = self.application.update(
                self._loaded_path,
                self.editor.toPlainText(),
                title=title_change,
                expected_sha256=self._loaded_artifact.sha256,
            )
            artifact = self.application.update_metadata(
                artifact.path,
                title=title_change,
                tags=tuple(
                    item.strip()
                    for item in self.tags_field.text().split(",")
                    if item.strip()
                ),
                status=self.status_field.text().strip() or "inbox",
                fields=self._current_fields(),
            )
            self._load_note(artifact)
            self.statusBar().showMessage(f"Saved {artifact.path.as_posix()}", 5000)
            if refresh_tree:
                self.refresh_notes()
            return True
        except ContentConflict as exc:
            self.editor_state.setText("Conflict — draft preserved")
            self._error("Note changed outside the app", exc)
            return False
        except Exception as exc:
            self.editor_state.setText("Save failed — draft preserved")
            self._error("Could not save note", exc)
            return False

    def revert_current(self) -> None:
        if self._loaded_path is None:
            return
        try:
            self._load_note(self.application.artifact(self._loaded_path))
            self.statusBar().showMessage(
                f"Reverted {self._loaded_path.as_posix()}",
                5000,
            )
        except Exception as exc:
            self._error("Could not reload note", exc)

    def capture_note(self) -> None:
        dialog = CaptureDialog(
            self,
            categories=self.application.config.load().categories,
        )
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        try:
            artifact = self.application.create(dialog.request())
            self._set_navigation("all")
            self.refresh()
            self._select_path(artifact.path)
            self.statusBar().showMessage(
                f"Created {artifact.path.as_posix()}",
                5000,
            )
        except Exception as exc:
            self._error("Could not create note", exc)

    def _set_navigation(self, identity: str) -> None:
        self._navigation_guard = True
        try:
            for row in range(self.mode_filter.count()):
                definition = self.mode_filter.item(row).data(QtCore.Qt.UserRole)
                if isinstance(definition, ModeDefinition) and definition.id == identity:
                    self.mode_filter.setCurrentRow(row)
                    self._show_definition(definition)
                    break
        finally:
            self._navigation_guard = False

    def _select_path(self, path: Path) -> None:
        iterator = QtWidgets.QTreeWidgetItemIterator(self.notes_tree)
        while iterator.value():
            item = iterator.value()
            if item.data(0, QtCore.Qt.UserRole) == path.as_posix():
                self.notes_tree.setCurrentItem(item)
                return
            iterator += 1

    def move_selected(self) -> None:
        source = self.selected_note_path()
        if not source or not self._confirm_pending_changes():
            return
        target, accepted = QtWidgets.QInputDialog.getText(
            self,
            "Move note",
            "Target folder or matching-format path:",
            text=source.as_posix(),
        )
        if accepted and target:
            try:
                moved = self.application.move(source, target)
                self._loaded_path = None
                self._loaded_artifact = None
                self.refresh()
                self._select_path(moved.path)
            except Exception as exc:
                self._error("Could not move note", exc)

    def attach_selected(self) -> None:
        source = self.selected_note_path()
        if not source:
            return
        selected, _selected_filter = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "Attach a file",
        )
        if selected:
            try:
                self.application.attach(source, selected)
                self._load_note(self.application.artifact(source))
                self.statusBar().showMessage(
                    f"Attached {Path(selected).name}",
                    5000,
                )
            except Exception as exc:
                self._error("Could not attach file", exc)

    def trash_selected(self) -> None:
        source = self.selected_note_path()
        if not source or not self._confirm_pending_changes():
            return
        answer = QtWidgets.QMessageBox.question(
            self,
            "Move to Trash",
            f"Move {source.as_posix()} to recoverable Trash?",
        )
        if answer == QtWidgets.QMessageBox.Yes:
            try:
                self.application.trash_put(source)
                self._loaded_path = None
                self._loaded_artifact = None
                self.refresh()
                self.activate_view("trash")
            except Exception as exc:
                self._error("Could not trash note", exc)

    def restore_selected(self) -> None:
        entry_id = self.selected_trash_id()
        if not entry_id:
            return
        try:
            artifact = self.application.trash_restore(entry_id)
            self.refresh()
            self.statusBar().showMessage(
                f"Restored {artifact.path.as_posix()}",
                5000,
            )
        except Exception as exc:
            self._error("Could not restore note", exc)

    def empty_trash(self) -> None:
        entries = self.application.trash_entries()
        if not entries:
            return
        noun = "entry" if len(entries) == 1 else "entries"
        answer = QtWidgets.QMessageBox.warning(
            self,
            "Permanently empty Trash",
            f"Permanently remove {len(entries)} recoverable {noun}? This cannot be undone.",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.Cancel,
            QtWidgets.QMessageBox.Cancel,
        )
        if answer == QtWidgets.QMessageBox.Yes:
            try:
                count = self.application.trash_empty()
                self.refresh()
                self.statusBar().showMessage(
                    f"Permanently removed {count} Trash {noun}",
                    5000,
                )
            except Exception as exc:
                self._error("Could not empty Trash", exc)

    # ----------------------------------------------------------- maintenance

    def reindex(self) -> None:
        try:
            changed = self.application.reindex()
            message = (
                "Catalog projections updated"
                if changed
                else "Catalog projections already current"
            )
            self.statusBar().showMessage(message, 5000)
        except Exception as exc:
            self._error("Could not update catalogs", exc)

    def doctor(self) -> None:
        diagnostics = self.application.diagnostics()
        text = "\n".join(
            f"{item.level.upper()}: {item.message}" for item in diagnostics
        )
        if not text:
            text = "OK: catalogs, metadata, managed paths, and Trash are consistent."
        QtWidgets.QMessageBox.information(self, "Scratchpad Doctor", text)

    def settings(self, _checked=False, *, focus_github: bool = False) -> None:
        dialog = SettingsDialog(
            self.application.config,
            self,
            github_client=self.github,
            focus_github=focus_github,
        )
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        try:
            dialog.save()
            preferred_destination = dialog.preferred_destination_name()
            self.application.reindex()
            config = self.application.config.load()
            self.commands.apply_shortcut_overrides(config.shortcuts)
            app = QtWidgets.QApplication.instance()
            if isinstance(app, QtWidgets.QApplication):
                interface_scale = float(
                    config.appearance.get("interface_scale", 1.0)
                )
                self.theme = apply_desktop_theme(
                    app,
                    str(config.appearance["theme"]),
                    interface_scale,
                    float(config.appearance["font_scale"]),
                )
                self.commands.apply_interface_scale(interface_scale, theme=self.theme)
            self._rebuild_navigation(config.enabled_modes, config.default_mode)
            self.refresh()
            if preferred_destination:
                self.activate_view("promotions")
                self.refresh_destinations(selected=preferred_destination)
            message = (
                "Workspace settings saved; review the GitHub destination"
                if preferred_destination
                else "Workspace settings saved"
            )
            self.statusBar().showMessage(message, 5000)
        except Exception as exc:
            self._error("Could not save settings", exc)

    def _rebuild_navigation(
        self,
        enabled_modes: tuple[str, ...],
        default_mode: str,
    ) -> None:
        current = self.library_panel.current_definition()
        identity = current.id if current else default_mode
        navigation = self.mode_filter
        self._navigation_guard = True
        try:
            navigation.clear()
            for definition in navigation_definitions(enabled_modes, include_help=True):
                navigation.add_definition(definition)
            rows = {
                navigation.item(row).data(QtCore.Qt.UserRole).id: row
                for row in range(navigation.count())
            }
            target = rows.get(identity, rows.get(default_mode, 0))
            navigation.setCurrentRow(target)
            definition = navigation.item(target).data(QtCore.Qt.UserRole)
            if isinstance(definition, ModeDefinition):
                self._show_definition(definition)
        finally:
            self._navigation_guard = False

    # ------------------------------------------------------------- promotion

    def prepare_promotion(self) -> None:
        destination = self.promotion_destination.currentData()
        paths = [path.as_posix() for path in self.promotion_panel.selected_paths()]
        if not destination or not paths:
            self._error(
                "Promotion needs input",
                "Choose a destination and at least one note.",
            )
            return
        try:
            plan = self.promotions.prepare(paths, str(destination))
            preview = self.promotions.preview(plan.id)
            self._promotion_id = plan.id
            self.promotion_panel.show_prepared(self.promotions.read(plan.id), preview)
            self.statusBar().showMessage(
                f"Prepared exact preview {plan.id}",
                5000,
            )
        except Exception as exc:
            self._error("Could not prepare promotion", exc)

    def recover_promotion(self) -> None:
        try:
            plans = [plan for plan in self.promotions.plans() if plan.state.recoverable]
            if not plans:
                self._refresh_recoverable_promotions()
                return
            labels = [f"{plan.id} | {plan.destination.repository} | {plan.state}" for plan in plans]
            choice, accepted = QtWidgets.QInputDialog.getItem(
                self, "Resume publication", "Saved incomplete publication:", labels, 0, False
            )
            if not accepted:
                return
            plan = plans[labels.index(choice)]
            preview = self.promotions.reviewed_preview(plan.id)
            self._promotion_id = plan.id
            self.promotion_panel.show_prepared(plan, preview)
        except Exception as exc:
            self._error("Could not reopen publication", exc)

    def submit_promotion(self) -> None:
        if not self._promotion_id:
            return
        try:
            prepared = self.promotions.read(self._promotion_id)
        except Exception as exc:
            self._error("Could not read prepared promotion", exc)
            return
        branch = prepared.preview_base_branch or prepared.destination.base_branch or "repository default"
        folder = prepared.destination.directory or "repository root (explicit)"
        targets = "\n".join(
            f"• {item.target_path.as_posix()}" for item in prepared.files
        )
        if prepared.destination.catalog_path:
            targets += f"\n• {prepared.destination.catalog_path} (generated catalog)"
        recovery = prepared.state.recoverable
        title = "Resume draft pull request" if recovery else "Create draft pull request"
        introduction = (
            f"Resume the exact saved publication?\nBranch: {prepared.branch}\n"
            f"Commit: {prepared.publication_commit}\n\n"
            if recovery else "Create a draft pull request from the exact preview shown here?\n\n"
        )
        answer = QtWidgets.QMessageBox.warning(
            self,
            title,
            introduction + f"Repository: {prepared.destination.repository}\n"
            f"Base branch: {branch}\n"
            f"Exact folder: {folder}\n"
            f"Target files:\n{targets}",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.Cancel,
            QtWidgets.QMessageBox.Cancel,
        )
        if answer != QtWidgets.QMessageBox.Yes or self._promotion_id != prepared.id:
            return
        try:
            plan = self.promotions.submit(prepared.id, confirmed=True)
            self.submit_promotion_button.setEnabled(False)
            self.promotion_panel.preview_state.setText(
                f"Draft pull request created: {plan.pull_request_url}"
            )
            self.statusBar().showMessage(
                f"Created {plan.pull_request_url}",
                8000,
            )
            self._refresh_recoverable_promotions()
        except Exception as exc:
            self._refresh_recoverable_promotions()
            try:
                saved = self.promotions.read(prepared.id)
                if saved.state.recoverable:
                    self.promotion_panel.show_prepared(saved, self.promotions.reviewed_preview(saved.id))
            except Exception:
                # Preserve the original submission error if the recovery record cannot be read.
                pass
            self._error("Could not submit promotion", exc)

    # -------------------------------------------------------------- external

    def open_file(self) -> None:
        relative = self.selected_note_path()
        if relative:
            QtGui.QDesktopServices.openUrl(
                QtCore.QUrl.fromLocalFile(str(self.repository.root / relative))
            )

    def open_folder(self) -> None:
        relative = self.selected_note_path()
        folder = (
            (self.repository.root / relative).parent
            if relative
            else self.repository.root
        )
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder)))

    def show_about(self) -> None:
        AboutDialog(QtCore.qVersion(), self).exec()

    # ------------------------------------------------------------ persistence

    def _restore_layout_state(self) -> None:
        geometry = self.settings_store.value(f"{self._STATE_PREFIX}/geometry")
        if isinstance(geometry, QtCore.QByteArray):
            self.restoreGeometry(geometry)
        raw_sizes = self.settings_store.value(f"{self._STATE_PREFIX}/splitterSizes")
        if isinstance(raw_sizes, (list, tuple)) and len(raw_sizes) == 3:
            try:
                sizes = [max(0, int(value)) for value in raw_sizes]
            except (TypeError, ValueError):
                sizes = []
            if sizes and sizes[1] >= self.editor.minimumWidth():
                self.workspace_splitter.setSizes(sizes)
        raw_library_sizes = self.settings_store.value(
            f"{self._STATE_PREFIX}/librarySplitterSizes"
        )
        if isinstance(raw_library_sizes, (list, tuple)) and len(raw_library_sizes) == 2:
            try:
                library_sizes = [max(1, int(value)) for value in raw_library_sizes]
            except (TypeError, ValueError):
                library_sizes = []
            if library_sizes:
                self.library_panel.library_splitter.setSizes(library_sizes)
        defaults = {"library": True, "inspector": False}
        for identity, default in defaults.items():
            raw = self.settings_store.value(
                f"{self._STATE_PREFIX}/{identity}Visible",
                default,
            )
            visible = raw if isinstance(raw, bool) else str(raw).casefold() == "true"
            self.set_supporting_panel_visible(identity, visible)

    def _save_layout_state(self) -> None:
        self.settings_store.setValue(
            f"{self._STATE_PREFIX}/geometry",
            self.saveGeometry(),
        )
        self.settings_store.setValue(
            f"{self._STATE_PREFIX}/splitterSizes",
            self.workspace_splitter.sizes(),
        )
        self.settings_store.setValue(
            f"{self._STATE_PREFIX}/librarySplitterSizes",
            self.library_panel.library_splitter.sizes(),
        )
        for identity in ("library", "inspector"):
            index, panel, _preferred = self._supporting_panel(identity)
            self.settings_store.setValue(
                f"{self._STATE_PREFIX}/{identity}Visible",
                not panel.isHidden() and self.workspace_splitter.sizes()[index] > 0,
            )
        self.settings_store.remove(f"{self._STATE_PREFIX}/view")
        self.settings_store.sync()

    def event(self, event) -> bool:
        if (
            event.type() == QtCore.QEvent.WindowActivate
            and hasattr(self, "notes_tree")
            and not self._editor_dirty
        ):
            QtCore.QTimer.singleShot(0, self.refresh)
        return super().event(event)

    def closeEvent(self, event) -> None:
        if self._confirm_pending_changes():
            self._save_layout_state()
            event.accept()
        else:
            event.ignore()
