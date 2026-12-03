from __future__ import annotations

import os
from pathlib import Path

import pytest


pytestmark = pytest.mark.gui

pytest.importorskip("pytestqt")
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from simple_scratchpad import CreateNoteRequest, ScratchpadRepository
from simple_scratchpad.desktop_design import (
    ACTION_CONTROL_HEIGHT,
    MIDNIGHT,
    PAPER,
    apply_desktop_theme,
    generate_stylesheet,
    palette_for_theme,
)
from simple_scratchpad.gui import MainWindow
from simple_scratchpad.models import GitHubDestination, PromotionFile, PromotionPlan
from simple_scratchpad.qt_dialogs import CaptureDialog, SettingsDialog
from simple_scratchpad.qt_help import HelpPage


def _native_region_probe(window: QtWidgets.QMainWindow) -> tuple[bool, ...]:
    """Return the structural facts required by the desktop layout."""

    shell = window.centralWidget()
    splitter = window.findChild(QtWidgets.QSplitter, "workspaceSplitter")
    children = (
        [splitter.widget(index).objectName() for index in range(splitter.count())]
        if splitter is not None
        else []
    )
    return (
        shell is not None and shell.objectName() == "workspaceShell",
        splitter is not None and splitter.orientation() == QtCore.Qt.Horizontal,
        children == ["libraryPanel", "documentCenter", "inspectorPanel"],
        not window.findChildren(QtWidgets.QDockWidget),
        splitter is not None and not splitter.widget(2).isVisible(),
    )


def _toolbar_diagnostics(
    toolbar: QtWidgets.QToolBar, buttons: list[QtWidgets.QToolButton]
) -> dict[str, object]:
    """Keep hosted font and geometry failures actionable."""

    font = toolbar.font()
    search = toolbar.findChild(QtWidgets.QLineEdit, "toolbarSearchField")
    return {
        "font": {
            "family": font.family(),
            "pixel_size": font.pixelSize(),
            "point_size": font.pointSizeF(),
        },
        "font_family_count": len(QtGui.QFontDatabase.families()),
        "toolbar_width": toolbar.width(),
        "content_right": toolbar.contentsRect().right(),
        "search_width": search.width() if search is not None else None,
        "buttons": [
            {
                "text": button.text(),
                "text_width": button.fontMetrics().horizontalAdvance(button.text()),
                "hint_width": button.sizeHint().width(),
                "geometry": button.geometry().getRect(),
                "visible": button.isVisible(),
            }
            for button in buttons
        ],
    }


@pytest.mark.gui
def test_native_region_probe_accepts_a_valid_qt_control(qtbot) -> None:
    """The probe recognizes the expected note-app splitter structure."""

    window = QtWidgets.QMainWindow()
    qtbot.addWidget(window)
    shell = QtWidgets.QWidget(objectName="workspaceShell")
    layout = QtWidgets.QVBoxLayout(shell)
    splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal, objectName="workspaceSplitter")
    for name in ("libraryPanel", "documentCenter", "inspectorPanel"):
        splitter.addWidget(QtWidgets.QWidget(objectName=name))
    splitter.widget(2).hide()
    layout.addWidget(splitter)
    window.setCentralWidget(shell)
    assert _native_region_probe(window) == (True, True, True, True, True)


@pytest.mark.gui
def test_scratchpad_rejects_the_dock_heavy_editor_screenshot_layout(qtbot, tmp_path) -> None:
    """The note is the default dominant surface, not one equal pane."""

    workspace = tmp_path / "desktop-contract"
    workspace.mkdir()
    repository = ScratchpadRepository(workspace)
    repository.initialize("Desktop contract")
    repository.create(CreateNoteRequest("ideas", "Readable editor", "A full-height writing surface."))
    window = MainWindow(repository)
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window.show()
    qtbot.waitExposed(window)

    assert _native_region_probe(window) == (True, True, True, True, True)
    assert window.editor.minimumWidth() >= 560
    assert window.editor.minimumHeight() >= 400
    assert window.editor.height() >= 400
    assert window.editor_panel.width() / window.width() >= 0.70
    assert window.library_panel.isAncestorOf(window.notes_tree)
    assert window.library_panel.workspace_name.width() >= window.library_panel.workspace_name.sizeHint().width()

    window.resize(1040, 680)
    QtWidgets.QApplication.processEvents()
    toolbar = window.findChild(QtWidgets.QToolBar, "primaryToolbar")
    assert toolbar is not None
    assert toolbar.isAncestorOf(window.search)
    assert window.search.objectName() == "toolbarSearchField"
    toolbar_buttons = [
        button
        for button in toolbar.findChildren(QtWidgets.QToolButton)
        if button.defaultAction() is not None
        and button.defaultAction().objectName().endswith("Action")
    ]
    toolbar_action_names = {
        button.defaultAction().objectName() for button in toolbar_buttons
    }
    assert {
        "newAction",
        "saveAction",
        "revertAction",
        "moveAction",
        "attachAction",
        "trashAction",
        "refreshAction",
        "openFileAction",
        "openFolderAction",
        "settingsAction",
        "reindexAction",
        "doctorAction",
        "helpAction",
        "githubViewAction",
        "toggleLibraryAction",
    } <= toolbar_action_names
    assert "findAction" not in toolbar_action_names
    assert toolbar.toolButtonStyle() == QtCore.Qt.ToolButtonIconOnly
    assert all(
        not button.defaultAction().icon().isNull()
        and bool(button.toolTip())
        and bool(button.accessibleName())
        for button in toolbar_buttons
    )
    assert toolbar.findChild(QtWidgets.QToolButton, "moreActionsButton") is None
    assert all(button.menu() is None for button in toolbar_buttons)
    assert toolbar.height() <= 44
    extension = toolbar.findChild(QtWidgets.QToolButton, "qt_toolbar_ext_button")
    diagnostics = _toolbar_diagnostics(toolbar, toolbar_buttons)
    assert extension is None or not extension.isVisible(), diagnostics
    assert all(
        button.isVisible() and button.geometry().right() <= toolbar.contentsRect().right()
        for button in toolbar_buttons
    ), diagnostics


@pytest.mark.gui
def test_toolbar_remains_complete_with_wider_platform_font_metrics(
    qtbot, qapp, tmp_path
) -> None:
    """Compact chrome absorbs modest host font-metric differences at 1040px."""

    baseline_font = qapp.font()
    wider_font = QtGui.QFont(baseline_font)
    wider_font.setLetterSpacing(QtGui.QFont.PercentageSpacing, 110)
    qapp.setFont(wider_font)
    try:
        workspace = tmp_path / "toolbar-font-control"
        workspace.mkdir()
        repository = ScratchpadRepository(workspace)
        repository.initialize("Toolbar font control")
        repository.create(CreateNoteRequest("ideas", "Readable editor", "Body"))
        window = MainWindow(repository)
        qtbot.addWidget(window)
        window.resize(1040, 680)
        window.show()
        qtbot.waitExposed(window)

        toolbar = window.findChild(QtWidgets.QToolBar, "primaryToolbar")
        assert toolbar is not None
        extension = toolbar.findChild(QtWidgets.QToolButton, "qt_toolbar_ext_button")
        buttons = [
            button
            for button in toolbar.findChildren(QtWidgets.QToolButton)
            if button.defaultAction() is not None
            and button.defaultAction().objectName().endswith("Action")
        ]
        diagnostics = _toolbar_diagnostics(toolbar, buttons)
        assert extension is None or not extension.isVisible(), diagnostics
        assert len(buttons) == 15
        assert all(
            button.iconSize().width() + 8 <= button.sizeHint().width() <= 48
            for button in buttons
        ), diagnostics
        assert all(not button.icon().isNull() and button.toolTip() for button in buttons)
        assert all(
            button.isVisible()
            and button.geometry().right() <= toolbar.contentsRect().right()
            for button in buttons
        ), diagnostics
    finally:
        qapp.setFont(baseline_font)


@pytest.mark.gui
@pytest.mark.parametrize("preference,theme", [("light", PAPER), ("dark", MIDNIGHT)])
def test_document_boundaries_and_popup_surfaces_remain_visible_at_rest(
    qtbot, qapp, tmp_path, preference, theme
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Visible surfaces")
    repository.projection_manager.config.set("appearance.theme", f'"{preference}"')
    repository.create(CreateNoteRequest("ideas", "Bounded note", "Readable"))
    window = MainWindow(repository)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    assert window.title_field.property("surfaceBoundary") == "persistent"
    assert window.note_tabs.property("surfaceBoundary") == "persistent"
    stylesheet = qapp.styleSheet()
    assert 'QLineEdit#artifactTitleField[surfaceBoundary="persistent"]' in stylesheet
    assert 'QTabWidget#noteTabs[surfaceBoundary="persistent"]::pane' in stylesheet
    assert f"border: 1px solid {theme.border_strong};" in stylesheet
    assert f"background-color: {theme.surface};" in stylesheet


@pytest.mark.gui
def test_buttons_and_badges_share_the_compact_desktop_control_rhythm(
    qtbot, tmp_path
) -> None:
    """Primary emphasis comes from color and weight, not oversized geometry."""

    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Compact controls")
    repository.create(CreateNoteRequest("ideas", "Bounded controls", "Readable"))
    window = MainWindow(repository)
    capture = CaptureDialog(categories=("ideas",))
    qtbot.addWidget(window)
    qtbot.addWidget(capture)
    window.show()
    capture.show()
    qtbot.waitExposed(window)
    qtbot.waitExposed(capture)

    toolbar = window.findChild(QtWidgets.QToolBar, "primaryToolbar")
    toolbar_new = next(
        button
        for button in toolbar.findChildren(QtWidgets.QToolButton)
        if button.defaultAction() is not None
        and button.defaultAction().objectName() == "newAction"
    )
    dialog_buttons = capture.findChild(QtWidgets.QDialogButtonBox).buttons()
    compact_controls = [
        toolbar_new,
        window.editor_panel.revert_button,
        window.editor_panel.save_button,
        window.editor_panel.kind_badge,
        *dialog_buttons,
    ]

    assert {widget.height() for widget in compact_controls} == {
        ACTION_CONTROL_HEIGHT + 2
    }
    assert window.editor_panel.save_button.property("role") == "primary"
    assert window.editor_panel.revert_button.property("role") is None


@pytest.mark.parametrize("theme", [PAPER, MIDNIGHT])
def test_primary_disabled_state_and_note_badge_share_theme_tokens(theme) -> None:
    stylesheet = generate_stylesheet(theme)
    disabled_start = stylesheet.index('QPushButton[role="primary"]:disabled')
    disabled_block = stylesheet[disabled_start : stylesheet.index("}", disabled_start)]
    assert f"background: {theme.surface_raised};" in disabled_block
    assert f"border-color: {theme.border};" in disabled_block
    assert f"color: {theme.text_muted};" in disabled_block

    badge_start = stylesheet.index("QLabel#kindBadge {")
    badge_block = stylesheet[badge_start : stylesheet.index("}", badge_start)]
    assert f"background: {theme.accent};" in badge_block
    assert f"border-color: {theme.accent};" in badge_block
    assert f"color: {theme.text_inverse};" in badge_block


@pytest.mark.gui
@pytest.mark.parametrize("preference,theme", [("light", PAPER), ("dark", MIDNIGHT)])
def test_settings_tabs_and_tables_use_explicit_theme_surfaces(
    qtbot, qapp, tmp_path, preference, theme
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Settings surfaces")
    repository.projection_manager.config.set("appearance.theme", f'"{preference}"')
    apply_desktop_theme(qapp, preference, 1.0)
    dialog = SettingsDialog(repository.projection_manager.config)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitExposed(dialog)

    assert dialog.tabs.objectName() == "settingsTabs"
    assert dialog.tabs.tabBar().objectName() == "settingsTabBar"
    for table in (dialog.shortcuts, dialog.destinations, dialog.projections):
        assert table.verticalHeader().isHidden()
        assert not table.showGrid()
        assert table.currentItem() is None

    stylesheet = qapp.styleSheet()
    tab_start = stylesheet.index("QTabBar#settingsTabBar::tab,")
    tab_block = stylesheet[tab_start : stylesheet.index("}", tab_start)]
    assert "background: transparent;" in tab_block
    assert "border-bottom: 2px solid transparent;" in tab_block
    assert f"color: {theme.text_secondary};" in tab_block
    selected_start = stylesheet.index("QTabBar#settingsTabBar::tab:selected,")
    selected_block = stylesheet[
        selected_start : stylesheet.index("}", selected_start)
    ]
    assert f"border-bottom-color: {theme.accent};" in selected_block
    assert f"color: {theme.text};" in selected_block


@pytest.mark.gui
def test_settings_use_one_flat_row_of_task_pages_not_nested_tabs(
    qtbot, tmp_path
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Task settings")
    dialog = SettingsDialog(repository.projection_manager.config)
    qtbot.addWidget(dialog)

    assert [
        dialog.tabs.tabText(index)
        for index in range(dialog.tabs.count())
    ] == ["Appearance", "Workspace", "Shortcuts", "GitHub", "Catalogs", "Advanced TOML"]
    assert dialog.tabs.widget(0).isAncestorOf(dialog.theme)
    assert dialog.tabs.widget(1).isAncestorOf(dialog.categories)
    assert dialog.tabs.widget(2).isAncestorOf(dialog.shortcuts)
    assert dialog.tabs.widget(3).isAncestorOf(dialog.destinations)
    assert dialog.tabs.widget(4).isAncestorOf(dialog.projections)
    assert dialog.tabs.widget(5).isAncestorOf(dialog.raw_editor)
    assert not hasattr(dialog, "guided_sections")

    dialog.focus_github_destinations()
    assert dialog.tabs.currentIndex() == 3


@pytest.mark.gui
def test_editor_text_scale_does_not_resize_the_desktop_chrome(
    qtbot, qapp, tmp_path
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Independent type scale")
    repository.projection_manager.config.set("appearance.font_scale", "2.0")
    window = MainWindow(repository)
    qtbot.addWidget(window)

    stylesheet = qapp.styleSheet()
    widget_start = stylesheet.index("QWidget {")
    widget_block = stylesheet[widget_start : stylesheet.index("}", widget_start)]
    editor_start = stylesheet.index("QPlainTextEdit#markdownEditor,")
    editor_block = stylesheet[editor_start : stylesheet.index("}", editor_start)]

    assert "font-size: 16px;" in widget_block
    assert "font-size: 32px;" in editor_block
    assert window.commands.interface_scale == 1.0

    dialog = SettingsDialog(repository.projection_manager.config)
    qtbot.addWidget(dialog)
    assert dialog.font_scale.value() == 2.0
    assert dialog.interface_scale.value() == 1.0


@pytest.mark.gui
def test_github_workflow_uses_quiet_gutter_and_compact_prepare_action(
    qtbot, qapp, tmp_path
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Compact GitHub")
    repository.create(CreateNoteRequest("ideas", "Send me", "Body"))
    window = MainWindow(repository)
    qtbot.addWidget(window)
    panel = window.promotion_panel
    panel.set_destinations(
        (GitHubDestination("docs", "octocat/notes", "docs", "main"),)
    )

    assert panel.workflow_splitter.handleWidth() >= 16
    assert panel.prepare_button.text() == "Prepare exact changes"
    assert (
        panel.prepare_button.sizePolicy().horizontalPolicy()
        == QtWidgets.QSizePolicy.Policy.Maximum
    )
    assert panel.prepare_button.maximumWidth() <= 280
    splitter_start = qapp.styleSheet().index(
        "QSplitter#promotionWorkflowSplitter::handle"
    )
    splitter_block = qapp.styleSheet()[
        splitter_start : qapp.styleSheet().index("}", splitter_start)
    ]
    assert "background: transparent;" in splitter_block


@pytest.mark.gui
def test_getting_started_restores_the_library_as_its_visible_return_path(
    qtbot, tmp_path
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Return path")
    repository.create(CreateNoteRequest("ideas", "Return here", "Readable"))
    window = MainWindow(repository)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    window.set_supporting_panel_visible("library", False)
    window.show_help()

    assert window.tabs.currentWidget() is window.help_page
    assert window.library_panel.isVisibleTo(window)
    assert window.mode_filter.currentItem().text() == "Getting Started"
    assert window.help_page.findChild(QtWidgets.QPushButton, "helpBackButton") is None

    all_notes = window.mode_filter.item(0)
    window.mode_filter.setCurrentItem(all_notes)

    assert window.tabs.currentWidget() is window.editor_panel
    assert window.library_panel.isVisibleTo(window)


@pytest.mark.gui
def test_collapsed_library_has_a_direct_toolbar_restore_path(qtbot, tmp_path) -> None:
    """A zero-width splitter pane must not strand navigation off-screen."""

    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Recoverable library")
    repository.create(CreateNoteRequest("ideas", "Bring it back", "Readable"))
    window = MainWindow(repository)
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window.show()
    qtbot.waitExposed(window)

    window.workspace_splitter.moveSplitter(0, 1)
    QtWidgets.QApplication.processEvents()

    toolbar_button = window.findChild(
        QtWidgets.QToolButton,
        "toolbarToggleLibraryButton",
    )
    assert toolbar_button is not None
    assert not window.toggle_library_action.isChecked()
    assert window.workspace_splitter.sizes()[0] == 0

    qtbot.mouseClick(toolbar_button, QtCore.Qt.LeftButton)
    QtWidgets.QApplication.processEvents()

    assert window.toggle_library_action.isChecked()
    assert window.library_panel.isVisibleTo(window)
    assert window.workspace_splitter.sizes()[0] >= window.library_panel.minimumWidth()


@pytest.mark.gui
def test_toolbar_search_and_unified_library_reject_the_redundant_notes_column(
    qtbot, tmp_path
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Unified library")
    first = repository.create(
        CreateNoteRequest("ideas", "One place", "Searchable content")
    )
    repository.create(
        CreateNoteRequest("research", "Second place", "Searchable content")
    )
    window = MainWindow(repository)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    assert window.library_panel.isAncestorOf(window.mode_filter)
    assert window.library_panel.isAncestorOf(window.notes_tree)
    assert not window.findChildren(QtWidgets.QWidget, "collectionPanel")
    toolbar = window.findChild(QtWidgets.QToolBar, "primaryToolbar")
    assert toolbar is not None and toolbar.isAncestorOf(window.search)
    window.search.setText("Searchable")
    assert window.notes_tree.topLevelItemCount() == 2
    assert not window.notes_tree.rootIsDecorated()
    match = window.notes_tree.topLevelItem(0)
    window.notes_tree.setCurrentItem(match)
    assert window.selected_note_path() == first.path
    assert window.editor_panel.surface.currentIndex() == 1


@pytest.mark.gui
def test_toolbar_actions_work_across_views_and_state_their_note_context(
    qtbot, tmp_path
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Toolbar behavior")
    repository.create(CreateNoteRequest("ideas", "Find from GitHub", "Needle"))
    window = MainWindow(repository)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    toolbar = window.findChild(QtWidgets.QToolBar, "primaryToolbar")
    buttons = {
        button.defaultAction().objectName(): button
        for button in toolbar.findChildren(QtWidgets.QToolButton)
        if button.defaultAction() is not None
        and button.defaultAction().objectName().endswith("Action")
    }

    window.activate_view("promotions")
    assert window.tabs.currentWidget() is window.promotion_panel
    window.activate_view("help")
    qtbot.mouseClick(buttons["githubViewAction"], QtCore.Qt.LeftButton)
    assert window.tabs.currentWidget() is window.promotion_panel
    for name in (
        "saveAction",
        "revertAction",
        "moveAction",
        "attachAction",
        "trashAction",
        "openFileAction",
    ):
        assert not buttons[name].isEnabled()
    assert buttons["trashAction"].text() == "Trash"
    assert buttons["trashAction"].defaultAction().text() == "Move to Trash…"

    help_spy = QtTest.QSignalSpy(window.help_action.triggered)
    qtbot.mouseClick(buttons["helpAction"], QtCore.Qt.LeftButton)
    assert help_spy.count() == 1
    assert window.tabs.currentWidget() is window.help_page

    window.activate_view("promotions")
    window.search.setFocus()
    qtbot.keyClicks(window.search, "Needle")
    assert window.tabs.currentWidget() is window.editor_panel
    assert window.mode_filter.currentItem().text() == "All files"
    assert window.notes_tree.topLevelItemCount() == 1
    assert not window.notes_tree.rootIsDecorated()


@pytest.mark.gui
def test_saving_a_github_destination_opens_the_send_workflow(
    qtbot, tmp_path, monkeypatch
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Destination handoff")
    repository.projection_manager.config.add_destination(
        GitHubDestination("course", "owner/course", "docs/notes", "main")
    )
    window = MainWindow(repository)
    qtbot.addWidget(window)

    class AcceptedSettings:
        def __init__(self, *_args, **_kwargs):
            pass

        @staticmethod
        def exec():
            return QtWidgets.QDialog.Accepted

        @staticmethod
        def save():
            return None

        @staticmethod
        def preferred_destination_name():
            return "course"

    monkeypatch.setattr(
        "simple_scratchpad.qt_workbench.SettingsDialog", AcceptedSettings
    )

    window.settings()

    assert window.tabs.currentWidget() is window.promotion_panel
    assert window.promotion_destination.currentData() == "course"


@pytest.mark.gui
def test_dirty_state_is_named_in_footer_without_mutating_the_write_tab(
    qtbot, tmp_path
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Named dirty state")
    repository.create(CreateNoteRequest("ideas", "Visible state", "Body"))
    window = MainWindow(repository)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    window.editor.appendPlainText("Changed")

    assert window.editor_state.text() == "Unsaved changes"
    assert window.note_tabs.tabText(0) == "Write"
    window.revert_current()


@pytest.mark.gui
def test_library_views_and_files_use_a_persisted_vertical_splitter(
    qtbot, tmp_path
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Adjustable Library")
    for index in range(8):
        repository.create(
            CreateNoteRequest("ideas", f"Note {index}", f"Body {index}")
        )
    settings = QtCore.QSettings(
        str(tmp_path / "desktop-test.ini"), QtCore.QSettings.IniFormat
    )
    window = MainWindow(repository, settings=settings)
    qtbot.addWidget(window)
    window.resize(1040, 680)
    window.show()
    qtbot.waitExposed(window)

    splitter = window.library_panel.findChild(
        QtWidgets.QSplitter, "librarySplitter"
    )
    assert splitter is not None
    assert splitter.orientation() == QtCore.Qt.Vertical
    assert [splitter.widget(index).objectName() for index in range(2)] == [
        "libraryViews",
        "noteCollection",
    ]
    assert splitter.handleWidth() >= 5

    splitter.setSizes([112, 520])
    QtWidgets.QApplication.processEvents()
    compact_sizes = splitter.sizes()
    assert compact_sizes[0] < compact_sizes[1]
    window._save_layout_state()

    restored = MainWindow(repository, settings=settings)
    qtbot.addWidget(restored)
    restored.resize(1040, 680)
    restored.show()
    qtbot.waitExposed(restored)
    restored_sizes = restored.library_panel.library_splitter.sizes()
    compact_ratio = compact_sizes[0] / sum(compact_sizes)
    restored_ratio = restored_sizes[0] / sum(restored_sizes)
    assert abs(restored_ratio - compact_ratio) <= 0.02


@pytest.mark.gui
def test_dark_theme_covers_help_capture_and_native_viewports(qtbot, qapp) -> None:
    """Dark text and light inherited surfaces are never mixed."""

    apply_desktop_theme(qapp, "dark")
    help_page = HelpPage()
    capture = CaptureDialog(categories=("ideas",))
    qtbot.addWidget(help_page)
    qtbot.addWidget(capture)
    help_page.show()
    capture.show()
    qtbot.waitExposed(capture)

    window_color = capture.palette().color(QtGui.QPalette.Window)
    text_color = capture.palette().color(QtGui.QPalette.WindowText)
    assert window_color.name().lower() == MIDNIGHT.background
    assert text_color.name().lower() == MIDNIGHT.text
    for viewport in [
        widget.viewport()
        for widget in [*help_page.findChildren(QtWidgets.QAbstractScrollArea), *capture.findChildren(QtWidgets.QAbstractScrollArea)]
    ]:
        assert viewport.palette().color(QtGui.QPalette.Base).name().lower() in {
            MIDNIGHT.background,
            MIDNIGHT.surface,
            MIDNIGHT.editor,
            MIDNIGHT.code_surface,
        }
        assert viewport.palette().color(QtGui.QPalette.Text).name().lower() == MIDNIGHT.text

    apply_desktop_theme(qapp, "light")
    assert capture.palette().color(QtGui.QPalette.Window).name().lower() == PAPER.background
    assert capture.palette().color(QtGui.QPalette.WindowText).name().lower() == PAPER.text


@pytest.mark.gui
def test_document_tabs_do_not_paint_a_native_light_base_across_dark_editor(
    qtbot, qapp, tmp_path
) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Dark editor")
    repository.projection_manager.config.set("appearance.theme", "dark")
    repository.create(CreateNoteRequest("ideas", "Dark note", "Readable"))
    window = MainWindow(repository)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    assert not window.note_tabs.tabBar().drawBase()
    assert window.note_tabs.palette().color(QtGui.QPalette.Base).name().lower() == MIDNIGHT.editor
    assert window.editor.viewport().palette().color(QtGui.QPalette.Base).name().lower() == MIDNIGHT.editor


@pytest.mark.gui
def test_github_view_explains_empty_and_multiple_destination_states(qtbot, tmp_path) -> None:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("GitHub workflow")
    first = repository.create(CreateNoteRequest("ideas", "First note", "One"))
    repository.create(CreateNoteRequest("research", "Second note", "Two"))
    window = MainWindow(repository)
    qtbot.addWidget(window)

    assert window.promotion_panel.empty_state.isVisibleTo(window.promotion_panel)
    assert window.promotion_panel.manage_destinations_button.text() == "Manage destinations…"
    assert not window.promotion_panel.prepare_button.isEnabled()

    repository.projection_manager.config.add_destination(
        GitHubDestination("course", "owner/course", "docs/notes", "main")
    )
    window.refresh_destinations()

    assert window.promotion_destination.count() == 1
    assert window.promotion_panel.single_destination_summary.text() == (
        "course — owner/course/docs/notes"
    )
    assert window.promotion_panel.single_destination_summary.isVisibleTo(
        window.promotion_panel
    )
    assert not window.promotion_destination.isVisibleTo(window.promotion_panel)

    repository.projection_manager.config.add_destination(
        GitHubDestination("work", "company/product", "decisions", "develop")
    )
    window.refresh_destinations()

    assert window.promotion_destination.count() == 2
    assert window.promotion_destination.itemText(0) == (
        "course — owner/course/docs/notes"
    )
    assert window.promotion_destination.itemText(1) == (
        "work — company/product/decisions"
    )
    assert window.promotion_panel.destination_details.text() == (
        "Repository: owner/course\n"
        "Exact folder: docs/notes\n"
        "Base branch: main"
    )
    window.promotion_destination.setCurrentIndex(1)
    assert window.promotion_panel.destination_details.text() == (
        "Repository: company/product\n"
        "Exact folder: decisions\n"
        "Base branch: develop"
    )
    assert window.promotion_panel.workflow_splitter.orientation() == QtCore.Qt.Horizontal
    assert window.promotion_panel.preview_label.text() == "Exact changes"
    assert window.promotion_panel.findChildren(QtWidgets.QGroupBox) == []
    assert window.promotion_panel.layout().spacing() >= 16
    assert isinstance(window.promotion_panel.note_selector, QtWidgets.QListWidget)
    assert window.promotion_panel.note_selector.count() == 2
    assert (
        window.promotion_panel.note_selector.selectionMode()
        == QtWidgets.QAbstractItemView.NoSelection
    )
    assert (
        window.promotion_panel.note_selector.horizontalScrollBarPolicy()
        == QtCore.Qt.ScrollBarAlwaysOff
    )
    first_row = window.promotion_panel.note_selector.item(0).text().splitlines()
    assert len(first_row) == 2
    assert first_row[1].endswith(".md")
    assert all(
        window.promotion_panel.note_selector.item(row).flags()
        & QtCore.Qt.ItemIsUserCheckable
        for row in range(window.promotion_panel.note_selector.count())
    )
    assert not hasattr(window.promotion_panel, "use_selected_button")
    setup_scroll = window.promotion_panel.findChild(
        QtWidgets.QScrollArea, "promotionSetupScroll"
    )
    assert setup_scroll is not None
    assert setup_scroll.frameShape() == QtWidgets.QFrame.NoFrame
    assert window.promotion_panel.findChild(QtWidgets.QPlainTextEdit, "promotionPaths") is None
    window.promotion_panel.check_note(first.path)
    assert window.promotion_panel.selected_paths() == (first.path,)

    second = Path("research/second-note.md")
    window.promotion_panel.check_note(second)
    window.promotion_panel.check_note(second)
    assert window.promotion_panel.selected_paths() == (second,)
    prepared = PromotionPlan(
        "preview-id",
        GitHubDestination("course", "owner/course", "docs/notes", "main"),
        "source-sha",
        (
            PromotionFile(
                first.path,
                Path("docs/notes/first-note.md"),
                "file-sha",
            ),
        ),
        "2026-08-15T00:00:00Z",
    )
    window.promotion_panel.show_prepared(prepared, "+++ b/docs/notes/first-note.md\n")
    assert "owner/course" in window.promotion_panel.preview_state.text()
    assert "Exact folder: docs/notes" in window.promotion_panel.preview_state.text()
    assert "docs/notes/first-note.md" in window.promotion_panel.preview_state.text()


@pytest.mark.parametrize("interface_scale", [1.0, 1.5])
@pytest.mark.parametrize("window_width", [1040, 1440])
def test_welcome_text_is_fully_visible_at_current_font_and_width(
    qtbot, qapp, tmp_path, interface_scale, window_width
):
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Empty welcome layout")
    repository.projection_manager.config.set("appearance.interface_scale", str(interface_scale))
    window = MainWindow(repository)
    qtbot.addWidget(window)
    window.resize(window_width, 680)
    window.show()
    qtbot.waitExposed(window)

    def assert_full_text(label):
        assert label.isVisible()
        assert label.width() > 0
        # Check the rendered font's wrapped text independently of the widget size hint.
        rect = label.contentsRect()
        flags = QtCore.Qt.TextFlag.TextWordWrap.value | QtCore.Qt.AlignmentFlag.AlignLeft.value
        needed = label.fontMetrics().boundingRect(
            QtCore.QRect(0, 0, rect.width(), 10000), flags, label.text()
        ).height()
        assert rect.height() >= needed, (
            label.text(), rect.getRect(), needed, label.font().pixelSize()
        )

    for no_results in (False, True, False):
        window.editor_panel.show_welcome(no_results=no_results)
        qtbot.waitUntil(lambda: window.editor_panel.empty_message.isVisible())
        qapp.processEvents()
        qtbot.waitUntil(lambda: all(
            label.height() >= label.heightForWidth(label.width())
            for label in (window.editor_panel.empty_title, window.editor_panel.empty_message)
        ))
        assert_full_text(window.editor_panel.empty_title)
        assert_full_text(window.editor_panel.empty_message)


@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_long_workspace_name_is_elided_without_clipping_local_status(qtbot, qapp, tmp_path, scale):
    workspace = tmp_path / ("simple-scratchpad-" + "very-long-workspace-name-" * 3)
    workspace.mkdir()
    repo = ScratchpadRepository(workspace)
    repo.initialize("Sidebar")
    repo.projection_manager.config.set("appearance.interface_scale", str(scale))
    window = MainWindow(repo)
    qtbot.addWidget(window)
    window.resize(1040, 680)
    window.show()
    qtbot.waitExposed(window)
    qapp.processEvents()

    label = window.library_panel.workspace_name
    assert label.accessibleName() == workspace.name
    assert label.toolTip() == str(workspace)
    assert label.fontMetrics().horizontalAdvance(label.text()) <= label.contentsRect().width()
    assert label.text() != workspace.name
    status = window.library_panel.local_badge
    assert status.fontMetrics().horizontalAdvance(status.text()) <= status.contentsRect().width()
    assert status.geometry().bottom() < window.library_panel.library_splitter.geometry().top()


def test_workspace_controls_keep_mode_order_and_valid_default(qtbot, tmp_path):
    repo = ScratchpadRepository(tmp_path)
    repo.initialize("Workspace preferences")
    dialog = SettingsDialog(repo.projection_manager.config)
    qtbot.addWidget(dialog)
    assert dialog.default_mode.currentData() == "notes"
    dialog.mode_checks["notes"].setChecked(False)
    assert dialog.default_mode.findData("notes") == -1
    dialog.default_mode.setCurrentIndex(dialog.default_mode.findData("research"))
    dialog.save()
    config = repo.projection_manager.config.load()
    assert config.default_mode == "research"
    assert config.enabled_modes == ("tasks", "code", "research", "promotions")


def test_all_files_and_notes_are_distinct_filters(qtbot, tmp_path):
    from simple_scratchpad.application import ScratchpadApplication
    from simple_scratchpad.models import ArtifactDraft, ArtifactKind

    repo = ScratchpadRepository(tmp_path)
    repo.initialize("All files")
    app = ScratchpadApplication(repo)
    app.create(ArtifactDraft("ideas", "Ordinary note", "Body"))
    app.create(ArtifactDraft("tasks", "A task", "Body", kind=ArtifactKind.TASK))
    app.create(ArtifactDraft("research", "Research entry", "Body", kind=ArtifactKind.RESEARCH))
    window = MainWindow(repo)
    qtbot.addWidget(window)
    window.activate_view("all")
    assert window.mode_filter.currentItem().text() == "All files"
    assert len(window._visible_notes) == 3
    assert window.collection_panel.result_count.text() == "3 files"
    window.activate_view("notes")
    assert len(window._visible_notes) == 1
    assert window.collection_panel.result_count.text() == "1 note"


@pytest.mark.parametrize(
    "preference, expected, stale",
    [("dark", MIDNIGHT, PAPER), ("light", PAPER, MIDNIGHT)],
)
def test_toolbar_icons_use_resolved_theme_before_first_show_and_after_settings(
    qtbot, qapp, tmp_path, monkeypatch, preference, expected, stale
):
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Toolbar startup appearance")
    repository.projection_manager.config.set("appearance.theme", f'"{preference}"')
    # Reproduce a native window retaining the opposite palette during startup.
    # The rest of the UI still receives the real resolved application theme.
    stale_palette = palette_for_theme(stale)
    monkeypatch.setattr(MainWindow, "palette", lambda self: stale_palette)
    window = MainWindow(repository)
    qtbot.addWidget(window)

    def assert_icon_color(icon, mode, color):
        image = icon.pixmap(QtCore.QSize(72, 72), mode).toImage()
        expected_rgb = QtGui.QColor(color).rgb()
        for y in range(image.height()):
            for x in range(image.width()):
                pixel = image.pixelColor(x, y)
                if pixel.alpha() == 255:
                    assert pixel.rgb() == expected_rgb, (pixel.name(), color, mode)
                    return
        pytest.fail("Toolbar icon contains no opaque stroke pixels")

    def assert_toolbar(theme):
        assert window.theme == theme
        toolbar = window.findChild(QtWidgets.QToolBar, "primaryToolbar")
        buttons = [
            button for button in toolbar.findChildren(QtWidgets.QToolButton)
            if button.defaultAction() is not None
            and button.defaultAction().objectName().endswith("Action")
        ]
        expected_actions = {
            "newAction", "saveAction", "revertAction", "moveAction",
            "attachAction", "trashAction", "refreshAction", "openFileAction",
            "openFolderAction", "settingsAction", "reindexAction",
            "doctorAction", "helpAction", "githubViewAction", "toggleLibraryAction",
        }
        assert len(buttons) == len(expected_actions)
        assert {button.defaultAction().objectName() for button in buttons} == expected_actions
        for button in buttons:
            icon = button.icon()
            assert_icon_color(icon, QtGui.QIcon.Mode.Normal, theme.text)
            assert_icon_color(icon, QtGui.QIcon.Mode.Disabled, theme.text_muted)

    # No show, event flush, or theme toggle may be needed to get correct icons.
    assert_toolbar(expected)
    window.show()
    qtbot.waitExposed(window)
    assert_toolbar(expected)

    def switch_to(dialog, choice):
        dialog.theme.setCurrentText(choice)
        return QtWidgets.QDialog.Accepted

    opposite = "light" if preference == "dark" else "dark"
    monkeypatch.setattr(SettingsDialog, "exec", lambda dialog: switch_to(dialog, opposite))
    window.settings()
    assert_toolbar(stale)

    monkeypatch.setattr(SettingsDialog, "exec", lambda dialog: switch_to(dialog, preference))
    window.settings()
    assert_toolbar(expected)


def test_configured_default_view_wins_over_last_used_and_legacy_layout(qtbot, tmp_path):
    from simple_scratchpad.application import ScratchpadApplication
    from simple_scratchpad.models import ArtifactDraft, ArtifactKind

    repo = ScratchpadRepository(tmp_path)
    repo.initialize("Startup view")
    app = ScratchpadApplication(repo)
    app.create(ArtifactDraft("ideas", "Ordinary note", "Body"))
    app.create(ArtifactDraft("research", "Research entry", "Body", kind=ArtifactKind.RESEARCH))
    dialog = SettingsDialog(repo.projection_manager.config)
    qtbot.addWidget(dialog)
    dialog.default_mode.setCurrentIndex(dialog.default_mode.findData("research"))
    dialog.save()
    assert app.config.load().default_mode == "research"

    store = QtCore.QSettings(str(tmp_path / "desktop-test.ini"), QtCore.QSettings.IniFormat)
    # This is the conflicting state produced by earlier versions.
    store.setValue("desktop/v3/view", "notes")
    store.sync()
    first = MainWindow(repo, settings=store)
    qtbot.addWidget(first)
    assert first.library_panel.current_definition().id == "research"
    assert len(first._visible_notes) == 1
    assert first.tabs.currentWidget() is first.editor_panel
    first.activate_view("notes")
    assert first.library_panel.current_definition().id == "notes"
    first.close()
    assert not store.contains("desktop/v3/view")

    reopened = MainWindow(repo, settings=store)
    qtbot.addWidget(reopened)
    assert reopened.library_panel.current_definition().id == "research"
    assert len(reopened._visible_notes) == 1
    assert next(iter(reopened._visible_notes)).parts[0] == "research"
