const element = (identity) => document.getElementById(identity);

function createTextElement(tagName, text, className = '') {
    const node = document.createElement(tagName);
    node.textContent = text;

    if (className) {
        node.className = className;
    }

    return node;
}

export class WorkbenchRenderer {
    constructor() {
        this.nodes = {
            workspaceName: element('workspaceName'),
            modes: element('modeNavigation'),
            collectionTitle: element('collectionTitle'),
            resultSummary: element('resultSummary'),
            collectionMessage: element('collectionMessage'),
            artifactList: element('artifactList'),
            artifactView: element('artifactView'),
            trashView: element('trashView'),
            promotionView: element('promotionView'),
            artifactPath: element('artifactPath'),
            kindBadge: element('kindBadge'),
            title: element('artifactTitle'),
            content: element('contentEditor'),
            status: element('artifactStatus'),
            tags: element('artifactTags'),
            saveState: element('saveState'),
            editorError: element('editorError'),
            writePanel: element('writePanel'),
            preview: element('previewContent'),
            writeTab: element('writeTab'),
            previewTab: element('previewTab'),
            taskFields: element('taskFields'),
            snippetFields: element('snippetFields'),
            researchFields: element('researchFields'),
            taskPriority: element('taskPriority'),
            taskDue: element('taskDue'),
            snippetLanguage: element('snippetLanguage'),
            snippetSource: element('snippetSource'),
            researchQuestion: element('researchQuestion'),
            relatedProject: element('relatedProject'),
            toast: element('toast'),
        };
        this.toastTimer = null;
    }

    workspace(workspace, activeMode) {
        this.nodes.workspaceName.textContent = workspace.root_name;
        this.nodes.workspaceName.title = workspace.root_name;
        this.nodes.modes.replaceChildren();

        for (const mode of workspace.modes) {
            const button = document.createElement('button');
            const label = createTextElement('span', mode.label);
            button.className = 'mode-button';
            button.type = 'button';
            button.dataset.mode = mode.id;
            button.title = mode.description || mode.label;
            button.setAttribute('aria-current', mode.id === activeMode ? 'page' : 'false');
            button.append(label);
            this.nodes.modes.append(button);
        }

        const modeOptions = workspace.modes.filter((mode) => mode.artifact_kind);
        this.options(
            element('newMode'),
            modeOptions,
            (mode) => mode.id,
            (mode) => mode.label,
        );
        this.options(
            element('promotionDestination'),
            workspace.destinations,
            (item) => item.name,
            (item) => item.name,
        );

        const categoryOptions = element('categoryOptions');
        categoryOptions.replaceChildren();

        for (const category of workspace.categories) {
            const option = document.createElement('option');
            option.value = category;
            categoryOptions.append(option);
        }
    }

    options(select, values, valueFor, labelFor) {
        select.replaceChildren();

        for (const value of values) {
            const option = document.createElement('option');
            option.value = valueFor(value);
            option.textContent = labelFor(value);
            select.append(option);
        }
    }

    mode(activeMode, definition) {
        for (const button of this.nodes.modes.querySelectorAll('[data-mode]')) {
            button.setAttribute(
                'aria-current',
                button.dataset.mode === activeMode ? 'page' : 'false',
            );
        }

        this.nodes.collectionTitle.textContent = definition?.label || 'Notes';
        const view = definition?.view || 'artifacts';
        element('collectionPane').hidden = view !== 'artifacts';
        this.nodes.artifactView.hidden = view !== 'artifacts';
        this.nodes.trashView.hidden = view !== 'trash';
        this.nodes.promotionView.hidden = view !== 'promotions';
    }

    collection(state) {
        this.nodes.artifactList.replaceChildren();
        this.nodes.collectionMessage.textContent = state.collectionMessage;
        const singular = state.activeMode === 'all' ? 'file' : 'note';
        const noun = state.artifacts.length === 1 ? singular : `${singular}s`;
        this.nodes.resultSummary.textContent = `${state.artifacts.length} ${noun}`;

        for (const artifact of state.artifacts) {
            const button = document.createElement('button');
            const title = createTextElement('strong', artifact.title);
            const path = createTextElement('small', artifact.path);
            button.className = 'artifact-item';
            button.type = 'button';
            button.dataset.path = artifact.path;
            button.title = `${artifact.title}\n${artifact.path}`;
            button.setAttribute('role', 'option');
            button.setAttribute(
                'aria-selected',
                artifact.path === state.current?.path ? 'true' : 'false',
            );
            button.append(title, path);
            this.nodes.artifactList.append(button);
        }
    }

    editor(state) {
        const artifact = state.current;
        const controls = [
            this.nodes.title,
            this.nodes.content,
            this.nodes.status,
            this.nodes.tags,
            element('saveButton'),
            element('revertButton'),
            element('trashButton'),
            element('moveButton'),
        ];

        for (const control of controls) {
            control.disabled = !artifact;
        }

        if (!artifact) {
            this.nodes.artifactPath.textContent = 'Choose a note from the collection';
            this.nodes.kindBadge.textContent = 'No selection';
            this.nodes.title.value = '';
            this.nodes.content.value = '';
            delete this.nodes.content.dataset.kind;
            this.nodes.status.value = 'inbox';
            this.nodes.tags.value = '';
            this.nodes.saveState.textContent = 'Nothing selected';
            this.nodes.previewTab.disabled = true;
            this.showModeFields(null, {});
            return;
        }

        this.nodes.artifactPath.textContent = artifact.path;
        this.nodes.kindBadge.textContent = artifact.kind;
        this.nodes.title.value = artifact.title;
        this.nodes.content.value = artifact.content;
        this.nodes.content.dataset.kind = artifact.kind;
        this.nodes.status.value = artifact.status;
        this.nodes.tags.value = artifact.tags.join(', ');
        this.nodes.previewTab.disabled = artifact.format !== 'markdown';
        this.nodes.editorError.hidden =
            state.editorState !== 'conflict' && state.editorState !== 'error';

        const stateCopy = {
            clean: 'No unsaved changes',
            dirty: 'Unsaved changes',
            saving: 'Saving…',
            saved: 'Saved',
            conflict: 'Conflict — draft preserved',
            error: 'Save failed — draft preserved',
        };
        this.nodes.saveState.textContent = stateCopy[state.editorState] || state.editorState;
        this.nodes.editorError.textContent =
            state.editorState === 'conflict'
                ? 'This note changed elsewhere. Your draft is safe; reload or copy it before retrying.'
                : state.collectionMessage;
        this.showModeFields(artifact.kind, artifact.fields || {});
    }

    showModeFields(kind, fields) {
        this.nodes.taskFields.hidden = kind !== 'task';
        this.nodes.snippetFields.hidden = kind !== 'snippet';
        this.nodes.researchFields.hidden = kind !== 'research';

        for (const fieldset of [
            this.nodes.taskFields,
            this.nodes.snippetFields,
            this.nodes.researchFields,
        ]) {
            for (const control of fieldset.querySelectorAll('input, select')) {
                control.disabled = fieldset.hidden;
            }
        }

        this.nodes.taskPriority.value = fields.priority || 'normal';
        this.nodes.taskDue.value = fields.due || '';
        this.nodes.snippetLanguage.value = fields.language || '';
        this.nodes.snippetSource.value = fields.source || fields.related_path || '';
        this.nodes.researchQuestion.value = fields.question || '';
        this.nodes.relatedProject.value = fields.related_project || '';
    }

    preview(content) {
        this.nodes.preview.replaceChildren(...renderMarkdown(content));
    }

    showPreview(visible) {
        this.nodes.writePanel.hidden = visible;
        this.nodes.preview.hidden = !visible;
        this.nodes.writeTab.setAttribute('aria-selected', visible ? 'false' : 'true');
        this.nodes.previewTab.setAttribute('aria-selected', visible ? 'true' : 'false');
    }

    trash(entries, selectedId) {
        const list = element('trashList');
        list.replaceChildren();

        for (const entry of entries) {
            const button = document.createElement('button');
            button.className = 'utility-item';
            button.type = 'button';
            button.dataset.trashId = entry.id;
            button.setAttribute('aria-selected', entry.id === selectedId ? 'true' : 'false');
            button.append(
                createTextElement('strong', entry.title),
                createTextElement('small', `${entry.path} · ${entry.deleted_at}`),
            );
            list.append(button);
        }

        if (!entries.length) {
            list.append(createTextElement('p', 'Trash is empty.', 'collection-message'));
        }

        element('restoreButton').disabled = !selectedId;
        element('emptyTrashButton').disabled = !entries.length;
    }

    settings(settings) {
        this.workspaceSettings = settings;
        element('settingsTheme').value = settings.appearance.theme;
        element('settingsFontScale').value = String(settings.appearance.font_scale);
        element('settingsInterfaceScale').value = String(settings.appearance.interface_scale ?? 1);
        element('settingsCategories').value = settings.categories.join(', ');
        this.settingsShortcuts(settings.shortcut_commands, settings.shortcuts);

        const modes = element('settingsModes');
        modes.replaceChildren();

        for (const mode of settings.available_modes) {
            const label = document.createElement('label');
            const checkbox = document.createElement('input');
            const text = document.createElement('span');
            label.className = 'checkbox-option';
            checkbox.type = 'checkbox';
            checkbox.dataset.settingMode = mode.id;
            checkbox.checked = settings.enabled_modes.includes(mode.id);
            text.textContent = mode.label;
            label.append(checkbox, text);
            modes.append(label);
        }

        this.settingsDefaultModes(settings.enabled_modes, settings.default_mode);
        const destinations = element('settingsDestinations');
        destinations.replaceChildren();
        settings.destinations.forEach((destination) => {
            this.addDestinationRow(destination);
        });

        const projections = element('settingsProjections');
        projections.replaceChildren();
        settings.projections.forEach((projection) => {
            this.addProjectionRow(projection);
        });
    }

    settingsShortcuts(commands, overrides) {
        const container = element('settingsShortcuts');
        container.replaceChildren();

        for (const command of commands) {
            const row = document.createElement('div');
            const copy = document.createElement('div');
            const label = createTextElement('label', command.label);
            const defaultValue = createTextElement(
                'span',
                `Default: ${command.default}`,
                'supporting-copy',
            );
            const input = document.createElement('input');
            const inputId = `shortcut-${command.id}`;

            row.className = 'shortcut-row';
            copy.className = 'shortcut-copy';
            label.htmlFor = inputId;
            input.id = inputId;
            input.type = 'text';
            input.placeholder = command.default;
            input.value = overrides[command.id] || '';
            input.dataset.shortcutOverride = command.id;
            copy.append(label, defaultValue);
            row.append(copy, input);
            container.append(row);
        }
    }

    promotion(destinations, artifacts, selectedPaths) {
        const select = element('promotionDestination');
        const selected = select.value;
        this.options(
            select,
            destinations,
            (destination) => destination.name,
            (destination) => destination.name,
        );
        if (destinations.some((destination) => destination.name === selected)) {
            select.value = selected;
        }

        this.promotionDestination(destinations, select.value);
        const list = element('promotionNoteList');
        list.replaceChildren();

        for (const artifact of artifacts) {
            const label = document.createElement('label');
            const checkbox = document.createElement('input');
            const copy = document.createElement('span');
            const title = createTextElement('strong', artifact.title);
            const path = createTextElement('small', artifact.path);

            label.className = 'promotion-note-option';
            checkbox.type = 'checkbox';
            checkbox.dataset.promotionPath = artifact.path;
            checkbox.checked = selectedPaths.has(artifact.path);
            copy.append(title, path);
            label.append(checkbox, copy);
            list.append(label);
        }

        if (!artifacts.length) {
            list.append(
                createTextElement('p', 'No notes are available to send.', 'supporting-copy'),
            );
        }

        this.promotionSelection(selectedPaths.size, destinations.length > 0);
    }

    promotionDestination(destinations, selectedName) {
        const select = element('promotionDestination');
        const summary = element('promotionDestinationSummary');
        const details = element('promotionDestinationDetails');
        const destination = destinations.find((item) => item.name === selectedName);

        select.hidden = destinations.length === 1;
        select.disabled = destinations.length === 0;
        summary.hidden = destinations.length !== 1;
        summary.textContent = destination?.name || '';
        select.title = destination ? this.destinationLabel(destination) : '';
        summary.title = select.title;

        if (!destination) {
            details.textContent =
                'No destination is configured. Open Settings, then add a repository and folder.';
            return;
        }

        const directory = destination.directory || 'repository root';
        const branch = destination.base_branch || 'repository default';
        const lines = [destination.repository, `Folder: ${directory}`, `Base: ${branch}`];
        if (destination.catalog_path) {
            lines.push(`Catalog: ${destination.catalog_path}`);
        }
        if (destination.catalog_preserve_categories) {
            lines.push('Preserve note categories');
        }
        details.textContent = lines.join('\n');
    }

    savedPromotion(plan) {
        const lines = [
            plan.repository,
            `Folder: ${plan.directory || 'repository root'}`,
            `Base: ${plan.base_branch}`,
        ];
        if (plan.catalog_path) {
            lines.push(`Catalog: ${plan.catalog_path}`);
        }
        if (plan.preserve_categories) {
            lines.push('Preserve note categories');
        }
        element('promotionSavedName').textContent = plan.destination;
        element('promotionSavedDetails').textContent = lines.join('\n');
        const files = element('promotionSavedFiles');
        files.replaceChildren();
        for (const file of plan.files) {
            files.append(createTextElement('li', file.target));
        }
        if (plan.catalog_path) {
            files.append(createTextElement('li', plan.catalog_path));
        }
        element('promotionForm').hidden = true;
        element('promotionSavedSetup').hidden = false;
    }

    newPromotion() {
        element('promotionSavedSetup').hidden = true;
        element('promotionForm').hidden = false;
        element('promotionSavedName').textContent = '';
        element('promotionSavedDetails').textContent = '';
        element('promotionSavedFiles').replaceChildren();
    }

    destinationLabel(destination) {
        const directory = destination.directory || 'repository root';
        return `${destination.name}: ${destination.repository} / ${directory}`;
    }

    promotionSelection(count, hasDestination) {
        const noun = count === 1 ? 'note' : 'notes';
        element('promotionSelectionSummary').textContent =
            count > 0 ? `${count} ${noun} selected` : 'No notes selected';
        element('preparePromotionButton').disabled = !hasDestination || count === 0;
    }

    settingsDefaultModes(enabledModes, selectedMode) {
        const select = element('settingsDefaultMode');
        const workspaceModes = enabledModes.map((identity) => {
            const definition = this.workspaceSettings.available_modes.find((mode) => {
                return mode.id === identity;
            });
            return definition || { id: identity, label: identity };
        });
        this.options(
            select,
            workspaceModes,
            (mode) => mode.id,
            (mode) => mode.label,
        );
        select.value = enabledModes.includes(selectedMode) ? selectedMode : enabledModes[0] || '';
    }

    addDestinationRow(destination = {}) {
        const row = document.createElement('div');
        row.className = 'settings-row destination-row';
        row.dataset.settingsRow = 'destination';
        row.append(
            this.settingInput('Name', 'name', destination.name || ''),
            this.settingInput('OWNER/REPOSITORY', 'repository', destination.repository || ''),
            this.settingInput('Directory', 'directory', destination.directory || ''),
            this.settingInput('Base branch', 'base_branch', destination.base_branch || ''),
            this.settingInput(
                'Catalog file (optional)',
                'catalog_path',
                destination.catalog_path || '',
                'Leave empty to publish without updating a destination index.',
            ),
            this.settingInput(
                'Marker ID',
                'catalog_marker',
                destination.catalog_marker || 'nodepad',
                'Identifies the managed index section; legacy-readme selects the original README markers.',
            ),
            this.settingSelect(
                'Include files',
                'catalog_format',
                ['both', 'markdown', 'text'],
                destination.catalog_format || 'both',
            ),
            this.settingSelect(
                'Allow creating block',
                'catalog_create',
                ['no', 'yes'],
                destination.catalog_create ? 'yes' : 'no',
                'Allow a new index block only when the selected markers are absent.',
            ),
            this.settingSelect(
                'Preserve categories',
                'catalog_preserve_categories',
                ['no', 'yes'],
                destination.catalog_preserve_categories ? 'yes' : 'no',
                'Keep the local category folders and group index links by category.',
            ),
            this.removeRowButton('destination'),
        );
        element('settingsDestinations').append(row);
    }

    addProjectionRow(projection = {}) {
        const row = document.createElement('div');
        row.className = 'settings-row projection-row';
        row.dataset.settingsRow = 'projection';
        row.append(
            this.settingInput('ID', 'id', projection.id || ''),
            this.settingInput('Target', 'target', projection.target || ''),
            this.settingSelect('Style', 'style', ['full', 'summary'], projection.style || 'full'),
            this.settingInput('Title', 'title', projection.title || ''),
            this.settingInput('Kinds', 'kinds', (projection.kinds || []).join(', ')),
            this.settingInput('Tags', 'tags', (projection.tags || []).join(', ')),
            this.removeRowButton('projection'),
        );
        element('settingsProjections').append(row);
    }

    settingInput(labelText, field, value, help = '') {
        const group = document.createElement('label');
        const label = createTextElement('span', labelText);
        const input = document.createElement('input');
        group.className = 'field-group';
        input.type = 'text';
        input.dataset.settingField = field;
        input.value = value;
        if (help) {
            input.title = help;
            group.title = help;
        }
        group.append(label, input);
        return group;
    }

    settingSelect(labelText, field, values, selected, help = '') {
        const group = document.createElement('label');
        const label = createTextElement('span', labelText);
        const select = document.createElement('select');
        group.className = 'field-group';
        select.dataset.settingField = field;
        this.options(
            select,
            values,
            (value) => value,
            (value) => value,
        );
        select.value = selected;
        if (help) {
            select.title = help;
            group.title = help;
        }
        group.append(label, select);
        return group;
    }

    removeRowButton(label) {
        const button = document.createElement('button');
        button.className = 'button button-secondary';
        button.type = 'button';
        button.dataset.removeSettingsRow = '';
        button.textContent = `Remove ${label}`;
        return button;
    }

    toast(message) {
        window.clearTimeout(this.toastTimer);
        this.nodes.toast.textContent = message;
        this.nodes.toast.classList.add('is-visible');
        this.toastTimer = window.setTimeout(() => {
            this.nodes.toast.classList.remove('is-visible');
        }, 2600);
    }
}

function renderMarkdown(source) {
    const output = [];
    const lines = source.split(/\r?\n/);
    let codeBlock = null;

    for (const line of lines) {
        if (line.startsWith('```')) {
            if (codeBlock) {
                output.push(codeBlock);
                codeBlock = null;
            } else {
                codeBlock = document.createElement('pre');
                codeBlock.append(document.createElement('code'));
            }

            continue;
        }

        if (codeBlock) {
            const code = codeBlock.firstElementChild;
            code.textContent += `${line}\n`;
            continue;
        }

        const heading = /^(#{1,4})\s+(.+)$/.exec(line);
        const listItem = /^[-*]\s+(.+)$/.exec(line);

        if (heading) {
            output.push(createTextElement(`h${heading[1].length}`, heading[2]));
        } else if (listItem) {
            const list =
                output.at(-1)?.tagName === 'UL' ? output.at(-1) : document.createElement('ul');

            if (list !== output.at(-1)) {
                output.push(list);
            }

            list.append(createTextElement('li', listItem[1]));
        } else if (line.trim()) {
            output.push(createTextElement('p', line));
        }
    }

    if (codeBlock) {
        output.push(codeBlock);
    }

    return output;
}
