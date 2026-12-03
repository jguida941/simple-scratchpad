from __future__ import annotations

import asyncio
from html.parser import HTMLParser
from pathlib import Path

import pytest

pytest.importorskip("starlette")
pytest.importorskip("httpx")

import httpx

from simple_scratchpad.web import create_web_app


class LocalAsgiClient:
    def __init__(self, app) -> None:
        self.app = app

    def request(self, method: str, path: str, **kwargs):
        async def send():
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.request(method, path, **kwargs)

        return asyncio.run(send())

    def get(self, path: str, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs):
        return self.request("POST", path, **kwargs)

    def put(self, path: str, **kwargs):
        return self.request("PUT", path, **kwargs)

    def delete(self, path: str, **kwargs):
        return self.request("DELETE", path, **kwargs)


class ScratchpadTokenParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tokens: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "meta" and attributes.get("name") == "scratchpad-token":
            token = attributes.get("content")
            if token is not None:
                self.tokens.append(token)


def client_for(root: Path) -> tuple[LocalAsgiClient, dict[str, str]]:
    app = create_web_app(root)
    return LocalAsgiClient(app), {"x-scratchpad-token": app.state.scratchpad_token}


def test_web_bootstrap_preserves_an_already_current_legacy_checkout(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    original = (
        b"# Existing project\n\nOwner bytes.  \n\n"
        b"<!-- SCRATCHPAD_INDEX_START -->\n\n"
        b"_No notes captured yet._\n\n"
        b"<!-- SCRATCHPAD_INDEX_END -->\n"
    )
    readme.write_bytes(original)

    client, _headers = client_for(tmp_path)

    assert readme.read_bytes() == original
    assert not (tmp_path / "scratchpad.toml").exists()
    assert client.get("/api/v1/config").text == ""
    assert client.get("/api/v1/settings").json()["projections"] == [
        {
            "id": "legacy-readme",
            "target": "README.md",
            "style": "full",
            "title": "Index",
            "kinds": [],
            "tags": [],
        }
    ]
    assert client.get("/api/v1/maintenance/doctor").json() == {
        "ok": True,
        "diagnostics": [],
    }


def test_web_bootstrap_initializes_a_selected_markerless_readme_without_config(
    tmp_path: Path,
) -> None:
    readme = tmp_path / "README.md"
    original = b"# Existing project\r\n\r\nOwner suffix with spaces.  \r\n\r\n\r\n"
    readme.write_bytes(original)

    client, _headers = client_for(tmp_path)

    updated = readme.read_bytes()
    assert updated.startswith(original)
    assert updated.count(b"<!-- SCRATCHPAD_INDEX_START -->") == 1
    assert updated.count(b"<!-- SCRATCHPAD_INDEX_END -->") == 1
    assert not (tmp_path / "scratchpad.toml").exists()
    assert client.get("/api/v1/settings").json()["projections"][0]["id"] == "legacy-readme"
    assert client.get("/api/v1/maintenance/doctor").json() == {
        "ok": True,
        "diagnostics": [],
    }


def test_web_bootstrap_initializes_an_intentionally_selected_empty_root(tmp_path: Path) -> None:
    client, _headers = client_for(tmp_path)

    assert (tmp_path / "scratchpad.toml").is_file()
    assert (tmp_path / "INDEX.md").is_file()
    assert client.get("/api/v1/maintenance/doctor").json() == {
        "ok": True,
        "diagnostics": [],
    }


def test_web_shell_and_maintained_modules_are_served_from_the_package(tmp_path: Path) -> None:
    client, _headers = client_for(tmp_path)
    response = client.get("/")
    assert response.status_code == 200
    assert 'data-archetype="workbench"' in response.text
    assert "__SCRATCHPAD_TOKEN__" not in response.text
    for asset in ("app.js", "api.js", "state.js", "render.js", "style.css"):
        asset_response = client.get(f"/assets/{asset}")
        assert asset_response.status_code == 200
        assert asset_response.content
    assert client.get("/assets/../web.py").status_code == 404


def test_workspace_is_the_single_structured_mode_authority(tmp_path: Path) -> None:
    client, _headers = client_for(tmp_path)
    workspace = client.get("/api/v1/workspace").json()
    assert workspace["default_mode"] == "notes"
    by_id = {item["id"]: item for item in workspace["modes"]}
    assert workspace["modes"][0]["id"] == "all"
    assert by_id["all"]["label"] == "All files"
    assert by_id["all"]["artifact_kind"] is None
    assert by_id["notes"]["artifact_kind"] == "note"
    assert "together" in by_id["all"]["description"]
    assert by_id["tasks"]["artifact_kind"] == "task"
    assert by_id["tasks"]["field_schema"] == ["priority", "due"]
    assert by_id["promotions"]["view"] == "promotions"
    assert by_id["trash"]["view"] == "trash"


def test_mutations_require_the_process_token(tmp_path: Path) -> None:
    app = create_web_app(tmp_path)
    client = LocalAsgiClient(app)
    parser = ScratchpadTokenParser()
    parser.feed(client.get("/").text)
    assert parser.tokens == [app.state.scratchpad_token]

    headers = {"x-scratchpad-token": parser.tokens[0]}
    payload = {"category": "ideas", "title": "Protected", "kind": "note", "format": "markdown"}
    assert client.post("/api/v1/artifacts", json=payload).status_code == 403
    assert (
        client.post(
            "/api/v1/artifacts",
            json=payload,
            headers={"x-scratchpad-token": "wrong-token"},
        ).status_code
        == 403
    )
    assert client.post("/api/v1/artifacts", json=payload, headers=headers).status_code == 201


def test_web_artifact_edit_conflict_search_trash_and_restore(tmp_path: Path) -> None:
    client, headers = client_for(tmp_path)
    created = client.post(
        "/api/v1/artifacts",
        headers=headers,
        json={
            "category": "ideas",
            "title": "Unicode café",
            "body": "Do the thing",
            "kind": "task",
            "format": "text",
            "tags": ["ship"],
            "status": "open",
            "fields": {"priority": "high", "due": "2026-08-20"},
        },
    ).json()
    assert created["path"].endswith(".txt")
    assert created["kind"] == "task"
    assert client.get("/api/v1/artifacts", params={"q": "thing", "kind": "task"}).json()[0]["id"] == created["id"]

    updated_response = client.put(
        f"/api/v1/artifacts/{created['path']}",
        headers=headers,
        json={
            "title": "Renamed task",
            "content": "Updated body",
            "expected_sha256": created["sha256"],
            "status": "done",
            "tags": ["ship", "done"],
            "fields": {"priority": "high"},
        },
    )
    assert updated_response.status_code == 200
    updated = updated_response.json()
    assert updated["title"] == "Renamed task"
    assert updated["status"] == "done"
    conflict = client.put(
        f"/api/v1/artifacts/{created['path']}",
        headers=headers,
        json={"content": "stale", "expected_sha256": created["sha256"]},
    )
    assert conflict.status_code == 409

    trashed = client.delete(f"/api/v1/artifacts/{created['path']}", headers=headers).json()
    entries = client.get("/api/v1/trash").json()
    assert entries[0]["id"] == trashed["id"]
    restored = client.post(
        "/api/v1/trash",
        headers=headers,
        json={"id": trashed["id"]},
    ).json()
    assert restored["kind"] == "task"
    assert restored["title"] == "Renamed task"


def test_web_capture_optional_fields_and_move_use_shared_application_rules(tmp_path: Path) -> None:
    client, headers = client_for(tmp_path)
    created = client.post(
        "/api/v1/artifacts",
        headers=headers,
        json={
            "category": "research",
            "title": "Open question",
            "body": "Evidence",
            "kind": "research",
            "format": "markdown",
            "status": "active",
            "tags": ["publish"],
            "fields": {
                "question": "What remains unknown?",
                "sources": ["https://example.invalid/source"],
                "related_project": None,
            },
        },
    ).json()
    assert created["fields"] == {
        "question": "What remains unknown?",
        "sources": ["https://example.invalid/source"],
    }

    moved = client.post(
        "/api/v1/move",
        headers=headers,
        json={"source": created["path"], "target": "projects/"},
    )
    assert moved.status_code == 200
    assert moved.json()["path"] == "projects/open-question.md"
    conflict = client.post(
        "/api/v1/move",
        headers=headers,
        json={"source": moved.json()["path"], "target": "projects/open-question.md"},
    )
    assert conflict.status_code == 409


def test_empty_trash_api_requires_explicit_confirmation(tmp_path: Path) -> None:
    client, headers = client_for(tmp_path)
    created = client.post(
        "/api/v1/artifacts",
        headers=headers,
        json={"category": "ideas", "title": "Trash", "kind": "note", "format": "markdown"},
    ).json()
    client.delete(f"/api/v1/artifacts/{created['path']}", headers=headers)
    refused = client.request("DELETE", "/api/v1/trash", headers=headers, json={"confirm": False})
    assert refused.status_code == 400
    assert client.get("/api/v1/trash").json()
    emptied = client.request("DELETE", "/api/v1/trash", headers=headers, json={"confirm": True})
    assert emptied.json() == {"removed": 1}


def test_web_configuration_is_validated_backed_up_and_reprojected(tmp_path: Path) -> None:
    client, headers = client_for(tmp_path)
    configured = """# owner comment
schema = 1

[workspace]
default_mode = "notes"
enabled_modes = ["notes", "tasks", "promotions"]
categories = ["ideas", "work"]

[appearance]
theme = "dark"
interface_scale = 1.0
font_scale = 1.1

[[projections]]
id = "catalog"
target = "INDEX.md"
style = "full"
title = "Everything"

[[github.destinations]]
name = "docs"
repository = "owner/repo"
directory = "docs/notes"
"""
    response = client.put(
        "/api/v1/config",
        headers={**headers, "content-type": "application/toml"},
        content=configured,
    )
    assert response.status_code == 200
    assert client.get("/api/v1/config").text == configured
    workspace = client.get("/api/v1/workspace").json()
    assert workspace["appearance"]["theme"] == "dark"
    assert workspace["destinations"][0]["repository"] == "owner/repo"
    assert (tmp_path / "INDEX.md").is_file()
    invalid = client.put(
        "/api/v1/config",
        headers={**headers, "content-type": "application/toml"},
        content=configured.replace('theme = "dark"', 'theme = "neon"'),
    )
    assert invalid.status_code == 400
    assert client.get("/api/v1/config").text == configured


def test_guided_web_settings_share_validation_backups_and_projection_authority(tmp_path: Path) -> None:
    client, headers = client_for(tmp_path)
    initial = client.get("/api/v1/settings").json()
    assert {item["id"] for item in initial["available_modes"]} >= {
        "notes",
        "tasks",
        "code",
        "research",
        "promotions",
    }
    owner_comment = "# retained owner comment\n"
    raw = client.get("/api/v1/config").text
    assert client.put(
        "/api/v1/config",
        headers={**headers, "content-type": "application/toml"},
        content=owner_comment + raw,
    ).status_code == 200

    guided = {
        "default_mode": "tasks",
        "enabled_modes": ["notes", "tasks", "research", "promotions"],
        "categories": ["ideas", "research", "work"],
        "appearance": {
            "theme": "dark",
            "interface_scale": 0.95,
            "font_scale": 1.15,
        },
        "destinations": [
            {
                "name": "docs",
                "repository": "owner/repo",
                "directory": "docs/notes",
                "base_branch": "main",
                "catalog_path": "README.md",
                "catalog_marker": "legacy-readme",
                "catalog_preserve_categories": True,
            }
        ],
        "projections": [
            {
                "id": "research",
                "target": "docs/research-index.md",
                "style": "full",
                "title": "Research",
                "kinds": ["research"],
                "tags": [],
            }
        ],
    }
    response = client.put("/api/v1/settings", headers=headers, json=guided)
    assert response.status_code == 200
    assert response.json()["default_mode"] == "tasks"
    assert response.json()["appearance"] == {
        "theme": "dark",
        "interface_scale": 0.95,
        "font_scale": 1.15,
    }
    assert response.json()["destinations"][0]["repository"] == "owner/repo"
    assert response.json()["destinations"][0]["catalog_preserve_categories"] is True
    assert client.get("/api/v1/settings").json()["destinations"][0]["catalog_preserve_categories"] is True
    assert owner_comment in client.get("/api/v1/config").text
    assert (tmp_path / "docs" / "research-index.md").is_file()
    assert tuple((tmp_path / ".scratchpad" / "config-backups").glob("*.toml"))

    before = client.get("/api/v1/config").content
    invalid = {**guided, "default_mode": "code"}
    refused = client.put("/api/v1/settings", headers=headers, json=invalid)
    assert refused.status_code == 400
    assert client.get("/api/v1/config").content == before


def test_web_prepares_recoverable_promotion_bundle_without_publishing(tmp_path: Path) -> None:
    client, headers = client_for(tmp_path)
    config = """schema = 1

[[github.destinations]]
name = "docs"
repository = "owner/repo"
directory = "docs"
"""
    client.put(
        "/api/v1/config",
        headers={**headers, "content-type": "application/toml"},
        content=config,
    )
    created = client.post(
        "/api/v1/artifacts",
        headers=headers,
        json={"category": "ideas", "title": "Promote", "kind": "note", "format": "markdown"},
    ).json()
    prepared = client.post(
        "/api/v1/promotions",
        headers=headers,
        json={"destination": "docs", "paths": [created["path"]]},
    )
    assert prepared.status_code == 201
    plans = client.get("/api/v1/promotions").json()
    assert plans[0]["state"] == "prepared"
    assert (tmp_path / ".scratchpad" / "promotions" / prepared.json()["id"] / "manifest.toml").is_file()


def test_web_reopens_and_resumes_a_pushed_publication_after_restart(tmp_path, monkeypatch):
    from simple_scratchpad.promotion import PromotionService
    from test_promotion_recovery import pushed_plan, push_count

    remote, service, saved = pushed_plan(tmp_path)
    pushes = push_count(remote)

    def run(self, args, *, cwd=None):
        # Retain production command failure handling at the fake GitHub boundary.
        self.runner = remote
        return original_run(self, args, cwd=cwd)

    original_run = PromotionService._run
    monkeypatch.setattr(PromotionService, "_run", run)
    client, headers = client_for(service.application.root)
    plans = client.get("/api/v1/promotions").json()
    pending = next(plan for plan in plans if plan["id"] == saved.id)
    assert pending["recoverable"] is True
    assert pending["state"] == "pushed"
    assert pending["branch"] == saved.branch
    assert pending["commit"] == saved.publication_commit

    # The current settings are not the authority for an already pushed plan.
    from simple_scratchpad.models import GitHubDestination

    service.application.config.remove_destination(saved.destination.name)
    service.application.config.add_destination(
        GitHubDestination(saved.destination.name, "owner/different-repo", "different", "main")
    )
    reviewed = client.get(f"/api/v1/promotions/{saved.id}/review").json()
    assert reviewed["repository"] == saved.destination.repository
    assert reviewed["directory"] == saved.destination.directory
    assert reviewed["base_branch"] == saved.preview_base_branch
    assert reviewed["catalog_path"] == saved.destination.catalog_path
    assert reviewed["files"] == [
        {"source": item.source_path.as_posix(), "target": item.target_path.as_posix()}
        for item in saved.files
    ]
    assert reviewed["preview"] == service.reviewed_preview(saved.id)
    assert push_count(remote) == pushes
    refused = client.post(
        f"/api/v1/promotions/{saved.id}/submit", headers=headers, json={"confirm": False}
    )
    assert refused.status_code != 200
    assert push_count(remote) == pushes

    response = client.post(
        f"/api/v1/promotions/{saved.id}/submit", headers=headers, json={"confirm": True}
    )
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "submitted"
    assert response.json()["commit"] == saved.publication_commit
    assert response.json()["recoverable"] is False
    assert push_count(remote) == pushes
    assert len(remote.pull_requests) == 1
    assert client.get(f"/api/v1/promotions/{saved.id}/review").status_code == 409
