export const EDITOR_STATES = Object.freeze([
    'empty',
    'loading',
    'error',
    'clean',
    'dirty',
    'saving',
    'saved',
    'conflict',
]);

export class WorkspaceState {
    constructor() {
        this.workspace = null;
        this.activeMode = null;
        this.artifacts = [];
        this.current = null;
        this.original = null;
        this.editorState = 'empty';
        this.collectionState = 'loading';
        this.collectionMessage = '';
        this.selectedTrashId = null;
        this.preparedPromotionId = null;
    }

    setWorkspace(workspace) {
        this.workspace = workspace;
        const preferred = workspace.default_mode;
        const available = workspace.modes.some((mode) => mode.id === preferred);
        this.activeMode = available ? preferred : workspace.modes[0]?.id || null;
    }

    modeDefinition() {
        return this.workspace?.modes.find((mode) => mode.id === this.activeMode) || null;
    }

    setArtifacts(artifacts) {
        this.artifacts = artifacts;
        this.collectionState = artifacts.length ? 'ready' : 'empty';
        this.collectionMessage = artifacts.length ? '' : 'No notes match this view.';

        if (this.current) {
            const refreshed = artifacts.find((artifact) => artifact.path === this.current.path);

            if (refreshed && !this.isDirty) {
                this.selectArtifact(refreshed);
            }
        }
    }

    selectArtifact(artifact) {
        this.current = structuredClone(artifact);
        this.original = structuredClone(artifact);
        this.editorState = 'clean';
    }

    clearArtifact() {
        this.current = null;
        this.original = null;
        this.editorState = 'empty';
    }

    patchCurrent(patch) {
        if (!this.current) {
            return;
        }

        this.current = {
            ...this.current,
            ...patch,
        };
        this.editorState = 'dirty';
    }

    setSaving() {
        this.editorState = 'saving';
    }

    setSaved(artifact) {
        this.selectArtifact(artifact);
        this.editorState = 'saved';
    }

    setConflict() {
        this.editorState = 'conflict';
    }

    setError(message) {
        this.editorState = 'error';
        this.collectionMessage = message;
    }

    revert() {
        if (this.original) {
            this.current = structuredClone(this.original);
            this.editorState = 'clean';
        }
    }

    get isDirty() {
        return this.editorState === 'dirty' || this.editorState === 'conflict';
    }
}
