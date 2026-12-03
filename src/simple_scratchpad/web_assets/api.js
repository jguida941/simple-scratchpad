export class ApiError extends Error {
    constructor(message, status) {
        super(message);
        this.name = 'ApiError';
        this.status = status;
    }
}

export class ApiClient {
    constructor(token) {
        this.token = token;
    }

    async request(path, options = {}) {
        const headers = new Headers(options.headers || {});
        headers.set('x-scratchpad-token', this.token);

        const response = await fetch(path, {
            ...options,
            headers,
        });

        if (!response.ok) {
            let message = response.statusText || 'Scratchpad request failed';

            try {
                const payload = await response.json();
                message = payload.error || message;
            } catch {
                // A non-JSON error still has a useful HTTP status message.
            }

            throw new ApiError(message, response.status);
        }

        return response;
    }

    async json(path, options = {}) {
        const response = await this.request(path, options);
        return response.json();
    }

    async text(path, options = {}) {
        const response = await this.request(path, options);
        return response.text();
    }

    artifactPath(path) {
        return `/api/v1/artifacts/${encodeURIComponent(path)}`;
    }

    workspace() {
        return this.json('/api/v1/workspace');
    }

    artifacts(parameters, signal) {
        const query = new URLSearchParams(parameters);
        const suffix = query.size ? `?${query.toString()}` : '';
        return this.json(`/api/v1/artifacts${suffix}`, { signal });
    }

    createArtifact(payload) {
        return this.json('/api/v1/artifacts', {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify(payload),
        });
    }

    updateArtifact(path, payload) {
        return this.json(this.artifactPath(path), {
            method: 'PUT',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify(payload),
        });
    }

    moveArtifact(source, target) {
        return this.json('/api/v1/move', {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ source, target }),
        });
    }

    trashArtifact(path) {
        return this.json(this.artifactPath(path), { method: 'DELETE' });
    }

    trashEntries() {
        return this.json('/api/v1/trash');
    }

    restoreTrash(identity, target = null) {
        return this.json('/api/v1/trash', {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ id: identity, target }),
        });
    }

    emptyTrash() {
        return this.json('/api/v1/trash', {
            method: 'DELETE',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ confirm: true }),
        });
    }

    loadConfig() {
        return this.text('/api/v1/config');
    }

    saveConfig(content) {
        return this.json('/api/v1/config', {
            method: 'PUT',
            headers: { 'content-type': 'application/toml' },
            body: content,
        });
    }

    loadSettings() {
        return this.json('/api/v1/settings');
    }

    saveSettings(settings) {
        return this.json('/api/v1/settings', {
            method: 'PUT',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify(settings),
        });
    }

    doctor() {
        return this.json('/api/v1/maintenance/doctor');
    }

    reindex() {
        return this.json('/api/v1/maintenance/reindex', { method: 'POST' });
    }

    promotionPlans() {
        return this.json('/api/v1/promotions');
    }

    reviewPromotion(identity) {
        return this.json(`/api/v1/promotions/${encodeURIComponent(identity)}/review`);
    }

    preparePromotion(payload) {
        return this.json('/api/v1/promotions', {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify(payload),
        });
    }

    previewPromotion(identity) {
        return this.text(`/api/v1/promotions/${encodeURIComponent(identity)}/preview`);
    }

    submitPromotion(identity) {
        return this.json(`/api/v1/promotions/${encodeURIComponent(identity)}/submit`, {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ confirm: true }),
        });
    }
}
