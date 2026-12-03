"""Qt setup flow for authenticated, chooser-based GitHub destinations."""

from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from .github_api import GitHubApiClient, GitHubApiError, GitHubRepository
from .models import GitHubDestination


class GitHubDestinationDialog(QtWidgets.QDialog):
    """Create a destination from API choices instead of remembered paths."""

    def __init__(
        self,
        client: GitHubApiClient,
        parent=None,
        *,
        auto_refresh: bool = True,
        initial: GitHubDestination | None = None,
    ) -> None:
        super().__init__(parent)
        self.client = client
        self._initial = initial
        self._automatic_name: str | None = None
        self._name_customized = initial is not None
        self._busy = False
        self._repositories: dict[str, GitHubRepository] = {}
        self._auth_process: QtCore.QProcess | None = None
        action = "Edit" if initial is not None else "Add"
        self.setWindowTitle(f"{action} GitHub destination")
        self.setObjectName("githubDestinationDialog")
        self.setAccessibleName(f"{action} a GitHub destination")
        self.setMinimumSize(640, 520)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        title = QtWidgets.QLabel(f"{action} a GitHub destination")
        title.setProperty("role", "helpTitle")
        explanation = QtWidgets.QLabel(
            "Connect GitHub, then choose a repository, branch, and folder. "
            "Simple Scratchpad does not store your GitHub credentials."
        )
        explanation.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(explanation)

        connection = QtWidgets.QHBoxLayout()
        self.connection_state = QtWidgets.QLabel("Checking GitHub connection…")
        self.connection_state.setObjectName("githubConnectionState")
        self.connection_state.setProperty("role", "muted")
        self.connect_button = QtWidgets.QPushButton("Connect GitHub…")
        self.connect_button.setObjectName("connectGithubButton")
        self.connect_button.clicked.connect(self._start_login)
        self.refresh_button = QtWidgets.QPushButton("Refresh from GitHub")
        self.refresh_button.setObjectName("refreshGithubButton")
        self.refresh_button.clicked.connect(self.refresh_repositories)
        connection.addWidget(self.connection_state, 1)
        connection.addWidget(self.connect_button)
        connection.addWidget(self.refresh_button)
        layout.addLayout(connection)

        form = QtWidgets.QFormLayout()
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(16)
        self.name = QtWidgets.QLineEdit()
        self.name.setObjectName("githubDestinationName")
        self.name.setPlaceholderText("Local label, such as course-notes")
        if initial is not None:
            self.name.setText(initial.name)
        self.name.textEdited.connect(self._name_edited)
        self.name.textChanged.connect(self._update_save_enabled)
        self.repository = QtWidgets.QComboBox()
        self.repository.setObjectName("githubRepositoryChoice")
        self.repository.setPlaceholderText("Choose a repository")
        self.repository.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.repository.setMinimumContentsLength(28)
        self.repository.currentIndexChanged.connect(self._repository_changed)
        self.branch = QtWidgets.QComboBox()
        self.branch.setObjectName("githubBranchChoice")
        self.branch.currentIndexChanged.connect(self._branch_changed)
        self.directory = QtWidgets.QComboBox()
        self.directory.setObjectName("githubDirectoryChoice")
        self.directory.setMinimumContentsLength(28)
        self.directory.setPlaceholderText("Choose a repository folder")
        self.directory.currentIndexChanged.connect(self._update_save_enabled)
        form.addRow("Saved name", self.name)
        form.addRow("Repository", self.repository)
        form.addRow("Base branch", self.branch)
        form.addRow("Folder", self.directory)
        self.catalog_path = QtWidgets.QLineEdit((initial.catalog_path or "") if initial else "")
        self.catalog_path.setObjectName("githubCatalogPath")
        self.catalog_path.setPlaceholderText("README.md or docs/INDEX.md (optional)")
        self.catalog_marker = QtWidgets.QLineEdit(initial.catalog_marker if initial else "scratchpad")
        self.catalog_marker.setObjectName("githubCatalogMarker")
        self.catalog_marker.setToolTip(
            "Identifies the section of the catalog Scratchpad is allowed to update. "
            "It is not a note category."
        )
        self.use_existing_readme_index = QtWidgets.QPushButton("Use existing Scratchpad README index")
        self.use_existing_readme_index.setObjectName("githubLegacyReadmeIndex")
        self.use_existing_readme_index.clicked.connect(self._use_existing_readme_index)
        self.catalog_format = QtWidgets.QComboBox()
        self.catalog_format.setObjectName("githubCatalogFormat")
        for label, value in (("Markdown and text", "both"), ("Markdown only", "markdown"), ("Text only", "text")):
            self.catalog_format.addItem(label, value)
        if initial is not None:
            self.catalog_format.setCurrentIndex(self.catalog_format.findData(initial.catalog_format))
        self.catalog_create = QtWidgets.QCheckBox("Allow creating a new managed index block")
        self.catalog_create.setObjectName("githubCatalogCreate")
        self.catalog_create.setChecked(bool(initial and initial.catalog_create))
        self.catalog_preserve_categories = QtWidgets.QCheckBox(
            "Preserve note categories and group the index by category"
        )
        self.catalog_preserve_categories.setObjectName("githubCatalogPreserveCategories")
        self.catalog_preserve_categories.setChecked(bool(initial and initial.catalog_preserve_categories))
        self.catalog_preserve_categories.setToolTip(
            "Keep each note's folder path under the destination folder, and group links "
            "by the first category folder. Existing notes at the destination root stay where they are."
        )
        form.addRow("Catalog file", self.catalog_path)
        form.addRow("", self.use_existing_readme_index)
        form.addRow("Marker ID", self.catalog_marker)
        marker_help = QtWidgets.QLabel(
            "The marker ID selects the managed section of the catalog. "
            "Use the existing README index button for Scratchpad's original markers."
        )
        marker_help.setWordWrap(True)
        marker_help.setProperty("role", "muted")
        marker_help.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Minimum)
        form.addRow("", marker_help)
        form.addRow("Include files", self.catalog_format)
        form.addRow("", self.catalog_create)
        form.addRow("", self.catalog_preserve_categories)
        form_body = QtWidgets.QWidget()
        form_body.setLayout(form)
        form_scroll = QtWidgets.QScrollArea()
        form_scroll.setObjectName("githubDestinationFormScroll")
        form_scroll.setWidgetResizable(True)
        form_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        form_scroll.setWidget(form_body)
        form_scroll.setMinimumHeight(250)
        layout.addWidget(form_scroll, 1)
        self.catalog_path.textChanged.connect(self._catalog_enabled)
        self._catalog_enabled()

        name_help = QtWidgets.QLabel(
            "Saved name is only a label inside Scratchpad. It does not change the "
            "repository, branch, or folder selected below."
        )
        name_help.setWordWrap(True)
        name_help.setProperty("role", "muted")
        layout.addWidget(name_help)

        self.choice_help = QtWidgets.QLabel(
            "Only active repositories where your connected account can push are offered. "
            "Folders come from the selected branch."
        )
        self.choice_help.setWordWrap(True)
        self.choice_help.setProperty("role", "muted")
        layout.addWidget(self.choice_help)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel
        )
        self.save_button = buttons.button(QtWidgets.QDialogButtonBox.Save)
        self.save_button.setText(f"{action} destination")
        self.save_button.setProperty("role", "primary")
        self.save_button.setEnabled(False)
        buttons.accepted.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if auto_refresh:
            QtCore.QTimer.singleShot(0, self.refresh_repositories)

    def _use_existing_readme_index(self) -> None:
        self.catalog_path.setText("README.md")
        self.catalog_marker.setText("legacy-readme")
        self.catalog_create.setChecked(False)

    def _catalog_enabled(self, *_args) -> None:
        enabled = bool(self.catalog_path.text().strip())
        self.catalog_marker.setEnabled(enabled)
        self.catalog_format.setEnabled(enabled)
        self.catalog_create.setEnabled(enabled)
        self.catalog_preserve_categories.setEnabled(enabled)
        if not enabled:
            self.catalog_create.setChecked(False)
            self.catalog_preserve_categories.setChecked(False)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.refresh_button.setEnabled(not busy)
        self.repository.setEnabled(not busy)
        self.branch.setEnabled(not busy and self.branch.count() > 0)
        self.directory.setEnabled(not busy and self.directory.count() > 0)
        self._update_save_enabled()

    def _update_save_enabled(self, *_args) -> None:
        self.save_button.setEnabled(not self._busy and self._has_complete_choice())

    def _show_error(self, error: Exception | str) -> None:
        self.connection_state.setText(str(error))
        self.connection_state.setProperty("state", "error")
        self.connection_state.style().unpolish(self.connection_state)
        self.connection_state.style().polish(self.connection_state)

    def refresh_repositories(self) -> None:
        selected_repository = str(self.repository.currentData() or "")
        self._set_busy(True)
        self.connection_state.setText("Loading repositories from GitHub…")
        QtWidgets.QApplication.processEvents()
        try:
            account = self.client.account()
            repositories = tuple(
                item
                for item in self.client.repositories()
                if item.can_push and not item.archived
            )
        except GitHubApiError as exc:
            self.repository.clear()
            self.branch.clear()
            self.directory.clear()
            self._show_error(exc)
            self._set_busy(False)
            return

        self.connection_state.setText(f"Connected as {account.login}")
        self.connection_state.setProperty("state", "ready")
        self._repositories = {item.full_name: item for item in repositories}
        blocker = QtCore.QSignalBlocker(self.repository)
        self.repository.clear()
        for item in repositories:
            privacy = "Private" if item.private else "Public"
            self.repository.addItem(f"{item.full_name}  ·  {privacy}", item.full_name)
        if repositories:
            target = selected_repository
            if not target and self._initial is not None:
                target = self._initial.repository
            index = self.repository.findData(target)
            self.repository.setCurrentIndex(index if index >= 0 else -1)
            del blocker
            self._set_busy(False)
            if index >= 0:
                self._repository_changed()
            else:
                self.branch.clear()
                self.directory.clear()
                self.connection_state.setText(
                    f"Connected as {account.login}. Choose a repository to continue."
                )
                self._update_save_enabled()
        else:
            del blocker
            self._set_busy(False)
            self._show_error("No active repositories with push access were found.")

    def _repository_changed(self, *_args) -> None:
        repository = str(self.repository.currentData() or "")
        if not repository:
            self.branch.clear()
            self.directory.clear()
            self._set_busy(False)
            return
        self._set_busy(True)
        self.connection_state.setText(f"Loading branches for {repository}…")
        QtWidgets.QApplication.processEvents()
        try:
            branches = self.client.branches(repository)
        except GitHubApiError as exc:
            self.branch.clear()
            self.directory.clear()
            self._show_error(exc)
            self._set_busy(False)
            return
        blocker = QtCore.QSignalBlocker(self.branch)
        self.branch.clear()
        self.branch.addItems(branches)
        default = self._repositories[repository].default_branch
        requested = (
            self._initial.base_branch
            if self._initial is not None
            and self._initial.repository == repository
            and self._initial.base_branch
            else default
        )
        index = self.branch.findText(requested)
        self.branch.setCurrentIndex(max(0, index))
        del blocker
        current_name = self.name.text().strip()
        if not self._name_customized and (
            not current_name or current_name == self._automatic_name
        ):
            suggestion = repository.rsplit("/", 1)[-1].replace("_", "-")
            blocker = QtCore.QSignalBlocker(self.name)
            self.name.setText(suggestion)
            del blocker
            self._automatic_name = suggestion
        elif current_name and current_name != self._automatic_name:
            self._name_customized = True
        self._set_busy(False)
        self._branch_changed()

    def _name_edited(self, _text: str) -> None:
        """Stop replacing the local label once the user deliberately edits it."""

        self._name_customized = True
        self._automatic_name = None
        self._update_save_enabled()

    def _branch_changed(self, *_args) -> None:
        repository = str(self.repository.currentData() or "")
        branch = self.branch.currentText().strip()
        if not repository or not branch:
            self.directory.clear()
            self._set_busy(False)
            return
        self._set_busy(True)
        self.connection_state.setText(f"Loading folders from {repository}…")
        QtWidgets.QApplication.processEvents()
        try:
            directories = self.client.directories(repository, branch)
        except GitHubApiError as exc:
            self.directory.clear()
            self._show_error(exc)
            self._set_busy(False)
            return
        blocker = QtCore.QSignalBlocker(self.directory)
        self.directory.clear()
        for item in directories:
            label = "Repository root (explicit)" if not item.path else item.path
            self.directory.addItem(label, item.path)
        selected = -1
        if (
            self._initial is not None
            and self._initial.repository == repository
            and (self._initial.base_branch or branch) == branch
        ):
            selected = self.directory.findData(self._initial.directory)
        self.directory.setCurrentIndex(selected)
        del blocker
        self.connection_state.setText(
            "Choose a repository folder. Repository root must be selected explicitly."
        )
        self._set_busy(False)

    def _start_login(self) -> None:
        if self._auth_process is not None:
            return
        command = self.client.login_command()
        process = QtCore.QProcess(self)
        self._auth_process = process
        self.connect_button.setEnabled(False)
        self.connection_state.setText(
            "Opening GitHub in your browser; the one-time code is copied to the clipboard…"
        )

        def finished(exit_code: int, _status) -> None:
            self._auth_process = None
            self.connect_button.setEnabled(True)
            if exit_code == 0:
                self.refresh_repositories()
            else:
                detail = bytes(process.readAllStandardError()).decode(errors="replace").strip()
                self._show_error(detail or "GitHub connection was not completed.")

        process.finished.connect(finished)
        process.errorOccurred.connect(
            lambda _error: self._show_error(
                "GitHub CLI could not be started. Install 'gh', then try again."
            )
        )
        process.start(command[0], list(command[1:]))

    def _has_complete_choice(self) -> bool:
        return bool(
            self.name.text().strip()
            and self.repository.currentData()
            and self.branch.currentText().strip()
            and self.directory.currentIndex() >= 0
        )

    def _accept_if_valid(self) -> None:
        if not self._has_complete_choice():
            self._show_error("Choose a saved name, repository, branch, and folder.")
            return
        try:
            self.destination()
        except ValueError as exc:
            self._show_error(exc)
            return
        self.accept()

    def destination(self) -> GitHubDestination:
        if not self._has_complete_choice():
            raise ValueError("GitHub destination is incomplete")
        return GitHubDestination(
            self.name.text().strip(),
            str(self.repository.currentData()),
            str(self.directory.currentData() or ""),
            self.branch.currentText().strip(),
            catalog_path=self.catalog_path.text().strip() or None,
            catalog_marker=self.catalog_marker.text().strip() if self.catalog_path.text().strip() else "scratchpad",
            catalog_create=self.catalog_create.isChecked(),
            catalog_format=str(self.catalog_format.currentData()) if self.catalog_path.text().strip() else "both",
            catalog_preserve_categories=self.catalog_preserve_categories.isChecked(),
        )
