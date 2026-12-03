from __future__ import annotations

import os
from pathlib import Path

import pytest

pytest.importorskip("pytestqt")
pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

from simple_scratchpad import CreateNoteRequest, ScratchpadRepository
from simple_scratchpad.github_api import (
    GitHubAccount,
    GitHubDirectory,
    GitHubRepository,
)
from simple_scratchpad.gui import (
    CaptureDialog,
    MainWindow,
    SettingsDialog,
    prepare_gui_repository,
    resolve_gui_root,
)
from simple_scratchpad.models import GitHubDestination, PromotionFile, PromotionPlan
from simple_scratchpad.qt_github import GitHubDestinationDialog


@pytest.mark.gui
def test_gui_capture_search_preview_move_trash_restore_and_maintenance(qtbot, tmp_path, monkeypatch):
    repo = ScratchpadRepository(tmp_path)
    repo.initialize("GUI")
    dialog = CaptureDialog()
    qtbot.addWidget(dialog)
    dialog.category.setCurrentText("research")
    dialog.title.setText("GUI Note")
    dialog.destination.setText("future-project")
    dialog.body.setPlainText("## Preview\n\nSearch needle")
    note = repo.create(dialog.request())

    window = MainWindow(repo)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    assert window.notes_tree.topLevelItemCount() == 1
    assert "Preview" in window.preview.toPlainText()
    edited_markdown = "# GUI Note Edited\n\n## Preview\n\nSearch needle"
    window.note_tabs.setCurrentIndex(1)
    window.editor.setPlainText(edited_markdown)
    assert window._editor_dirty is True
    assert window.save_current() is True
    assert (tmp_path / note.path).read_text(encoding="utf-8") == edited_markdown
    assert "GUI Note Edited" in window.preview.toPlainText()
    window.editor.appendPlainText("\nunsaved")
    window.revert_current()
    assert window.editor.toPlainText() == edited_markdown
    window.search.setText("needle")
    assert window.notes_tree.topLevelItemCount() == 1
    assert window.notes_tree.topLevelItem(0).data(0, QtCore.Qt.UserRole) == note.path.as_posix()

    monkeypatch.setattr(QtWidgets.QInputDialog, "getText", lambda *a, **k: ("ideas/gui-note.md", True))
    window.move_selected()
    assert (tmp_path / "ideas" / "gui-note.md").is_file()
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.Yes)
    window.trash_selected()
    assert window.trash_tree.topLevelItemCount() == 1
    window.tabs.setCurrentIndex(1)
    window.trash_tree.setCurrentItem(window.trash_tree.topLevelItem(0))
    window.restore_selected()
    assert (tmp_path / "ideas" / "gui-note.md").is_file()
    assert not [item for item in repo.doctor() if item.level == "error"]
    assert repo.reindex(check=True) is False


@pytest.mark.gui
def test_gui_empty_confirmation_and_external_open_calls(qtbot, tmp_path, monkeypatch):
    repo = ScratchpadRepository(tmp_path)
    repo.initialize()
    note = repo.create(CreateNoteRequest("ideas", "Open Me"))
    window = MainWindow(repo)
    qtbot.addWidget(window)
    opened = []
    monkeypatch.setattr(QtGui.QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    window.open_file()
    window.open_folder()
    assert opened == [
        QtCore.QUrl.fromLocalFile(str(tmp_path / note.path)),
        QtCore.QUrl.fromLocalFile(str((tmp_path / note.path).parent)),
    ]
    repo.trash_put(note.path)
    window.refresh()
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: QtWidgets.QMessageBox.Cancel)
    window.empty_trash()
    assert repo.trash_entries()
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: QtWidgets.QMessageBox.Yes)
    window.empty_trash()
    assert repo.trash_entries() == []


@pytest.mark.gui
def test_github_submission_confirmation_names_the_exact_repository_folder_and_files(
    qtbot, tmp_path, monkeypatch
):
    repo = ScratchpadRepository(tmp_path)
    repo.initialize("Exact GitHub confirmation")
    note = repo.create(CreateNoteRequest("ideas", "Confirm target", "Body"))
    window = MainWindow(repo)
    qtbot.addWidget(window)
    plan = PromotionPlan(
        "prepared-id",
        GitHubDestination("course", "owner/course", "docs/notes", "main"),
        "source-sha",
        (
            PromotionFile(
                note.path,
                Path("docs/notes/confirm-target.md"),
                "file-sha",
            ),
        ),
        "2026-08-15T00:00:00Z",
    )
    window._promotion_id = plan.id
    monkeypatch.setattr(window.promotions, "read", lambda identity: plan)
    messages = []

    def decline(_parent, title, message, *_args):
        messages.append((title, message))
        return QtWidgets.QMessageBox.Cancel

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", decline)
    window.submit_promotion()

    assert messages[0][0] == "Create draft pull request"
    assert "Repository: owner/course" in messages[0][1]
    assert "Exact folder: docs/notes" in messages[0][1]
    assert "• docs/notes/confirm-target.md" in messages[0][1]


@pytest.mark.gui
def test_gui_prepares_the_selected_github_destination_folder(
    qtbot, tmp_path, monkeypatch
):
    repo = ScratchpadRepository(tmp_path)
    repo.initialize("Selected GitHub destination")
    note = repo.create(CreateNoteRequest("ideas", "Exact UI target", "Body"))
    repo.projection_manager.config.add_destination(
        GitHubDestination("repository-root", "owner/android", "", "main")
    )
    repo.projection_manager.config.add_destination(
        GitHubDestination("android-docs", "owner/android", "docs", "main")
    )
    window = MainWindow(repo)
    qtbot.addWidget(window)
    monkeypatch.setattr(window.promotions, "preview", lambda _identity: "Exact preview")

    window.promotion_destination.setCurrentIndex(
        window.promotion_destination.findData("android-docs")
    )
    assert window.promotion_panel.check_note(note.path)
    window.prepare_promotion()

    prepared = window.promotions.read(window._promotion_id)
    assert prepared.destination.name == "android-docs"
    assert prepared.destination.directory == "docs"
    assert prepared.files[0].target_path == Path("docs/exact-ui-target.md")
    assert "Exact folder: docs" in window.promotion_panel.preview_state.text()


@pytest.mark.gui
def test_gui_protects_unsaved_edits_when_switching_notes(qtbot, tmp_path, monkeypatch):
    repo = ScratchpadRepository(tmp_path)
    repo.initialize()
    first = repo.create(CreateNoteRequest("ideas", "First", "original first"))
    second = repo.create(CreateNoteRequest("ideas", "Second", "original second"))
    window = MainWindow(repo)
    qtbot.addWidget(window)
    group = window.notes_tree.topLevelItem(0)
    first_item = next(group.child(i) for i in range(group.childCount()) if group.child(i).data(0, QtCore.Qt.UserRole) == first.path.as_posix())
    second_item = next(group.child(i) for i in range(group.childCount()) if group.child(i).data(0, QtCore.Qt.UserRole) == second.path.as_posix())
    window.notes_tree.setCurrentItem(first_item)
    window.editor.setPlainText("# Unsaved First\n")
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: QtWidgets.QMessageBox.Cancel)
    window.notes_tree.setCurrentItem(second_item)
    assert window.selected_note_path() == first.path
    assert "original first" in (tmp_path / first.path).read_text(encoding="utf-8")
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: QtWidgets.QMessageBox.Discard)
    window.notes_tree.setCurrentItem(second_item)
    assert window.selected_note_path() == second.path
    assert window.editor.toPlainText().endswith("original second\n")


@pytest.mark.gui
@pytest.mark.parametrize(
    ("state", "selects_cwd"),
    [
        ("initialized", True),
        ("markerless", False),
        ("malformed", False),
        ("no-readme", False),
    ],
)
def test_gui_uses_cwd_only_when_it_is_an_initialized_scratchpad(
    qtbot, tmp_path, monkeypatch, state: str, selects_cwd: bool
):
    cwd = tmp_path / "cwd"
    chooser_target = tmp_path / "chosen"
    cwd.mkdir()
    chooser_target.mkdir()
    if state == "initialized":
        ScratchpadRepository(cwd).initialize()
    elif state == "markerless":
        (cwd / "README.md").write_text("# Ordinary project\n", encoding="utf-8")
    elif state == "malformed":
        (cwd / "README.md").write_text(
            "# Broken Scratchpad\n\n<!-- SCRATCHPAD_INDEX_START -->\n",
            encoding="utf-8",
        )
    settings = QtCore.QSettings(str(tmp_path / "settings.ini"), QtCore.QSettings.IniFormat)
    monkeypatch.chdir(cwd)
    monkeypatch.delenv("SCRATCHPAD_ROOT", raising=False)
    chooser_calls = []

    def choose(*_args):
        chooser_calls.append(True)
        return str(chooser_target)

    monkeypatch.setattr(QtWidgets.QFileDialog, "getExistingDirectory", choose)
    selected = resolve_gui_root(None, settings)
    if selects_cwd:
        assert selected == cwd.resolve()
        assert chooser_calls == []
    else:
        assert selected == chooser_target.resolve()
        assert chooser_calls == [True]


@pytest.mark.gui
def test_gui_bootstrap_preserves_an_already_current_legacy_checkout(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    root.mkdir()
    readme = root / "README.md"
    original = (
        b"# Existing project\n\nOwner bytes.  \n\n"
        b"<!-- SCRATCHPAD_INDEX_START -->\n\n"
        b"_No notes captured yet._\n\n"
        b"<!-- SCRATCHPAD_INDEX_END -->\n"
    )
    readme.write_bytes(original)
    settings = QtCore.QSettings(str(tmp_path / "settings.ini"), QtCore.QSettings.IniFormat)
    monkeypatch.chdir(root)
    monkeypatch.delenv("SCRATCHPAD_ROOT", raising=False)
    monkeypatch.setattr(
        QtWidgets.QFileDialog,
        "getExistingDirectory",
        lambda *_args: (_ for _ in ()).throw(AssertionError("chooser must not run")),
    )

    selected = resolve_gui_root(None, settings)
    repository = prepare_gui_repository(selected)

    assert repository.root == root.resolve()
    assert readme.read_bytes() == original
    assert not (root / "scratchpad.toml").exists()
    assert not [item for item in repository.doctor() if item.level == "error"]


@pytest.mark.gui
@pytest.mark.parametrize("selection", ["explicit", "environment"])
def test_intentionally_selected_markerless_root_is_initialized_without_losing_owner_bytes(
    qtbot, tmp_path, monkeypatch, selection: str
):
    root = tmp_path / "selected"
    root.mkdir()
    original = "# Existing project README  \n\n\n"
    (root / "README.md").write_text(original, encoding="utf-8", newline="")
    settings = QtCore.QSettings(str(tmp_path / "settings.ini"), QtCore.QSettings.IniFormat)
    explicit = str(root) if selection == "explicit" else None
    if selection == "environment":
        monkeypatch.setenv("SCRATCHPAD_ROOT", str(root))
    else:
        monkeypatch.delenv("SCRATCHPAD_ROOT", raising=False)
    monkeypatch.setattr(
        QtWidgets.QFileDialog,
        "getExistingDirectory",
        lambda *_args: (_ for _ in ()).throw(AssertionError("chooser must not run")),
    )
    selected = resolve_gui_root(explicit, settings)
    repository = prepare_gui_repository(selected)
    updated = repository.readme.read_text(encoding="utf-8")
    assert updated.startswith(original)
    assert not [item for item in repository.doctor() if item.level == "error"]


@pytest.mark.gui
def test_guided_settings_preserve_legacy_projection_and_owner_bytes(qtbot, tmp_path):
    repo = ScratchpadRepository(tmp_path)
    repo.initialize("Legacy")
    original = repo.readme.read_bytes()
    dialog = SettingsDialog(repo.projection_manager.config)
    qtbot.addWidget(dialog)
    dialog.theme.setCurrentText("dark")
    dialog.categories.setText("ideas, research, work")
    dialog.save()

    config = repo.projection_manager.config.load()
    assert config.appearance["theme"] == "dark"
    assert config.categories == ("ideas", "research", "work")
    assert config.projections[0].id == "legacy-readme"
    assert repo.readme.read_bytes() == original


@pytest.mark.gui
def test_github_destination_setup_uses_api_choices_instead_of_blank_path_cells(
    qtbot, tmp_path
):
    class FakeGitHub:
        @staticmethod
        def account():
            return GitHubAccount("octocat", "The Octocat")

        @staticmethod
        def repositories():
            return (
                GitHubRepository("octocat/notes", "main", True, False, True),
                GitHubRepository("octocat/projects", "develop", False, False, True),
                GitHubRepository("octocat/archive", "main", False, True, True),
            )

        @staticmethod
        def branches(repository):
            return {
                "octocat/notes": ("main", "release"),
                "octocat/projects": ("develop",),
            }[repository]

        @staticmethod
        def directories(repository, branch):
            return {
                ("octocat/notes", "main"): (
                    GitHubDirectory(""),
                    GitHubDirectory("docs"),
                    GitHubDirectory("docs/notes"),
                ),
                ("octocat/projects", "develop"): (
                    GitHubDirectory(""),
                    GitHubDirectory("decisions"),
                ),
            }[(repository, branch)]

        @staticmethod
        def login_command():
            return ("gh", "auth", "login", "--web")

    dialog = GitHubDestinationDialog(FakeGitHub(), auto_refresh=False)
    qtbot.addWidget(dialog)
    dialog.refresh_repositories()

    assert dialog.connection_state.text() == (
        "Connected as octocat. Choose a repository to continue."
    )
    assert dialog.repository.placeholderText() == "Choose a repository"
    assert dialog.repository.count() == 2
    assert dialog.repository.currentIndex() == -1
    assert dialog.branch.count() == 0
    assert dialog.directory.count() == 0
    assert not dialog.save_button.isEnabled()

    dialog.repository.setCurrentIndex(0)

    assert dialog.connection_state.text() == (
        "Choose a repository folder. Repository root must be selected explicitly."
    )
    assert dialog.name.text() == "notes"
    assert dialog.directory.itemText(0) == "Repository root (explicit)"
    assert dialog.repository.currentData() == "octocat/notes"
    assert [dialog.branch.itemText(index) for index in range(dialog.branch.count())] == [
        "main",
        "release",
    ]
    assert [dialog.directory.itemData(index) for index in range(dialog.directory.count())] == [
        "",
        "docs",
        "docs/notes",
    ]
    assert dialog.directory.currentIndex() == -1
    assert not dialog.save_button.isEnabled()
    with pytest.raises(ValueError, match="incomplete"):
        dialog.destination()

    dialog.repository.setCurrentIndex(1)
    assert dialog.name.text() == "projects"
    assert dialog.branch.currentText() == "develop"
    assert dialog.directory.currentIndex() == -1

    dialog.name.selectAll()
    qtbot.keyClicks(dialog.name, "research-notes")
    dialog.repository.setCurrentIndex(0)
    assert dialog.name.text() == "research-notes"
    dialog.directory.setCurrentIndex(0)
    root_destination = dialog.destination()
    assert root_destination.name == "research-notes"
    assert root_destination.repository == "octocat/notes"
    assert root_destination.directory == ""

    dialog.directory.setCurrentIndex(2)
    nested_destination = dialog.destination()
    assert nested_destination.name == "research-notes"
    assert nested_destination.repository == "octocat/notes"
    assert nested_destination.directory == "docs/notes"

    editing = GitHubDestinationDialog(
        FakeGitHub(),
        auto_refresh=False,
        initial=nested_destination,
    )
    qtbot.addWidget(editing)
    editing.refresh_repositories()
    assert editing.name.text() == "research-notes"
    assert editing.repository.currentData() == "octocat/notes"
    assert editing.branch.currentText() == "main"
    assert editing.directory.currentData() == "docs/notes"
    editing.name.setText("renamed-shortcut")
    renamed = editing.destination()
    assert renamed.name == "renamed-shortcut"
    assert renamed.repository == "octocat/notes"
    assert renamed.directory == "docs/notes"

    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Settings")
    settings = SettingsDialog(
        repository.projection_manager.config,
        github_client=FakeGitHub(),
    )
    qtbot.addWidget(settings)
    assert settings.destinations.editTriggers() == QtWidgets.QAbstractItemView.NoEditTriggers
    assert settings.add_destination_button.text() == "Add from GitHub…"
    assert settings.edit_destination_button.text() == "Edit selected…"
    assert settings.tabs.objectName() == "settingsTabs"
    assert settings.tabs.tabBar().objectName() == "settingsTabBar"
    for table in (settings.shortcuts, settings.destinations, settings.projections):
        assert table.verticalHeader().isHidden()
        assert not table.showGrid()
        assert table.currentItem() is None


@pytest.mark.gui
@pytest.mark.parametrize("preserve_categories", [False, True])
def test_qt_catalog_configuration_preview_and_submission_use_shared_service(
    qtbot, tmp_path, monkeypatch, preserve_categories
):
    from promotion_support import LocalGitHub
    from test_destination_catalog import seed_catalog

    class FakeGitHub:
        def account(self):
            return GitHubAccount("octocat", "The Octocat")

        def repositories(self):
            return (GitHubRepository("owner/project", "release/notes", True, False, True),)

        def branches(self, repository):
            return ("main", "release/notes")

        def directories(self, repository, branch):
            return (GitHubDirectory(""), GitHubDirectory("docs"))

    remote = LocalGitHub(tmp_path)
    seed_catalog(remote)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    repo = ScratchpadRepository(workspace)
    repo.initialize("Qt destination catalog")
    note = repo.create(CreateNoteRequest("ideas", "Qt note", "Body"))
    research = repo.create(CreateNoteRequest("research", "Qt research", "Research"))
    settings = SettingsDialog(repo.projection_manager.config, github_client=FakeGitHub())
    qtbot.addWidget(settings)

    def enter_catalog(dialog):
        dialog.refresh_repositories()
        dialog.repository.setCurrentIndex(0)
        dialog.name.setText("work")
        dialog.branch.setCurrentText("release/notes")
        dialog.directory.setCurrentIndex(dialog.directory.findData("docs"))
        dialog.use_existing_readme_index.click()
        assert dialog.catalog_path.text() == "README.md"
        assert dialog.catalog_marker.text() == "legacy-readme"
        assert not dialog.catalog_create.isChecked()
        dialog.catalog_marker.setText("notes")
        assert dialog.catalog_create.isEnabled()
        assert dialog.catalog_preserve_categories.isEnabled()
        dialog.catalog_preserve_categories.setChecked(preserve_categories)
        dialog.save_button.click()
        return dialog.result()

    monkeypatch.setattr(GitHubDestinationDialog, "exec", enter_catalog)
    settings.add_destination_button.click()
    settings.save()
    saved = repo.projection_manager.config.load().destination("work")
    assert saved.catalog_path == "README.md"
    assert saved.catalog_marker == "notes"
    assert saved.catalog_preserve_categories is preserve_categories
    assert not saved.catalog_create
    assert saved.base_branch == "release/notes"
    reopened = SettingsDialog(repo.projection_manager.config, github_client=FakeGitHub())
    qtbot.addWidget(reopened)
    assert reopened.destinations.item(0, 4).text() == "README.md"
    reopened.save()
    assert repo.projection_manager.config.load().destination("work") == saved

    window = MainWindow(repo)
    qtbot.addWidget(window)
    window.promotions.runner = remote

    def unexpected_error(title, message):
        pytest.fail(f"{title}: {message}")

    monkeypatch.setattr(window, "_error", unexpected_error)
    window.refresh_destinations()
    assert window.promotion_panel.check_note(note.path)
    selector = window.promotion_panel.note_selector
    for row in range(selector.count()):
        item = selector.item(row)
        if item.data(QtCore.Qt.UserRole) == research.path.as_posix():
            item.setCheckState(QtCore.Qt.Checked)
    assert set(window.promotion_panel.selected_paths()) == {note.path, research.path}
    window.prepare_promotion()
    preview = window.promotion_preview.toPlainText()
    assert "+++ b/README.md" in preview
    idea_path = "docs/ideas/qt-note.md" if preserve_categories else "docs/qt-note.md"
    research_path = "docs/research/qt-research.md" if preserve_categories else "docs/qt-research.md"
    assert f"+++ b/{idea_path}" in preview
    assert f"+++ b/{research_path}" in preview
    if preserve_categories:
        assert "+### Ideas" in preview
        assert "+### Research" in preview
    assert "Catalog: README.md" in window.promotion_panel.preview_state.text()

    messages = []

    def cancel(_parent, _title, message, *_args):
        messages.append(message)
        return QtWidgets.QMessageBox.Cancel

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", cancel)
    window.submit_promotion()
    assert "README.md (generated catalog)" in messages[0]
    remote.assert_no_publication()

    monkeypatch.setattr(
        QtWidgets.QMessageBox, "warning", lambda *_args: QtWidgets.QMessageBox.Yes
    )
    window.submit_promotion()
    submitted = window.promotions.read(window._promotion_id)
    assert submitted.state == "submitted"
    readme = remote.git("show", f"{submitted.branch}:README.md")
    assert f"[Qt note]({idea_path})" in readme
    assert f"[Qt research]({research_path})" in readme
    if preserve_categories:
        assert "### Ideas" in readme
        assert "### Research" in readme
    assert not window.submit_promotion_button.isEnabled()


@pytest.mark.gui
def test_qt_resume_reopens_saved_preview_after_process_restart(qtbot, tmp_path, monkeypatch):
    from test_promotion_recovery import pushed_plan, push_count

    remote, service, saved = pushed_plan(tmp_path)
    pushes = push_count(remote)
    config = service.application.config
    config.add_destination(GitHubDestination("other", "owner/other", "elsewhere", "main"))
    window = MainWindow(service.application.repository)
    qtbot.addWidget(window)
    window.promotions.runner = remote
    window.activate_view("promotions")
    window.promotion_destination.setCurrentIndex(window.promotion_destination.findData("other"))
    assert window.promotion_destination.currentData() == "other"
    assert not window.promotion_panel.recover_button.isHidden()

    monkeypatch.setattr(
        QtWidgets.QInputDialog, "getItem",
        lambda _parent, _title, _prompt, labels, *_args: (labels[0], True),
    )
    window.promotion_panel.recover_button.click()
    assert window._promotion_id == saved.id
    assert window.promotion_preview.toPlainText() == service.reviewed_preview(saved.id)
    assert "Incomplete publication (pushed)" in window.promotion_panel.preview_state.text()
    assert window.submit_promotion_button.text().startswith("Resume")
    panel = window.promotion_panel
    assert panel.setup_pages.currentWidget() is panel.saved_setup
    assert saved.destination.repository in panel.saved_details.text()
    assert "owner/other" not in panel.saved_details.text()
    assert [panel.saved_files.item(i).text() for i in range(panel.saved_files.count())] == [
        item.target_path.as_posix() for item in saved.files
    ]
    panel.new_publication_button.click()
    assert panel.setup_pages.currentIndex() == 0
    assert window.promotion_destination.currentData() == "other"
    assert not window.submit_promotion_button.isEnabled()
    panel.recover_button.click()
    assert window._promotion_id == saved.id

    messages = []

    def confirm(_parent, _title, message, *_args):
        messages.append(message)
        return QtWidgets.QMessageBox.Yes

    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", confirm)
    monkeypatch.setattr(window, "_error", lambda title, message: pytest.fail(f"{title}: {message}"))
    window.submit_promotion()
    assert saved.publication_commit in messages[0]
    assert saved.destination.repository in messages[0]
    assert "owner/other" not in messages[0]
    submitted = window.promotions.read(saved.id)
    assert submitted.state == "submitted"
    assert submitted.publication_commit == saved.publication_commit
    assert push_count(remote) == pushes
    assert len(remote.pull_requests) == 1
    assert window.promotion_panel.recover_button.isHidden()
