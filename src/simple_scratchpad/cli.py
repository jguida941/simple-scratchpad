"""Command-line adapter for the shared Simple Scratchpad application.

Public command families are derived recursively from :func:`build_parser` by
the documentation tests.  Keep storage, validation, indexing, trash, and
promotion decisions in the application/core services rather than this file.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile
from typing import Any

from . import __version__
from .application import ScratchpadApplication
from .configuration import ConfigurationError
from .core import ProjectionUpdateError
from .external_process import run_external
from .github_api import GitHubApiClient, GitHubApiError, GitHubRepository
from .models import ArtifactDraft, ArtifactKind, GitHubDestination, Projection
from .promotion import PromotionError, PromotionService
from .toml_codec import dump_value


def _nonempty(prompt: str) -> str:
    while True:
        value = input(prompt).strip()
        if value:
            return value
        print("Input cannot be empty.")


def _choose_category() -> str:
    print("\nWhat are you adding?")
    print("  1. Class note")
    print("  2. Architecture/design")
    print("  3. Research")
    print("  4. Idea")
    print("  5. Misc")
    print("  6. Custom folder")
    choices = {"1": "classes", "2": "architecture", "3": "research", "4": "ideas", "5": "misc"}
    aliases = {"class", "classes", "architecture", "design", "research", "idea", "ideas", "misc"}
    while True:
        value = _nonempty("> ").casefold()
        if value in choices:
            return choices[value]
        if value in aliases:
            return value
        if value in {"6", "custom"}:
            return _nonempty("Folder path: ")
        print("Choose 1-6 or enter a category name.")


def _pasted_body() -> str:
    print("Paste text below.")
    print("Enter a line containing only ::end when finished.\n")
    lines: list[str] = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line == "::end":
            break
        lines.append(line)
    return "\n".join(lines).rstrip()


def _read_body(args: argparse.Namespace) -> str:
    if getattr(args, "stdin", False):
        return sys.stdin.read().rstrip()
    if getattr(args, "paste", False):
        return _pasted_body()
    if getattr(args, "body_file", None):
        source = Path(args.body_file).expanduser()
        if not source.is_file():
            raise FileNotFoundError(f"body file does not exist: {source}")
        return source.read_text(encoding="utf-8").rstrip()
    return ""


def _external_edit(initial: str, suffix: str) -> str:
    configured = os.environ.get("VISUAL") or os.environ.get("EDITOR")
    command = shlex.split(configured) if configured else (["notepad"] if os.name == "nt" else ["vi"])
    if not command:
        raise ValueError("VISUAL or EDITOR does not name an editor")
    with tempfile.TemporaryDirectory(prefix="scratchpad-edit-") as raw:
        temporary = Path(raw) / f"scratchpad{suffix}"
        temporary.write_text(initial, encoding="utf-8", newline="")
        result = run_external([*command, str(temporary)], check=False)
        if result.returncode != 0:
            raise OSError(f"editor exited with status {result.returncode}")
        return temporary.read_text(encoding="utf-8")


def _fields_from_args(args: argparse.Namespace, kind: ArtifactKind) -> dict[str, Any]:
    if kind is ArtifactKind.TASK:
        return {
            "priority": getattr(args, "priority", None) or "normal",
            "due": getattr(args, "due", None),
        }
    if kind is ArtifactKind.SNIPPET:
        return {
            "language": getattr(args, "language", None) or "text",
            "source": getattr(args, "source_hint", None),
            "related_path": getattr(args, "related_path", None),
        }
    if kind is ArtifactKind.RESEARCH:
        return {
            "question": getattr(args, "question", None),
            "sources": list(getattr(args, "source_url", ()) or ()),
            "related_project": getattr(args, "related_project", None),
        }
    return {}


def _cmd_init(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    if args.preset:
        changed = application.initialize(args.title, preset=args.preset)
        print("Initialized workspace configuration and catalogs." if changed else "Workspace is already initialized.")
        return 0
    existed = application.repository.readme.exists()
    changed = application.initialize(args.title)
    if not existed:
        print("Created README.md with a managed index section.")
    elif changed:
        print("Updated README.md index.")
    else:
        print("README.md index is already current.")
    return 0


def _cmd_add(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    interactive = args.category is None and args.title is None and not args.stdin and not args.paste and not args.body_file
    category = args.category or _choose_category()
    course = args.course
    if category.casefold() in {"class", "classes"} and not course:
        course = _nonempty("Course (for example CS410): ")
    title = args.title or _nonempty("Title: ")
    body = _read_body(args)
    if interactive and input("Add the text now? [y/N]: ").strip().casefold() in {"y", "yes"}:
        body = _pasted_body()
    kind = ArtifactKind.parse(args.kind)
    artifact = application.create(
        ArtifactDraft(
            category=category,
            title=title,
            body=body,
            kind=kind,
            format=args.format,
            course=course,
            destination=args.destination,
            tags=tuple(args.tag),
            status=args.status,
            fields=_fields_from_args(args, kind),
        )
    )
    print(f"Created {artifact.path.as_posix()}")
    return 0


def _cmd_show(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    artifact = application.artifact(args.path)
    if args.json:
        print(
            json.dumps(
                {
                    "id": artifact.id,
                    "path": artifact.path.as_posix(),
                    "title": artifact.title,
                    "kind": artifact.kind.value,
                    "format": artifact.format,
                    "tags": list(artifact.tags),
                    "status": artifact.status,
                    "fields": artifact.fields,
                    "sha256": artifact.sha256,
                    "content": artifact.content,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
    else:
        sys.stdout.write(artifact.content)
    return 0


def _cmd_reindex(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    changed = application.reindex(check=args.check)
    if args.check:
        print("Catalog projections are stale." if changed else "Catalog projections are current.")
        return 1 if changed else 0
    print("Updated catalog projections." if changed else "Catalog projections are already current.")
    return 0


def _artifact_filters(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "category": getattr(args, "category", None),
        "kind": getattr(args, "kind", None),
        "tags": tuple(getattr(args, "tag", ()) or ()),
        "status": getattr(args, "status", None),
    }


def _cmd_list(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    artifacts = application.artifacts(**_artifact_filters(args))
    if not artifacts:
        print("No matching notes.")
    for artifact in artifacts:
        detail = ""
        if artifact.kind is not ArtifactKind.NOTE or artifact.tags or artifact.status != "inbox":
            tags = f" tags={','.join(artifact.tags)}" if artifact.tags else ""
            detail = f" [{artifact.kind.value} status={artifact.status}{tags}]"
        print(f"{artifact.path.as_posix()} - {artifact.title}{detail}")
    return 0


def _cmd_search(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    filters = _artifact_filters(args)
    if not any(value for value in filters.values()):
        hits = application.repository.search(args.query)
        if not hits:
            print("No matches.")
        for hit in hits:
            if hit.line_number is None:
                print(f"{hit.note.path.as_posix()} - {hit.note.title}")
            else:
                print(f"{hit.note.path.as_posix()}:{hit.line_number}: {hit.line}")
        return 0
    artifacts = application.search(args.query, **filters)
    if not artifacts:
        print("No matches.")
    for artifact in artifacts:
        print(f"{artifact.path.as_posix()} - {artifact.title} [{artifact.kind.value}]")
    return 0


def _cmd_move(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    source = args.source or _nonempty("Source artifact path: ")
    target = args.target or _nonempty("Target folder or file path: ")
    moved = application.move(source, target)
    print(f"Moved {source} -> {moved.path.as_posix()}")
    return 0


def _cmd_edit(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    artifact = application.artifact(args.path)
    content_requested = args.stdin or args.body_file or not any(
        value is not None for value in (args.title, args.kind, args.status, args.tags)
    )
    if args.stdin:
        content = sys.stdin.read()
    elif args.body_file:
        source = Path(args.body_file).expanduser()
        if not source.is_file():
            raise FileNotFoundError(f"body file does not exist: {source}")
        content = source.read_text(encoding="utf-8")
    elif content_requested:
        content = _external_edit(artifact.content, artifact.path.suffix)
    else:
        content = artifact.content
    updated = application.update(
        artifact.path,
        content,
        title=args.title,
        expected_sha256=args.expect_sha256,
    )
    if any(value is not None for value in (args.title, args.kind, args.status, args.tags)):
        updated = application.update_metadata(
            artifact.path,
            title=args.title,
            kind=args.kind,
            tags=tuple(item.strip() for item in args.tags.split(",") if item.strip()) if args.tags else None,
            status=args.status,
        )
    print(f"Updated {updated.path.as_posix()}")
    return 0


def _cmd_attach(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    updated = application.attach(args.path, args.source, copy=not args.link)
    attachment = updated.fields["attachments"][-1]
    print(f"Attached {attachment['name']} to {updated.path.as_posix()} ({attachment['path']})")
    return 0


def _cmd_doctor(application: ScratchpadApplication, _args: argparse.Namespace) -> int:
    diagnostics = application.diagnostics()
    for item in diagnostics:
        print(f"{item.level.upper()}: {item.message}")
    if any(item.level == "error" for item in diagnostics):
        return 1
    print(f"OK: {len(application.artifacts())} note(s); catalogs, metadata, and trash are consistent.")
    return 0


def _cmd_trash_put(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    source = args.source or _nonempty("Artifact path to trash: ")
    entry = application.trash_put(source)
    print(f"Trashed {entry.original_path.as_posix()} as {entry.id}")
    return 0


def _cmd_trash_list(application: ScratchpadApplication, _args: argparse.Namespace) -> int:
    entries = application.trash_entries()
    if not entries:
        print("Trash is empty.")
    for entry in entries:
        print(f"{entry.id} - {entry.original_path.as_posix()} - {entry.title} - {entry.deleted_at}")
    return 0


def _cmd_trash_restore(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    restored = application.trash_restore(args.id, args.target)
    print(f"Restored {args.id} -> {restored.path.as_posix()}")
    return 0


def _cmd_trash_empty(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    if not args.yes:
        if not sys.stdin.isatty():
            raise ValueError("trash empty requires interactive confirmation or --yes")
        try:
            answer = input("Permanently remove every recoverable trash entry? Type 'empty': ").strip()
        except EOFError as exc:
            raise ValueError("trash empty requires interactive confirmation or --yes") from exc
        if answer != "empty":
            print("Trash was not emptied.")
            return 0
    count = application.trash_empty()
    print(f"Permanently removed {count} trash entr{'y' if count == 1 else 'ies'}.")
    return 0


def _cmd_config_init(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    changed = application.config.initialize(args.preset)
    application.reindex()
    print("Created scratchpad.toml." if changed else "scratchpad.toml is already valid.")
    return 0


def _cmd_config_show(application: ScratchpadApplication, _args: argparse.Namespace) -> int:
    sys.stdout.write(application.config.raw())
    return 0


def _cmd_config_get(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    print(dump_value(application.config.get(args.key)))
    return 0


def _cmd_config_set(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    application.config.set(args.key, args.value)
    application.reindex()
    print(f"Updated {args.key}.")
    return 0


def _cmd_config_unset(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    application.config.unset(args.key)
    application.reindex()
    print(f"Removed {args.key}.")
    return 0


def _cmd_config_edit(application: ScratchpadApplication, _args: argparse.Namespace) -> int:
    if not application.config.path.exists():
        application.config.initialize("personal")
    edited = _external_edit(application.config.raw(), ".toml")
    application.config.save_raw(edited)
    application.reindex()
    print("Validated and updated scratchpad.toml.")
    return 0


def _cmd_config_validate(application: ScratchpadApplication, _args: argparse.Namespace) -> int:
    application.config.load()
    print("scratchpad.toml is valid.")
    return 0


def _cmd_config_backup_list(application: ScratchpadApplication, _args: argparse.Namespace) -> int:
    backups = tuple(application.config.backups())
    if not backups:
        print("No configuration backups.")
    for path in backups:
        print(path.name)
    return 0


def _cmd_config_backup_restore(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    application.config.restore(args.name)
    application.reindex()
    print(f"Restored {args.name}.")
    return 0


def _cmd_destination_add(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    destination = GitHubDestination(
        args.name, args.repository, args.directory, args.base_branch,
        catalog_path=args.catalog_path,
        catalog_marker=args.catalog_marker,
        catalog_create=args.catalog_create,
        catalog_format=args.catalog_format,
        catalog_preserve_categories=args.preserve_categories,
    )
    application.config.add_destination(destination)
    print(f"Added GitHub destination {args.name} -> {args.repository}/{args.directory}".rstrip("/"))
    return 0


def _github_api() -> GitHubApiClient:
    return GitHubApiClient()


def _choose_github_item(label: str, items: tuple[Any, ...], render) -> Any:
    if not items:
        raise ValueError(f"GitHub returned no {label.casefold()} choices")
    print(f"\n{label}")
    for index, item in enumerate(items, start=1):
        print(f"  {index}. {render(item)}")
    while True:
        value = input("> ").strip()
        if value.isdigit() and 1 <= int(value) <= len(items):
            return items[int(value) - 1]
        print(f"Choose 1-{len(items)}.")


def _cmd_destination_browse(
    application: ScratchpadApplication,
    args: argparse.Namespace,
) -> int:
    """Create a destination from GitHub API choices, not remembered paths."""

    client = _github_api()
    account = client.account()
    repositories = tuple(
        item
        for item in client.repositories()
        if item.can_push and not item.archived
    )
    print(f"Connected to GitHub as {account.login}.")
    repository: GitHubRepository = _choose_github_item(
        "Repositories",
        repositories,
        lambda item: f"{item.full_name} ({'private' if item.private else 'public'})",
    )
    branches = client.branches(repository.full_name)
    if not branches:
        raise ValueError(f"GitHub returned no branches for {repository.full_name}")
    default_index = branches.index(repository.default_branch) if repository.default_branch in branches else 0
    ordered_branches = (
        (branches[default_index],)
        + branches[:default_index]
        + branches[default_index + 1 :]
    )
    branch = _choose_github_item("Base branches", ordered_branches, str)
    directories = client.directories(repository.full_name, branch)
    directory = _choose_github_item(
        "Destination folders",
        directories,
        lambda item: item.label,
    )
    suggested = repository.full_name.rsplit("/", 1)[-1].replace("_", "-")
    name = input(f"Destination name [{suggested}]: ").strip() or suggested
    destination = GitHubDestination(
        name,
        repository.full_name,
        directory.path,
        branch,
    )
    application.config.add_destination(destination)
    suffix = f"/{directory.path}" if directory.path else ""
    print(f"Added GitHub destination {name} -> {repository.full_name}{suffix} (base {branch})")
    return 0


def _cmd_destination_list(application: ScratchpadApplication, _args: argparse.Namespace) -> int:
    destinations = application.config.load().destinations
    if not destinations:
        print("No GitHub destinations.")
    for item in destinations:
        suffix = f"/{item.directory}" if item.directory else ""
        branch = f" (base {item.base_branch})" if item.base_branch else ""
        print(f"{item.name} - {item.repository}{suffix}{branch}")
    return 0


def _cmd_destination_remove(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    application.config.remove_destination(args.name)
    print(f"Removed GitHub destination {args.name}.")
    return 0


def _cmd_projection_add(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    projection = Projection(
        args.id,
        Path(args.target),
        args.style,
        args.title,
        tuple(ArtifactKind.parse(item) for item in args.kind),
        tuple(args.tag),
    )
    application.config.add_projection(projection)
    application.reindex()
    print(f"Added catalog projection {args.id} -> {args.target}")
    return 0


def _cmd_projection_list(application: ScratchpadApplication, _args: argparse.Namespace) -> int:
    projections = application.config.load().projections
    if not projections:
        print("No catalog projections.")
    for item in projections:
        filters = [*(kind.value for kind in item.kinds), *(f"tag:{tag}" for tag in item.tags)]
        detail = f" ({', '.join(filters)})" if filters else ""
        print(f"{item.id} - {item.target.as_posix()} - {item.style}{detail}")
    return 0


def _cmd_projection_remove(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    application.config.remove_projection(args.id)
    print(f"Removed catalog projection {args.id}; its former marker block was left untouched.")
    return 0


def _promotion_service(application: ScratchpadApplication) -> PromotionService:
    return PromotionService(application)


def _cmd_promote_prepare(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    plan = _promotion_service(application).prepare(args.paths, args.destination, directory=args.directory)
    print(f"Prepared {plan.id}. Run: scratchpad promote preview {plan.id}")
    return 0


def _cmd_promote_preview(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    sys.stdout.write(_promotion_service(application).preview(args.id))
    return 0


def _cmd_promote_submit(application: ScratchpadApplication, args: argparse.Namespace) -> int:
    if not args.yes:
        raise ValueError("promote submit requires --yes after reviewing the exact preview")
    plan = _promotion_service(application).submit(args.id, confirmed=True)
    print(f"Created draft pull request: {plan.pull_request_url}")
    return 0


def _cmd_promote_list(application: ScratchpadApplication, _args: argparse.Namespace) -> int:
    plans = _promotion_service(application).plans()
    if not plans:
        print("No promotion plans.")
    for plan in plans:
        suffix = f" - {plan.pull_request_url}" if plan.pull_request_url else ""
        if plan.state.recoverable:
            suffix += f" - {plan.branch} @ {plan.publication_commit} (resume the same plan)"
        print(f"{plan.id} - {plan.destination.name} - {plan.state}{suffix}")
    return 0


def _add_filters(parser: argparse.ArgumentParser, *, category: bool = True) -> None:
    if category:
        parser.add_argument("--category", help="optional relative directory prefix")
    parser.add_argument("--kind", choices=[item.value for item in ArtifactKind])
    parser.add_argument("--tag", action="append", default=[], help="required tag; repeatable")
    parser.add_argument("--status")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Capture, edit, organize, recover, and publish portable Markdown or plain-text artifacts."
    )
    parser.add_argument("--root", help="Scratchpad root (then SCRATCHPAD_ROOT, then current directory).")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")

    init = commands.add_parser("init", help="initialize a workspace and its catalog markers")
    init.add_argument("--title", help="README title when creating a legacy workspace")
    init.add_argument("--preset", choices=["personal", "project", "hybrid", "legacy", "none"])
    init.set_defaults(func=_cmd_init)

    add = commands.add_parser("add", help="create a note, task, snippet, or research artifact")
    add.add_argument("--category", help="configured category or a custom relative folder")
    add.add_argument("--course", help="single course folder for class notes")
    add.add_argument("--title")
    add.add_argument("--destination", help="optional future project hint stored with the artifact")
    add.add_argument("--kind", choices=[item.value for item in ArtifactKind], default="note")
    add.add_argument("--format", choices=["markdown", "text"], default="markdown")
    add.add_argument("--tag", action="append", default=[])
    add.add_argument("--status", default="inbox")
    add.add_argument("--priority", choices=["low", "normal", "high", "urgent"])
    add.add_argument("--due", help="task due date (YYYY-MM-DD recommended)")
    add.add_argument("--language", help="snippet language")
    add.add_argument("--source-hint", help="snippet source URL or description")
    add.add_argument("--related-path", help="snippet-related repository path")
    add.add_argument("--question", help="research question")
    add.add_argument("--source-url", action="append", default=[], help="research source; repeatable")
    add.add_argument("--related-project")
    body = add.add_mutually_exclusive_group()
    body.add_argument("--paste", action="store_true", help="paste until a line containing ::end")
    body.add_argument("--stdin", action="store_true", help="read content from standard input")
    body.add_argument("--body-file", help="read content from a UTF-8 file")
    add.set_defaults(func=_cmd_add)

    show = commands.add_parser("show", help="print one artifact or its structured JSON record")
    show.add_argument("path")
    show.add_argument("--json", action="store_true")
    show.set_defaults(func=_cmd_show)

    reindex = commands.add_parser("reindex", help="refresh every configured catalog projection")
    reindex.add_argument("--check", action="store_true", help="exit nonzero when stale without writing")
    reindex.set_defaults(func=_cmd_reindex)

    listing = commands.add_parser("list", help="list artifacts with optional structured filters")
    _add_filters(listing)
    listing.set_defaults(func=_cmd_list)

    search = commands.add_parser("search", help="search artifact paths, titles, text, and tags")
    search.add_argument("query")
    _add_filters(search)
    search.set_defaults(func=_cmd_search)

    move = commands.add_parser("move", help="move an artifact and refresh catalogs")
    move.add_argument("source", nargs="?")
    move.add_argument("target", nargs="?", help="target folder or matching-format file path")
    move.set_defaults(func=_cmd_move)

    edit = commands.add_parser("edit", help="edit content and optional structured metadata")
    edit.add_argument("path")
    edit.add_argument("--title")
    edit.add_argument("--kind", choices=[item.value for item in ArtifactKind])
    edit.add_argument("--status")
    edit.add_argument("--tags", help="comma-separated replacement tags")
    edit.add_argument("--expect-sha256", help="refuse a stale write")
    edit_source = edit.add_mutually_exclusive_group()
    edit_source.add_argument("--stdin", action="store_true")
    edit_source.add_argument("--body-file")
    edit.set_defaults(func=_cmd_edit)

    attach = commands.add_parser("attach", help="copy or link a file as artifact metadata")
    attach.add_argument("path", help="artifact path")
    attach.add_argument("source", help="existing attachment path")
    attach.add_argument("--link", action="store_true", help="store an absolute link instead of copying")
    attach.set_defaults(func=_cmd_attach)

    doctor = commands.add_parser("doctor", help="check catalogs, metadata, paths, and trash without writing")
    doctor.set_defaults(func=_cmd_doctor)

    trash = commands.add_parser("trash", help="manage recoverable trash")
    trash_commands = trash.add_subparsers(dest="trash_command")
    put = trash_commands.add_parser("put", help="move an artifact into recoverable trash")
    put.add_argument("source", nargs="?")
    put.set_defaults(func=_cmd_trash_put)
    trash_list = trash_commands.add_parser("list", help="list recoverable entries")
    trash_list.set_defaults(func=_cmd_trash_list)
    restore = trash_commands.add_parser("restore", help="restore a recoverable entry")
    restore.add_argument("id")
    restore.add_argument("--target", help="alternate repository-relative matching-format path")
    restore.set_defaults(func=_cmd_trash_restore)
    empty = trash_commands.add_parser("empty", help="permanently remove every trash entry")
    empty.add_argument("--yes", action="store_true", help="skip interactive destructive confirmation")
    empty.set_defaults(func=_cmd_trash_empty)

    config = commands.add_parser("config", help="inspect and safely update scratchpad.toml")
    config_commands = config.add_subparsers(dest="config_command")
    config_init = config_commands.add_parser("init", help="create a user configuration preset")
    config_init.add_argument(
        "--preset",
        choices=["personal", "project", "hybrid", "legacy", "none"],
        default="personal",
    )
    config_init.set_defaults(func=_cmd_config_init)
    config_show = config_commands.add_parser("show", help="print scratchpad.toml")
    config_show.set_defaults(func=_cmd_config_show)
    config_get = config_commands.add_parser("get", help="print one dotted configuration value")
    config_get.add_argument("key")
    config_get.set_defaults(func=_cmd_config_get)
    config_set = config_commands.add_parser("set", help="set one root or table value with validation")
    config_set.add_argument("key")
    config_set.add_argument("value", help="TOML value, or a plain string when parsing does not apply")
    config_set.set_defaults(func=_cmd_config_set)
    config_unset = config_commands.add_parser("unset", help="remove one root or table value")
    config_unset.add_argument("key")
    config_unset.set_defaults(func=_cmd_config_unset)
    config_edit = config_commands.add_parser("edit", help="edit, validate, back up, and atomically save TOML")
    config_edit.set_defaults(func=_cmd_config_edit)
    config_validate = config_commands.add_parser("validate", help="validate without changing files")
    config_validate.set_defaults(func=_cmd_config_validate)

    backup = config_commands.add_parser("backup", help="list or restore configuration backups")
    backup_commands = backup.add_subparsers(dest="backup_command")
    backup_list = backup_commands.add_parser("list", help="list newest backups first")
    backup_list.set_defaults(func=_cmd_config_backup_list)
    backup_restore = backup_commands.add_parser("restore", help="restore a named backup")
    backup_restore.add_argument("name")
    backup_restore.set_defaults(func=_cmd_config_backup_restore)

    destination = config_commands.add_parser("destination", help="manage reviewed GitHub destinations")
    destination_commands = destination.add_subparsers(dest="destination_command")
    destination_add = destination_commands.add_parser("add", help="add OWNER/REPOSITORY and directory")
    destination_add.add_argument("name")
    destination_add.add_argument("repository", help="OWNER/REPOSITORY")
    destination_add.add_argument("--directory", default="")
    destination_add.add_argument("--base-branch")
    destination_add.add_argument("--catalog-path", help="optional destination README or Markdown index")
    destination_add.add_argument("--catalog-marker", default="scratchpad", help="owned catalog marker ID")
    destination_add.add_argument("--catalog-create", action="store_true", help="allow creating the owned block")
    destination_add.add_argument("--catalog-format", choices=["both", "markdown", "text"], default="both")
    destination_add.add_argument(
        "--preserve-categories",
        action="store_true",
        help="preserve source category folders and group the catalog by them (requires --catalog-path)",
    )
    destination_add.set_defaults(func=_cmd_destination_add)
    destination_browse = destination_commands.add_parser(
        "browse",
        help="choose a repository, branch, and folder from the authenticated GitHub API",
    )
    destination_browse.set_defaults(func=_cmd_destination_browse)
    destination_list = destination_commands.add_parser("list", help="list destinations")
    destination_list.set_defaults(func=_cmd_destination_list)
    destination_remove = destination_commands.add_parser("remove", help="remove a destination")
    destination_remove.add_argument("name")
    destination_remove.set_defaults(func=_cmd_destination_remove)

    projection = config_commands.add_parser("projection", help="manage simultaneous Markdown catalogs")
    projection_commands = projection.add_subparsers(dest="projection_command")
    projection_add = projection_commands.add_parser("add", help="add a catalog or README marker block")
    projection_add.add_argument("id")
    projection_add.add_argument("target")
    projection_add.add_argument("--style", choices=["full", "summary"], default="full")
    projection_add.add_argument("--title", default="Scratchpad Index")
    projection_add.add_argument("--kind", action="append", default=[], choices=[item.value for item in ArtifactKind])
    projection_add.add_argument("--tag", action="append", default=[])
    projection_add.set_defaults(func=_cmd_projection_add)
    projection_list = projection_commands.add_parser("list", help="list catalog projections and filters")
    projection_list.set_defaults(func=_cmd_projection_list)
    projection_remove = projection_commands.add_parser("remove", help="stop updating a projection")
    projection_remove.add_argument("id")
    projection_remove.set_defaults(func=_cmd_projection_remove)

    promote = commands.add_parser("promote", help="prepare and review GitHub draft pull requests")
    promote_commands = promote.add_subparsers(dest="promote_command")
    promote_prepare = promote_commands.add_parser("prepare", help="create a recoverable promotion bundle")
    promote_prepare.add_argument("--destination", required=True)
    promote_prepare.add_argument("--directory", help="override the configured repository directory")
    promote_prepare.add_argument("paths", nargs="+")
    promote_prepare.set_defaults(func=_cmd_promote_prepare)
    promote_preview = promote_commands.add_parser("preview", help="print and bind the exact destination diff")
    promote_preview.add_argument("id")
    promote_preview.set_defaults(func=_cmd_promote_preview)
    promote_submit = promote_commands.add_parser("submit", help="create the reviewed draft pull request")
    promote_submit.add_argument("id")
    promote_submit.add_argument("--yes", action="store_true", help="confirm the exact preview was reviewed")
    promote_submit.set_defaults(func=_cmd_promote_submit)
    promote_list = promote_commands.add_parser("list", help="list recoverable promotion plans")
    promote_list.set_defaults(func=_cmd_promote_list)
    return parser


def resolve_root(explicit: str | None, default_root: str | Path | None = None) -> Path:
    supplied = explicit or os.environ.get("SCRATCHPAD_ROOT")
    if supplied:
        return Path(supplied).expanduser().resolve()
    if default_root is not None:
        return Path(default_root).expanduser().resolve()
    return Path.cwd().resolve()


def main(argv: list[str] | None = None, *, default_root: str | Path | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        arguments.append("add")
    parser = build_parser()
    args = parser.parse_args(arguments)
    if not callable(getattr(args, "func", None)):
        parser.print_help()
        return 0
    try:
        application = ScratchpadApplication(resolve_root(args.root, default_root))
        return int(args.func(application, args))
    except ProjectionUpdateError as exc:
        print(
            f"Error: artifact was {exc.operation} at {exc.changed_path.as_posix()}, "
            "but catalog projections could not be refreshed.",
            file=sys.stderr,
        )
        print(f"Cause: {exc.cause}", file=sys.stderr)
        print("The source file remains canonical. Repair the target, then run: scratchpad reindex", file=sys.stderr)
        return 2
    except (
        FileNotFoundError,
        FileExistsError,
        ConfigurationError,
        GitHubApiError,
        PromotionError,
        ValueError,
        OSError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
