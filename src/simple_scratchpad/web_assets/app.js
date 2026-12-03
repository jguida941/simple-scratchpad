import { ApiClient, ApiError } from './api.js';
import { WorkbenchRenderer } from './render.js';
import { WorkspaceState } from './state.js';

const SEARCH_DEBOUNCE_MS = 250;

class WorkbenchController {
    constructor(api, state, renderer) {
        this.api = api;
        this.state = state;
        this.renderer = renderer;
        this.searchTimer = null;
        this.searchAbortController = null;
        this.requestSequence = 0;
        this.trashEntries = [];
        this.promotionArtifacts = [];
        this.promotionSelectedPaths = new Set();
        this.recoveringPromotion = null;
        this.promotionReviewSequence = 0;
        this.activeSettingsPanel = 'appearanceSettingsPanel';
    }

    async start() {
        this.installEventHandlers();
        this.initializeLibraryLayout();
        const workspace = await this.api.workspace();
        this.state.setWorkspace(workspace);
        this.applyConfiguredTheme(workspace.appearance);
        this.renderer.workspace(workspace, this.state.activeMode);
        this.renderer.mode(this.state.activeMode, this.state.modeDefinition());
        await this.loadActiveView();
    }

    installEventHandlers() {
        document.getElementById('modeNavigation').addEventListener('click', (event) => {
            this.selectModeFromEvent(event);
        });
        document.getElementById('artifactList').addEventListener('click', (event) => {
            this.selectArtifactFromEvent(event);
        });
        document.getElementById('trashList').addEventListener('click', (event) => {
            this.selectTrashFromEvent(event);
        });
        document.getElementById('searchInput').addEventListener('input', () => {
            this.handleSearchInput();
        });
        document.getElementById('libraryToggleButton').addEventListener('click', () => {
            this.toggleLibrary();
        });
        document.getElementById('contentEditor').addEventListener('input', () => {
            this.captureEditorDraft();
        });
        document.getElementById('artifactTitle').addEventListener('input', () => {
            this.captureEditorDraft();
        });
        document.getElementById('artifactStatus').addEventListener('input', () => {
            this.captureEditorDraft();
        });
        document.getElementById('artifactTags').addEventListener('input', () => {
            this.captureEditorDraft();
        });
        document.getElementById('metadataFields').addEventListener('input', () => {
            this.captureEditorDraft();
        });
        document.querySelectorAll('.mode-fields').forEach((fieldset) => {
            fieldset.addEventListener('input', () => this.captureEditorDraft());
        });
        document.getElementById('saveButton').addEventListener('click', () => this.saveCurrent());
        document
            .getElementById('revertButton')
            .addEventListener('click', () => this.revertCurrent());
        document.getElementById('trashButton').addEventListener('click', () => this.trashCurrent());
        document
            .getElementById('moveButton')
            .addEventListener('click', () => this.openMoveDialog());
        document
            .getElementById('moveForm')
            .addEventListener('submit', (event) => this.moveCurrent(event));
        document
            .getElementById('restoreButton')
            .addEventListener('click', () => this.restoreSelected());
        document
            .getElementById('emptyTrashButton')
            .addEventListener('click', () => this.emptyTrash());
        document.getElementById('newButton').addEventListener('click', () => this.openNewDialog());
        document
            .getElementById('newForm')
            .addEventListener('submit', (event) => this.createArtifact(event));
        document.getElementById('newMode').addEventListener('change', () => {
            this.updateNewModeFields();
        });
        document
            .getElementById('settingsButton')
            .addEventListener('click', () => this.openSettings());
        document
            .getElementById('settingsForm')
            .addEventListener('submit', (event) => this.saveSettings(event));
        document.getElementById('settingsTabList').addEventListener('click', (event) => {
            const button = event.target.closest('[data-settings-panel]');

            if (button) {
                this.showSettingsPanel(button.dataset.settingsPanel);
            }
        });
        document.getElementById('settingsTabList').addEventListener('keydown', (event) => {
            this.moveSettingsTabFocus(event);
        });
        document.getElementById('settingsModes').addEventListener('change', () => {
            this.updateDefaultModeOptions();
        });
        document.getElementById('addDestinationButton').addEventListener('click', () => {
            this.renderer.addDestinationRow();
        });
        document.getElementById('addProjectionButton').addEventListener('click', () => {
            this.renderer.addProjectionRow();
        });
        document.getElementById('settingsDialog').addEventListener('click', (event) => {
            const button = event.target.closest('[data-remove-settings-row]');

            if (button) {
                button.closest('[data-settings-row]').remove();
            }
        });
        document.getElementById('refreshButton').addEventListener('click', () => this.refresh());
        document
            .getElementById('writeTab')
            .addEventListener('click', () => this.showPreview(false));
        document
            .getElementById('previewTab')
            .addEventListener('click', () => this.showPreview(true));
        document
            .getElementById('promoteButton')
            .addEventListener('click', () => this.openCurrentPromotion());
        document.getElementById('promotionForm').addEventListener('submit', (event) => {
            this.preparePromotion(event);
        });
        document.getElementById('promotionDestination').addEventListener('change', () => {
            this.renderer.promotionDestination(
                this.state.workspace.destinations,
                document.getElementById('promotionDestination').value,
            );
            this.resetPreparedPromotion();
        });
        document.getElementById('promotionNoteList').addEventListener('change', () => {
            this.capturePromotionSelection();
        });
        document.getElementById('submitPromotionButton').addEventListener('click', () => {
            this.submitPromotion();
        });
        document.getElementById('recoverPromotionButton').addEventListener('click', () => {
            this.reopenPromotion(document.getElementById('promotionRecoveryPlan').value);
        });
        document.getElementById('newPromotionButton').addEventListener('click', () => {
            this.resetPreparedPromotion();
        });
        document.querySelectorAll('[data-close-dialog]').forEach((button) => {
            button.addEventListener('click', () => {
                document.getElementById(button.dataset.closeDialog).close();
            });
        });
        window.addEventListener('beforeunload', (event) => {
            if (this.state.isDirty) {
                event.preventDefault();
                event.returnValue = '';
            }
        });
    }

    initializeLibraryLayout() {
        this.setLibraryCollapsed(window.matchMedia('(max-width: 900px)').matches);
    }

    setLibraryCollapsed(collapsed) {
        const workbench = document.querySelector('.workbench');
        const button = document.getElementById('libraryToggleButton');
        workbench.setAttribute('data-library-collapsed', String(collapsed));
        button.setAttribute('aria-expanded', String(!collapsed));
        const label = collapsed ? 'Show Library' : 'Hide Library';
        button.setAttribute('aria-label', label);
        button.title = label;
    }

    toggleLibrary() {
        const collapsed =
            document.querySelector('.workbench').getAttribute('data-library-collapsed') === 'true';
        this.setLibraryCollapsed(!collapsed);
    }

    closeCompactLibrary() {
        if (window.matchMedia('(max-width: 900px)').matches) {
            this.setLibraryCollapsed(true);
        }
    }

    handleSearchInput() {
        const definition = this.state.modeDefinition();

        if (definition?.view !== 'artifacts') {
            this.state.activeMode = 'all';
            this.state.clearArtifact();
            this.renderer.mode(this.state.activeMode, this.state.modeDefinition());
            this.renderer.editor(this.state);
        }

        if (window.matchMedia('(max-width: 900px)').matches) {
            this.setLibraryCollapsed(false);
        }

        this.scheduleSearch();
    }

    applyConfiguredTheme(appearance) {
        const theme = appearance?.theme;
        const editorScale = Number(appearance?.font_scale);
        const interfaceScale = Number(appearance?.interface_scale);

        if (theme === 'light' || theme === 'dark') {
            document.documentElement.dataset.theme = theme;
        } else {
            delete document.documentElement.dataset.theme;
        }

        document.documentElement.style.setProperty(
            '--editor-scale',
            String(Number.isFinite(editorScale) ? editorScale : 1),
        );
        document.documentElement.style.setProperty(
            '--interface-scale',
            String(Number.isFinite(interfaceScale) ? interfaceScale : 1),
        );
    }

    async selectModeFromEvent(event) {
        const button = event.target.closest('[data-mode]');

        if (!button || button.dataset.mode === this.state.activeMode) {
            return;
        }

        if (!this.confirmDiscard('switch modes')) {
            return;
        }

        this.state.activeMode = button.dataset.mode;
        this.state.clearArtifact();
        this.renderer.mode(this.state.activeMode, this.state.modeDefinition());
        this.renderer.editor(this.state);
        await this.loadActiveView();
        this.closeCompactLibrary();
    }

    selectArtifactFromEvent(event) {
        const button = event.target.closest('[data-path]');

        if (!button || !this.confirmDiscard('open another note')) {
            return;
        }

        const artifact = this.state.artifacts.find((item) => item.path === button.dataset.path);

        if (!artifact) {
            return;
        }

        this.state.selectArtifact(artifact);
        this.renderer.collection(this.state);
        this.renderer.editor(this.state);
        this.renderer.showPreview(false);
        this.closeCompactLibrary();
    }

    selectTrashFromEvent(event) {
        const button = event.target.closest('[data-trash-id]');

        if (!button) {
            return;
        }

        this.state.selectedTrashId = button.dataset.trashId;
        this.renderer.trash(this.trashEntries, this.state.selectedTrashId);
    }

    scheduleSearch() {
        window.clearTimeout(this.searchTimer);
        this.searchTimer = window.setTimeout(() => {
            this.loadArtifacts();
        }, SEARCH_DEBOUNCE_MS);
    }

    async loadActiveView() {
        const view = this.state.modeDefinition()?.view || 'artifacts';

        if (view === 'trash') {
            await this.loadTrash();
        } else if (view === 'promotions') {
            await this.loadPromotions();
        } else {
            await this.loadArtifacts();
        }
    }

    async loadArtifacts() {
        this.searchAbortController?.abort();
        this.searchAbortController = new AbortController();
        const requestSequence = ++this.requestSequence;
        const definition = this.state.modeDefinition();
        const parameters = {};
        const query = document.getElementById('searchInput').value.trim();

        if (query) {
            parameters.q = query;
        }

        if (definition?.artifact_kind) {
            parameters.kind = definition.artifact_kind;
        }

        this.state.collectionState = 'loading';
        this.state.collectionMessage = 'Loading notes…';
        this.renderer.collection(this.state);

        try {
            const artifacts = await this.api.artifacts(
                parameters,
                this.searchAbortController.signal,
            );
            const isLatestRequest = requestSequence === this.requestSequence;

            if (!isLatestRequest) {
                return;
            }

            this.state.setArtifacts(artifacts);
            this.renderer.collection(this.state);
            this.renderer.editor(this.state);
        } catch (error) {
            if (error.name === 'AbortError') {
                return;
            }

            this.reportError(error);
        }
    }

    captureEditorDraft() {
        if (!this.state.current) {
            return;
        }

        this.state.patchCurrent({
            title: document.getElementById('artifactTitle').value,
            content: document.getElementById('contentEditor').value,
            status: document.getElementById('artifactStatus').value,
            tags: document
                .getElementById('artifactTags')
                .value.split(',')
                .map((tag) => tag.trim())
                .filter(Boolean),
            fields: this.modeFields(),
        });
        this.renderer.editor(this.state);
    }

    modeFields() {
        const kind = this.state.current?.kind;

        if (kind === 'task') {
            return {
                priority: document.getElementById('taskPriority').value,
                due: document.getElementById('taskDue').value || null,
            };
        }

        if (kind === 'snippet') {
            return {
                language: document.getElementById('snippetLanguage').value,
                source: document.getElementById('snippetSource').value || null,
            };
        }

        if (kind === 'research') {
            return {
                question: document.getElementById('researchQuestion').value || null,
                related_project: document.getElementById('relatedProject').value || null,
            };
        }

        return this.state.current?.fields || {};
    }

    async saveCurrent() {
        const artifact = this.state.current;

        if (!artifact) {
            return;
        }

        this.captureEditorDraft();
        this.state.setSaving();
        this.renderer.editor(this.state);

        try {
            const updated = await this.api.updateArtifact(artifact.path, {
                title: this.state.current.title,
                content: this.state.current.content,
                status: this.state.current.status,
                tags: this.state.current.tags,
                fields: this.state.current.fields,
                expected_sha256: artifact.sha256,
            });
            this.state.setSaved(updated);
            this.replaceArtifact(updated);
            this.renderer.collection(this.state);
            this.renderer.editor(this.state);
            this.renderer.toast(`Saved ${updated.path}`);
        } catch (error) {
            if (error instanceof ApiError && error.status === 409) {
                this.state.setConflict();
            } else {
                this.state.setError(error.message);
            }

            this.renderer.editor(this.state);
        }
    }

    replaceArtifact(updated) {
        this.state.artifacts = this.state.artifacts.map((artifact) => {
            return artifact.path === updated.path ? updated : artifact;
        });
    }

    revertCurrent() {
        this.state.revert();
        this.renderer.editor(this.state);
        this.renderer.showPreview(false);
    }

    openMoveDialog() {
        const artifact = this.state.current;

        if (!artifact || !this.confirmDiscard('move this note')) {
            return;
        }

        const parts = artifact.path.split('/');
        parts.pop();
        document.getElementById('moveTarget').value = parts.length ? `${parts.join('/')}/` : '';
        document.getElementById('moveDialog').showModal();
        document.getElementById('moveTarget').focus();
    }

    async moveCurrent(event) {
        event.preventDefault();
        const artifact = this.state.current;

        if (!artifact) {
            return;
        }

        try {
            const moved = await this.api.moveArtifact(
                artifact.path,
                document.getElementById('moveTarget').value,
            );
            document.getElementById('moveDialog').close();
            await this.loadArtifacts();
            this.state.selectArtifact(moved);
            this.renderer.collection(this.state);
            this.renderer.editor(this.state);
            this.renderer.toast(`Moved ${artifact.path} to ${moved.path}`);
        } catch (error) {
            this.reportError(error);
        }
    }

    async trashCurrent() {
        const artifact = this.state.current;

        if (!artifact) {
            return;
        }

        const confirmed = await this.confirmAction(
            'Move to recoverable Trash?',
            `${artifact.path} will remain available in Trash until you explicitly empty it.`,
            'Move to Trash',
        );

        if (!confirmed) {
            return;
        }

        try {
            await this.api.trashArtifact(artifact.path);
            this.state.clearArtifact();
            await this.loadArtifacts();
            this.renderer.toast(`Moved ${artifact.path} to Trash`);
        } catch (error) {
            this.reportError(error);
        }
    }

    async loadTrash() {
        try {
            this.trashEntries = await this.api.trashEntries();
            const selectedStillExists = this.trashEntries.some((entry) => {
                return entry.id === this.state.selectedTrashId;
            });

            if (!selectedStillExists) {
                this.state.selectedTrashId = null;
            }

            this.renderer.trash(this.trashEntries, this.state.selectedTrashId);
        } catch (error) {
            this.reportError(error);
        }
    }

    async restoreSelected() {
        const identity = this.state.selectedTrashId;

        if (!identity) {
            return;
        }

        try {
            const restored = await this.api.restoreTrash(identity);
            this.state.selectedTrashId = null;
            await this.loadTrash();
            this.renderer.toast(`Restored ${restored.path}`);
        } catch (error) {
            this.reportError(error);
        }
    }

    async emptyTrash() {
        const count = this.trashEntries.length;

        if (!count) {
            return;
        }

        const confirmed = await this.confirmAction(
            `Permanently remove ${count} trash ${count === 1 ? 'entry' : 'entries'}?`,
            'This cannot be undone. No source note outside Trash will be changed.',
            'Permanently empty Trash',
            { destructive: true },
        );

        if (!confirmed) {
            return;
        }

        try {
            const result = await this.api.emptyTrash();
            await this.loadTrash();
            this.renderer.toast(`Permanently removed ${result.removed} trash entries`);
        } catch (error) {
            this.reportError(error);
        }
    }

    openNewDialog() {
        const dialog = document.getElementById('newDialog');
        const selectableModes = this.state.workspace.modes.filter((mode) => mode.artifact_kind);
        const fallback = selectableModes.find((mode) => mode.id === 'notes') || selectableModes[0];
        document.getElementById('newMode').value = this.state.modeDefinition()?.artifact_kind
            ? this.state.activeMode
            : fallback?.id || '';
        this.updateNewModeFields();
        dialog.showModal();
        document.getElementById('newTitle').focus();
    }

    updateNewModeFields() {
        const modeId = document.getElementById('newMode').value;
        const definition = this.state.workspace.modes.find((mode) => mode.id === modeId);
        const kind = definition?.artifact_kind || 'note';
        document.getElementById('newTaskFields').hidden = kind !== 'task';
        document.getElementById('newSnippetFields').hidden = kind !== 'snippet';
        document.getElementById('newResearchFields').hidden = kind !== 'research';
    }

    newArtifactFields(kind) {
        if (kind === 'task') {
            return {
                priority: document.getElementById('newTaskPriority').value,
                due: document.getElementById('newTaskDue').value || null,
            };
        }

        if (kind === 'snippet') {
            return {
                language: document.getElementById('newSnippetLanguage').value || 'text',
                source: document.getElementById('newSnippetSource').value || null,
                related_path: document.getElementById('newRelatedPath').value || null,
            };
        }

        if (kind === 'research') {
            return {
                question: document.getElementById('newResearchQuestion').value || null,
                sources: document
                    .getElementById('newResearchSources')
                    .value.split(/\r?\n/)
                    .map((source) => source.trim())
                    .filter(Boolean),
                related_project: document.getElementById('newRelatedProject').value || null,
            };
        }

        return {};
    }

    async createArtifact(event) {
        event.preventDefault();
        const modeId = document.getElementById('newMode').value;
        const definition = this.state.workspace.modes.find((mode) => mode.id === modeId);
        const kind = definition.artifact_kind;

        try {
            const created = await this.api.createArtifact({
                kind,
                format: document.getElementById('newFormat').value,
                category: document.getElementById('newCategory').value,
                title: document.getElementById('newTitle').value,
                body: document.getElementById('newBody').value,
                course: document.getElementById('newCourse').value || null,
                destination: document.getElementById('newDestination').value || null,
                tags: document
                    .getElementById('newTags')
                    .value.split(',')
                    .map((tag) => tag.trim())
                    .filter(Boolean),
                status: document.getElementById('newStatus').value || 'inbox',
                fields: this.newArtifactFields(kind),
            });
            document.getElementById('newDialog').close();
            document.getElementById('newForm').reset();
            this.state.activeMode = modeId;
            this.renderer.mode(modeId, definition);
            await this.loadArtifacts();
            this.state.selectArtifact(created);
            this.renderer.collection(this.state);
            this.renderer.editor(this.state);
            this.renderer.toast(`Created ${created.path}`);
        } catch (error) {
            this.reportError(error);
        }
    }

    async openSettings() {
        try {
            const [settings, raw] = await Promise.all([
                this.api.loadSettings(),
                this.api.loadConfig(),
            ]);
            this.renderer.settings(settings);
            document.getElementById('configEditor').value = raw;
            this.showSettingsPanel('appearanceSettingsPanel');
            document.getElementById('settingsDialog').showModal();
            document.getElementById('settingsTheme').focus();
        } catch (error) {
            this.reportError(error);
        }
    }

    showSettingsPanel(panelId) {
        const panels = document.querySelectorAll('[data-settings-panel-content]');
        const tabs = document.querySelectorAll('[data-settings-panel]');

        for (const panel of panels) {
            panel.hidden = panel.id !== panelId;
        }

        for (const tab of tabs) {
            const selected = tab.dataset.settingsPanel === panelId;
            tab.setAttribute('aria-selected', String(selected));
            tab.tabIndex = selected ? 0 : -1;
        }

        this.activeSettingsPanel = panelId;
    }

    moveSettingsTabFocus(event) {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
            return;
        }

        const tabs = Array.from(document.querySelectorAll('[data-settings-panel]'));
        const currentIndex = tabs.indexOf(event.target.closest('[data-settings-panel]'));

        if (currentIndex < 0) {
            return;
        }

        event.preventDefault();
        let nextIndex = currentIndex;

        if (event.key === 'Home') {
            nextIndex = 0;
        } else if (event.key === 'End') {
            nextIndex = tabs.length - 1;
        } else {
            const delta = event.key === 'ArrowRight' ? 1 : -1;
            nextIndex = (currentIndex + delta + tabs.length) % tabs.length;
        }

        tabs[nextIndex].focus();
        this.showSettingsPanel(tabs[nextIndex].dataset.settingsPanel);
    }

    enabledSettingModes() {
        return Array.from(document.querySelectorAll('[data-setting-mode]:checked')).map((input) => {
            return input.dataset.settingMode;
        });
    }

    updateDefaultModeOptions() {
        const select = document.getElementById('settingsDefaultMode');
        this.renderer.settingsDefaultModes(this.enabledSettingModes(), select.value);
    }

    settingRows(kind) {
        return Array.from(document.querySelectorAll(`[data-settings-row="${kind}"]`)).map((row) => {
            const value = (field) => {
                return row.querySelector(`[data-setting-field="${field}"]`).value.trim();
            };

            if (kind === 'destination') {
                return {
                    name: value('name'),
                    repository: value('repository'),
                    directory: value('directory'),
                    base_branch: value('base_branch') || null,
                    catalog_path: value('catalog_path') || null,
                    catalog_marker: value('catalog_marker') || 'scratchpad',
                    catalog_create:
                        Boolean(value('catalog_path')) && value('catalog_create') === 'yes',
                    catalog_format: value('catalog_format'),
                    catalog_preserve_categories:
                        Boolean(value('catalog_path')) &&
                        value('catalog_preserve_categories') === 'yes',
                };
            }

            return {
                id: value('id'),
                target: value('target'),
                style: value('style'),
                title: value('title'),
                kinds: value('kinds')
                    .split(',')
                    .map((item) => item.trim())
                    .filter(Boolean),
                tags: value('tags')
                    .split(',')
                    .map((item) => item.trim())
                    .filter(Boolean),
            };
        });
    }

    guidedSettingsPayload() {
        const shortcuts = {};

        for (const input of document.querySelectorAll('[data-shortcut-override]')) {
            const value = input.value.trim();

            if (value) {
                shortcuts[input.dataset.shortcutOverride] = value;
            }
        }

        return {
            default_mode: document.getElementById('settingsDefaultMode').value,
            enabled_modes: this.enabledSettingModes(),
            categories: document
                .getElementById('settingsCategories')
                .value.split(',')
                .map((item) => item.trim())
                .filter(Boolean),
            appearance: {
                theme: document.getElementById('settingsTheme').value,
                font_scale: Number(document.getElementById('settingsFontScale').value),
                interface_scale: Number(document.getElementById('settingsInterfaceScale').value),
            },
            shortcuts,
            destinations: this.settingRows('destination'),
            projections: this.settingRows('projection'),
        };
    }

    async saveSettings(event) {
        event.preventDefault();

        try {
            if (this.activeSettingsPanel === 'advancedSettingsPanel') {
                await this.api.saveConfig(document.getElementById('configEditor').value);
            } else {
                await this.api.saveSettings(this.guidedSettingsPayload());
            }
            document.getElementById('settingsDialog').close();
            const activeMode = this.state.activeMode;
            const workspace = await this.api.workspace();
            this.state.setWorkspace(workspace);

            if (workspace.modes.some((mode) => mode.id === activeMode)) {
                this.state.activeMode = activeMode;
            }

            this.applyConfiguredTheme(workspace.appearance);
            this.renderer.workspace(workspace, this.state.activeMode);
            this.renderer.mode(this.state.activeMode, this.state.modeDefinition());
            await this.loadActiveView();
            this.renderer.toast('Workspace settings saved');
        } catch (error) {
            this.reportError(error);
        }
    }

    async refresh() {
        if (!this.confirmDiscard('refresh')) {
            return;
        }

        try {
            await this.api.reindex();
            await this.loadActiveView();
            const health = await this.api.doctor();
            const message = health.ok
                ? 'Workspace refreshed; files and indexes are consistent'
                : `${health.diagnostics.length} workspace issue(s) need attention`;
            this.renderer.toast(message);
        } catch (error) {
            this.reportError(error);
        }
    }

    showPreview(visible) {
        if (visible && this.state.current?.format === 'markdown') {
            this.renderer.preview(document.getElementById('contentEditor').value);
        }

        this.renderer.showPreview(visible);
    }

    async openCurrentPromotion() {
        const artifact = this.state.current;

        if (!this.confirmDiscard('prepare a GitHub promotion')) {
            return;
        }

        if (this.state.isDirty) {
            this.state.revert();
        }

        this.promotionSelectedPaths = new Set(artifact ? [artifact.path] : []);
        this.state.activeMode = 'promotions';
        this.renderer.mode('promotions', this.state.modeDefinition());
        await this.loadPromotions();
    }

    async loadPromotions() {
        try {
            this.promotionArtifacts = await this.api.artifacts({});
            const availablePaths = new Set(
                this.promotionArtifacts.map((artifact) => artifact.path),
            );
            this.promotionSelectedPaths = new Set(
                [...this.promotionSelectedPaths].filter((path) => availablePaths.has(path)),
            );
            this.renderer.promotion(
                this.state.workspace.destinations,
                this.promotionArtifacts,
                this.promotionSelectedPaths,
            );
            this.resetPreparedPromotion();
            await this.loadRecoveryPlans();
        } catch (error) {
            this.reportError(error);
        }
    }

    async loadRecoveryPlans() {
        const plans = (await this.api.promotionPlans()).filter((plan) => plan.recoverable);
        const selector = document.getElementById('promotionRecoveryPlan');
        selector.replaceChildren();
        for (const plan of plans) {
            const option = document.createElement('option');
            option.value = plan.id;
            option.textContent = `${plan.destination} · ${plan.id}`;
            option.title = `${plan.repository} / ${plan.branch} (${plan.state})`;
            selector.append(option);
        }
        document.getElementById('promotionRecovery').hidden = plans.length === 0;
        return plans;
    }

    async reopenPromotion(identity) {
        this.resetPreparedPromotion();
        const sequence = this.promotionReviewSequence;
        try {
            const plan = await this.api.reviewPromotion(identity);
            if (sequence !== this.promotionReviewSequence) {
                return;
            }
            this.renderer.savedPromotion(plan);
            this.recoveringPromotion = plan;
            this.state.preparedPromotionId = plan.id;
            document.getElementById('promotionPreview').value = plan.preview;
            document.getElementById('promotionState').textContent =
                `Incomplete publication (${plan.state})`;
            const details = document.getElementById('promotionIdentity');
            details.textContent = [
                plan.repository,
                `Base: ${plan.base_branch}`,
                `Branch: ${plan.branch}`,
                `Commit: ${plan.commit}`,
            ].join('\n');
            details.hidden = false;
            const button = document.getElementById('submitPromotionButton');
            button.textContent = 'Resume draft PR…';
            button.disabled = false;
        } catch (error) {
            this.reportError(error);
        }
    }

    capturePromotionSelection() {
        const selected = document.querySelectorAll(
            '#promotionNoteList [data-promotion-path]:checked',
        );
        this.promotionSelectedPaths = new Set(
            Array.from(selected, (input) => input.dataset.promotionPath),
        );
        this.renderer.promotionSelection(
            this.promotionSelectedPaths.size,
            this.state.workspace.destinations.length > 0,
        );
        this.resetPreparedPromotion();
    }

    resetPreparedPromotion() {
        this.promotionReviewSequence += 1;
        this.state.preparedPromotionId = null;
        this.recoveringPromotion = null;
        this.renderer.newPromotion();
        document.getElementById('submitPromotionButton').textContent = 'Create draft PR…';
        const details = document.getElementById('promotionIdentity');
        details.hidden = true;
        details.textContent = '';
        document.getElementById('promotionPreview').value = '';
        document.getElementById('promotionState').textContent = this.state.workspace.destinations
            .length
            ? 'Choose a destination and notes to preview'
            : 'Add a GitHub destination in Settings first';
        document.getElementById('submitPromotionButton').disabled = true;
    }

    async preparePromotion(event) {
        event.preventDefault();
        const paths = [...this.promotionSelectedPaths];

        if (!paths.length) {
            this.renderer.toast('Choose at least one note to send');
            return;
        }

        this.resetPreparedPromotion();
        const sequence = this.promotionReviewSequence;
        const destinationName = document.getElementById('promotionDestination').value;
        const destination = this.state.workspace.destinations.find((item) => {
            return item.name === destinationName;
        });
        try {
            const plan = await this.api.preparePromotion({
                destination: destinationName,
                paths,
            });
            const preview = await this.api.previewPromotion(plan.id);
            if (sequence !== this.promotionReviewSequence) {
                return;
            }
            this.state.preparedPromotionId = plan.id;
            document.getElementById('promotionPreview').value = preview;
            const target = destination?.directory || 'repository root';
            const catalog = destination?.catalog_path ? ` and ${destination.catalog_path}` : '';
            document.getElementById('promotionState').textContent =
                `Prepared ${paths.length} ${paths.length === 1 ? 'note' : 'notes'} for ${target}${catalog}`;
            document.getElementById('submitPromotionButton').disabled = false;
        } catch (error) {
            this.reportError(error);
        }
    }

    async submitPromotion() {
        const identity = this.state.preparedPromotionId;

        if (!identity) {
            return;
        }

        const recovery = this.recoveringPromotion;
        const confirmed = await this.confirmAction(
            recovery ? 'Resume this draft pull request?' : 'Create this draft pull request?',
            recovery
                ? [
                      `Resume ${recovery.repository}`,
                      `Branch: ${recovery.branch}`,
                      `Commit: ${recovery.commit}`,
                      'The reviewed commit will not change.',
                  ].join('\n')
                : 'Create a draft PR with the reviewed changes. Your local files and the target branch stay unchanged.',
            recovery ? 'Resume draft PR' : 'Create draft PR',
        );

        if (!confirmed || this.state.preparedPromotionId !== identity) {
            return;
        }

        const button = document.getElementById('submitPromotionButton');
        button.disabled = true;
        try {
            const result = await this.api.submitPromotion(identity);
            if (this.state.preparedPromotionId === identity) {
                document.getElementById('promotionState').textContent =
                    'Draft pull request confirmed';
                const details = document.getElementById('promotionIdentity');
                const link = document.createElement('a');
                link.href = result.url;
                link.target = '_blank';
                link.rel = 'noopener noreferrer';
                link.textContent = result.url;
                details.replaceChildren(link);
                details.hidden = false;
            }
            this.renderer.toast('Draft pull request confirmed');
        } catch (error) {
            if (this.state.preparedPromotionId === identity) {
                button.disabled = false;
            }
            this.reportError(error);
            try {
                const plans = await this.loadRecoveryPlans();
                if (
                    this.state.preparedPromotionId === identity &&
                    plans.some((plan) => plan.id === identity)
                ) {
                    await this.reopenPromotion(identity);
                }
            } catch (recoveryError) {
                this.reportError(recoveryError);
            }
            return;
        }
        try {
            await this.loadRecoveryPlans();
        } catch (error) {
            this.reportError(error);
        }
    }

    confirmDiscard(action) {
        if (!this.state.isDirty) {
            return true;
        }

        return window.confirm(`Discard unsaved changes and ${action}?`);
    }

    confirmAction(title, message, buttonLabel, { destructive = false } = {}) {
        const dialog = document.getElementById('confirmDialog');
        document.getElementById('confirmDialogTitle').textContent = title;
        document.getElementById('confirmDialogMessage').textContent = message;
        const button = document.getElementById('confirmDialogButton');
        button.textContent = buttonLabel;
        button.classList.toggle('button-danger', destructive);
        button.classList.toggle('button-primary', !destructive);
        dialog.returnValue = 'cancel';

        return new Promise((resolve) => {
            dialog.addEventListener(
                'close',
                () => {
                    resolve(dialog.returnValue === 'confirm');
                },
                { once: true },
            );
            dialog.showModal();
        });
    }

    reportError(error) {
        const message = error instanceof Error ? error.message : String(error);
        this.renderer.toast(message);
    }
}

const token = document.querySelector('meta[name="scratchpad-token"]').content;
const controller = new WorkbenchController(
    new ApiClient(token),
    new WorkspaceState(),
    new WorkbenchRenderer(),
);

controller.start().catch((error) => {
    document.getElementById('toast').textContent = error.message;
    document.getElementById('toast').classList.add('is-visible');
});
