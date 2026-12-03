"""Optional loopback-only HTML interface backed by the shared application."""

from __future__ import annotations

import argparse
from pathlib import Path
import secrets
from typing import Any

try:
    from starlette.applications import Starlette
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request
    from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
    from starlette.routing import Route
except ImportError as exc:  # pragma: no cover - base-wheel contract
    raise RuntimeError("The web app requires the 'web' extra: pip install 'simple-scratchpad[web]'") from exc

from . import __version__
from .application import ContentConflict, ScratchpadApplication
from .desktop_commands import SHORTCUT_COMMANDS
from .mode_catalog import available_mode_options, navigation_definitions
from .models import ArtifactDraft, ArtifactKind, GitHubDestination, Projection
from .promotion import PromotionService


ASSETS = Path(__file__).with_name("web_assets")
WEB_ASSETS = {"api.js", "app.js", "render.js", "state.js", "style.css"}


def _artifact_json(item) -> dict[str, Any]:
    return {
        "id": item.id,
        "path": item.path.as_posix(),
        "title": item.title,
        "content": item.content,
        "kind": item.kind.value,
        "format": item.format,
        "tags": list(item.tags),
        "status": item.status,
        "fields": item.fields,
        "sha256": item.sha256,
    }


def create_web_app(root: str | Path) -> Starlette:
    application = ScratchpadApplication(root)
    if application.config.path.exists() or application.repository.readme.exists():
        application.repository.initialize()
    else:
        application.initialize(preset="personal")
    promotions = PromotionService(application)
    token = secrets.token_urlsafe(32)

    def settings_payload() -> dict[str, Any]:
        config = application.config.load()
        return {
            "available_modes": [
                {"id": item.id, "label": item.label}
                for item in available_mode_options(config.enabled_modes)
            ],
            "default_mode": config.default_mode,
            "enabled_modes": list(config.enabled_modes),
            "categories": list(config.categories),
            "appearance": config.appearance,
            "shortcuts": config.shortcuts,
            "shortcut_commands": [
                {
                    "id": command.id,
                    "label": command.label,
                    "default": command.default_display,
                }
                for command in SHORTCUT_COMMANDS
            ],
            "destinations": [item.__dict__ for item in config.destinations],
            "projections": [
                {
                    "id": item.id,
                    "target": item.target.as_posix(),
                    "style": item.style,
                    "title": item.title,
                    "kinds": [kind.value for kind in item.kinds],
                    "tags": list(item.tags),
                }
                for item in application.repository.projection_manager.specs()
            ],
        }

    async def homepage(_request: Request) -> Response:
        template = (ASSETS / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(template.replace("__SCRATCHPAD_TOKEN__", token))

    async def asset(request: Request) -> Response:
        name = request.path_params["name"]
        if Path(name).name != name or name not in WEB_ASSETS:
            return JSONResponse({"error": "asset not found"}, status_code=404)
        return FileResponse(ASSETS / name)

    async def workspace(_request: Request) -> Response:
        config = application.config.load()
        return JSONResponse({
            "version": __version__,
            "root_name": application.root.name,
            "default_mode": str(config.data["workspace"]["default_mode"]),
            "modes": [item.as_dict() for item in navigation_definitions(config.enabled_modes)],
            "categories": list(config.categories),
            "destinations": [item.__dict__ for item in config.destinations],
            "appearance": dict(config.data["appearance"]),
        })

    async def artifacts(request: Request) -> Response:
        if request.method == "GET":
            query = request.query_params.get("q", "").strip()
            kind = request.query_params.get("kind")
            items = application.search(query, kind=kind) if query else application.artifacts(kind=kind)
            return JSONResponse([_artifact_json(item) for item in items])
        data = await request.json()
        draft = ArtifactDraft(
            category=str(data.get("category", "ideas")),
            title=str(data.get("title", "")),
            body=str(data.get("body", "")),
            kind=ArtifactKind.parse(str(data.get("kind", "note"))),
            format=str(data.get("format", "markdown")),
            course=str(data["course"]) if data.get("course") else None,
            destination=str(data["destination"]) if data.get("destination") else None,
            tags=tuple(str(item) for item in data.get("tags", [])),
            status=str(data.get("status", "inbox")),
            fields=dict(data.get("fields", {})),
        )
        return JSONResponse(_artifact_json(application.create(draft)), status_code=201)

    async def artifact(request: Request) -> Response:
        path = request.path_params["path"]
        if request.method == "GET":
            return JSONResponse(_artifact_json(application.artifact(path)))
        if request.method == "DELETE":
            entry = application.trash_put(path)
            return JSONResponse({"id": entry.id, "path": entry.original_path.as_posix()})
        data = await request.json()
        updated = application.update(
            path,
            str(data.get("content", "")),
            title=str(data["title"]) if "title" in data else None,
            expected_sha256=data.get("expected_sha256"),
        )
        if any(key in data for key in ("title", "kind", "tags", "status", "fields")):
            updated = application.update_metadata(
                path,
                title=str(data["title"]) if "title" in data else None,
                kind=data.get("kind"),
                tags=tuple(str(item) for item in data["tags"]) if "tags" in data else None,
                status=str(data["status"]) if "status" in data else None,
                fields=dict(data["fields"]) if "fields" in data else None,
            )
        return JSONResponse(_artifact_json(updated))

    async def move(request: Request) -> Response:
        data = await request.json()
        moved = application.move(str(data["source"]), str(data["target"]))
        return JSONResponse(_artifact_json(moved))

    async def trash(request: Request) -> Response:
        if request.method == "GET":
            return JSONResponse([
                {"id": item.id, "path": item.original_path.as_posix(), "title": item.title, "deleted_at": item.deleted_at}
                for item in application.trash_entries()
            ])
        if request.method == "DELETE":
            data = await request.json()
            if data.get("confirm") is not True:
                raise ValueError("emptying Trash requires explicit confirmation")
            return JSONResponse({"removed": application.trash_empty()})
        data = await request.json()
        restored = application.trash_restore(str(data["id"]), data.get("target"))
        return JSONResponse(_artifact_json(restored))

    async def config(request: Request) -> Response:
        if request.method == "GET":
            return Response(application.config.raw(), media_type="application/toml")
        text = (await request.body()).decode("utf-8")
        application.config.save_raw(text)
        application.reindex()
        return JSONResponse({"saved": True})

    async def settings(request: Request) -> Response:
        if request.method == "GET":
            return JSONResponse(settings_payload())
        data = await request.json()
        application.config.update_user_settings(
            default_mode=str(data["default_mode"]),
            enabled_modes=tuple(str(item) for item in data["enabled_modes"]),
            categories=tuple(str(item) for item in data["categories"]),
            theme=str(data["appearance"]["theme"]),
            interface_scale=float(
                data["appearance"].get("interface_scale", 1.0)
            ),
            font_scale=float(data["appearance"]["font_scale"]),
            destinations=tuple(
                GitHubDestination.from_mapping(item)
                for item in data.get("destinations", [])
            ),
            projections=tuple(
                Projection(
                    str(item["id"]),
                    Path(str(item["target"])),
                    str(item.get("style", "full")),
                    str(item.get("title", "Scratchpad Index")),
                    tuple(ArtifactKind.parse(str(kind)) for kind in item.get("kinds", [])),
                    tuple(str(tag) for tag in item.get("tags", [])),
                )
                for item in data.get("projections", [])
            ),
            shortcuts={
                str(identity): str(value)
                for identity, value in data.get("shortcuts", {}).items()
                if str(value).strip()
            },
        )
        application.reindex()
        return JSONResponse(settings_payload())

    async def doctor(_request: Request) -> Response:
        items = application.diagnostics()
        return JSONResponse({"ok": not any(item.level == "error" for item in items), "diagnostics": [item.__dict__ for item in items]})

    async def reindex(_request: Request) -> Response:
        return JSONResponse({"changed": application.reindex()})

    def promotion_summary(item) -> dict[str, Any]:
        return {
            "id": item.id,
            "destination": item.destination.name,
            "repository": item.destination.repository,
            "state": item.state,
            "created_at": item.created_at,
            "base_branch": item.preview_base_branch,
            "branch": item.branch,
            "commit": item.publication_commit,
            "recoverable": item.state.recoverable,
            "url": item.pull_request_url,
        }

    async def promotion_collection(request: Request) -> Response:
        if request.method == "GET":
            return JSONResponse([promotion_summary(item) for item in promotions.plans()])
        data = await request.json()
        plan = promotions.prepare(data.get("paths", []), str(data["destination"]), directory=data.get("directory"))
        return JSONResponse({"id": plan.id, "state": plan.state}, status_code=201)

    async def promotion_action(request: Request) -> Response:
        identity, action = request.path_params["id"], request.path_params["action"]
        if action == "preview":
            return Response(promotions.preview(identity), media_type="text/plain")
        if action == "review" and request.method == "GET":
            plan = promotions.read(identity)
            if not plan.state.recoverable:
                return JSONResponse({"error": "publication is not incomplete"}, status_code=409)
            return JSONResponse({
                **promotion_summary(plan),
                "directory": plan.destination.directory,
                "catalog_path": plan.destination.catalog_path,
                "preserve_categories": plan.destination.catalog_preserve_categories,
                "files": [
                    {"source": item.source_path.as_posix(), "target": item.target_path.as_posix()}
                    for item in plan.files
                ],
                "preview": promotions.reviewed_preview(identity),
            })
        if action == "submit" and request.method == "POST":
            data = await request.json()
            plan = promotions.submit(identity, confirmed=data.get("confirm") is True)
            return JSONResponse(promotion_summary(plan))
        return JSONResponse({"error": "unknown promotion action"}, status_code=404)

    routes = [
        Route("/", homepage),
        Route("/assets/{name}", asset),
        Route("/api/v1/workspace", workspace),
        Route("/api/v1/artifacts", artifacts, methods=["GET", "POST"]),
        Route("/api/v1/artifacts/{path:path}", artifact, methods=["GET", "PUT", "DELETE"]),
        Route("/api/v1/move", move, methods=["POST"]),
        Route("/api/v1/trash", trash, methods=["GET", "POST", "DELETE"]),
        Route("/api/v1/config", config, methods=["GET", "PUT"]),
        Route("/api/v1/settings", settings, methods=["GET", "PUT"]),
        Route("/api/v1/maintenance/doctor", doctor),
        Route("/api/v1/maintenance/reindex", reindex, methods=["POST"]),
        Route("/api/v1/promotions", promotion_collection, methods=["GET", "POST"]),
        Route("/api/v1/promotions/{id}/{action}", promotion_action, methods=["GET", "POST"]),
    ]
    app = Starlette(routes=routes)

    async def local_security(request: Request, call_next):
        client_host = request.client.host if request.client else "127.0.0.1"
        if client_host not in {"127.0.0.1", "::1", "testclient"}:
            return JSONResponse({"error": "Scratchpad Web accepts loopback clients only"}, status_code=403)
        if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("x-scratchpad-token") != token:
            return JSONResponse({"error": "missing or invalid request token"}, status_code=403)
        try:
            return await call_next(request)
        except (FileNotFoundError, FileExistsError, KeyError, ValueError, ContentConflict, RuntimeError) as exc:
            status = 409 if isinstance(exc, (FileExistsError, ContentConflict)) else 400
            return JSONResponse({"error": str(exc)}, status_code=status)

    app.add_middleware(BaseHTTPMiddleware, dispatch=local_security)

    app.state.scratchpad_token = token
    app.state.scratchpad = application
    return app


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Simple Scratchpad local web interface")
    parser.add_argument("--root")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).expanduser().resolve() if args.root else Path.cwd().resolve()
    try:
        import uvicorn
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("The web app requires the 'web' extra: pip install 'simple-scratchpad[web]'") from exc
    uvicorn.run(create_web_app(root), host="127.0.0.1", port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
