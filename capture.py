#!/usr/bin/env python3
"""Capture loose notes while keeping the Scratchpad README index in sync.

The filesystem is the source of truth. The README index is generated from
the Markdown files that actually exist in the repository.

This lets me quickly capture notes without having to stop and manually create
directories, organize files, or update the README index.

Run without arguments for the interactive add flow:

    python scripts/capture.py

Other commands:

    python scripts/capture.py reindex
    python scripts/capture.py list
    python scripts/capture.py move SOURCE TARGET
    python scripts/capture.py doctor

Author: Justin Guida (@jguida941)
Repository: https://github.com/jguida941/scratchpad
Version: 1.0.0
"""

from __future__ import annotations

__author__ = "Justin Guida"
__version__ = "1.0.0"

import argparse
from datetime import date
import json
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import quote, unquote
from urllib.parse import quote, unquote

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
README_PATH = ROOT_DIR / "README.md"

INDEX_START = "<!-- SCRATCHPAD_INDEX_START -->"
INDEX_END = "<!-- SCRATCHPAD_INDEX_END -->"

EXCLUDED_TOP_LEVEL = {"scripts", ".git", ".github"}
CATEGORY_ORDER = ["classes", "architecture", "research", "ideas", "misc"]
CATEGORY_ALIASES = {
    "class": ("classes", "class-note"),
    "classes": ("classes", "class-note"),
    "architecture": ("architecture", "architecture"),
    "research": ("research", "research"),
    "idea": ("ideas", "idea"),
    "ideas": ("ideas", "idea"),
    "misc": ("misc", "misc"),
}


def get_nonempty(prompt: str) -> str:
    while True:
        value = input(prompt).strip()
        if value:
            return value
        print("Input cannot be empty.")


def safe_relative_path(value: str, label: str = "path") -> Path:
    path = Path(value.strip())
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{label} must stay inside the scratchpad repository")
    if not path.parts or path == Path("."):
        raise ValueError(f"{label} cannot be empty")
    return path


def slugify(title: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", title.strip().lower()).strip("-")
    if not slug:
        raise ValueError("title does not contain anything usable for a filename")
    return slug


def display_name(value: str) -> str:
    if re.fullmatch(r"[A-Za-z]{2,}\d{2,}", value):
        return value.upper()
    return value.replace("_", " ").replace("-", " ").title()


def extract_title(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^#\s+(.+?)\s*$", text, flags=re.MULTILINE)
    if match:
        return match.group(1).strip()
    return display_name(path.stem)


def note_files() -> list[Path]:
    notes: list[Path] = []
    for path in ROOT_DIR.rglob("*.md"):
        rel = path.relative_to(ROOT_DIR)
        if rel == Path("README.md"):
            continue
        if any(part.startswith(".") for part in rel.parts):
            continue
        if rel.parts and rel.parts[0] in EXCLUDED_TOP_LEVEL:
            continue
        notes.append(path)
    return sorted(notes, key=lambda p: p.relative_to(ROOT_DIR).as_posix().lower())


def category_sort_key(name: str | None) -> tuple[int, str]:
    if name is None:
        return (len(CATEGORY_ORDER), "")
    try:
        return (CATEGORY_ORDER.index(name), "")
    except ValueError:
        return (len(CATEGORY_ORDER) + 1, name.lower())


def markdown_link(path: Path, title: str) -> str:
    rel = path.relative_to(ROOT_DIR).as_posix()
    encoded = quote(rel, safe="/._-")
    label = title.replace("[", r"\[").replace("]", r"\]")
    return f"- [{label}](./{encoded})"


def build_index() -> str:
    notes = note_files()
    if not notes:
        return "_No notes captured yet._"

    grouped: dict[str | None, dict[tuple[str, ...], list[Path]]] = {}
    for path in notes:
        rel = path.relative_to(ROOT_DIR)
        parent_parts = rel.parent.parts
        top = parent_parts[0] if parent_parts else None
        remainder = tuple(parent_parts[1:]) if parent_parts else ()
        grouped.setdefault(top, {}).setdefault(remainder, []).append(path)

    lines: list[str] = []

    for top in sorted(grouped, key=category_sort_key):
        lines.append(f"### {'Loose Notes' if top is None else display_name(top)}")
        lines.append("")

        subgroups = grouped[top]
        direct = subgroups.get((), [])
        for path in sorted(direct, key=lambda p: extract_title(p).lower()):
            lines.append(markdown_link(path, extract_title(path)))

        if direct and any(parts for parts in subgroups):
            lines.append("")

        nested = [(parts, paths) for parts, paths in subgroups.items() if parts]
        nested.sort(key=lambda item: tuple(part.lower() for part in item[0]))

        for index, (parts, paths) in enumerate(nested):
            heading = " / ".join(display_name(part) for part in parts)
            lines.append(f"#### {heading}")
            lines.append("")
            for path in sorted(paths, key=lambda p: extract_title(p).lower()):
                lines.append(markdown_link(path, extract_title(path)))
            if index != len(nested) - 1:
                lines.append("")

        lines.append("")

    return "\n".join(lines).rstrip()


def replace_index(readme: str, index_body: str) -> str:
    start_count = readme.count(INDEX_START)
    end_count = readme.count(INDEX_END)

    if start_count == 0 and end_count == 0:
        base = readme.rstrip()
        return (
            f"{base}\n\n## Index\n\n{INDEX_START}\n\n"
            f"{index_body.rstrip()}\n\n{INDEX_END}\n"
        )

    if start_count != 1 or end_count != 1:
        raise ValueError("README index markers are missing, duplicated, or malformed")

    before, rest = readme.split(INDEX_START, 1)
    _, after = rest.split(INDEX_END, 1)
    return (
        f"{before}{INDEX_START}\n\n{index_body.rstrip()}\n\n"
        f"{INDEX_END}{after}"
    )


def reindex(verbose: bool = True) -> bool:
    if not README_PATH.exists():
        raise FileNotFoundError("README.md does not exist")

    current = README_PATH.read_text(encoding="utf-8")
    updated = replace_index(current, build_index())
    changed = updated != current

    if changed:
        README_PATH.write_text(updated, encoding="utf-8")
        if verbose:
            print("Updated README.md index.")
    elif verbose:
        print("README.md index is already current.")

    return changed


def choose_category() -> str:
    print("\nWhat are you adding?")
    print("  1. Class note")
    print("  2. Architecture/design")
    print("  3. Research")
    print("  4. Idea")
    print("  5. Misc")
    print("  6. Custom folder")

    choices = {
        "1": "classes",
        "2": "architecture",
        "3": "research",
        "4": "ideas",
        "5": "misc",
    }

    while True:
        value = get_nonempty("> ").lower()
        if value in choices:
            return choices[value]
        if value in CATEGORY_ALIASES:
            return value
        if value in {"6", "custom"}:
            return get_nonempty("Folder path: ")
        print("Choose 1-6 or enter a category name.")


def read_pasted_body() -> str:
    print("Paste note text below.")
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


def resolve_category(category: str) -> tuple[Path, str]:
    key = category.strip().lower()
    if key in CATEGORY_ALIASES:
        folder, kind = CATEGORY_ALIASES[key]
        return Path(folder), kind
    return safe_relative_path(category, "category folder"), "note"


def note_document(
    title: str,
    kind: str,
    body: str = "",
    course: str | None = None,
    destination: str | None = None,
) -> str:
    metadata = [
        "---",
        f"kind: {kind}",
        f"captured: {date.today().isoformat()}",
    ]
    if course:
        metadata.append(f"course: {json.dumps(course, ensure_ascii=False)}")
    if destination:
        metadata.append(
            f"possible_destination: {json.dumps(destination, ensure_ascii=False)}"
        )
    metadata.extend(["---", "", f"# {title}"])

    if body:
        metadata.extend(["", body.rstrip()])

    return "\n".join(metadata).rstrip() + "\n"


def add_note(args: argparse.Namespace) -> int:
    interactive = args.category is None and args.title is None
    category = args.category or choose_category()
    folder, kind = resolve_category(category)

    course = args.course
    if folder == Path("classes"):
        course = course or get_nonempty("Course (for example CS410): ")
        folder = folder / safe_relative_path(course, "course")
    elif course:
        raise ValueError("--course is only valid for the classes category")

    title = args.title or get_nonempty("Title: ")
    note_path = ROOT_DIR / folder / f"{slugify(title)}.md"

    if note_path.exists():
        raise FileExistsError(
            f"{note_path.relative_to(ROOT_DIR)} already exists; choose another title"
        )

    body = ""
    if args.stdin:
        body = sys.stdin.read().rstrip()
    elif args.paste:
        body = read_pasted_body()
    elif interactive:
        answer = input("Add the note text now? [y/N]: ").strip().lower()
        if answer in {"y", "yes"}:
            body = read_pasted_body()

    note_path.parent.mkdir(parents=True, exist_ok=True)
    note_path.write_text(
        note_document(
            title=title,
            kind=kind,
            body=body,
            course=course,
            destination=args.destination,
        ),
        encoding="utf-8",
    )

    print(f"Created {note_path.relative_to(ROOT_DIR).as_posix()}")
    reindex()
    return 0


def list_notes() -> int:
    notes = note_files()
    if not notes:
        print("No notes captured yet.")
        return 0

    for path in notes:
        rel = path.relative_to(ROOT_DIR).as_posix()
        print(f"{rel} - {extract_title(path)}")
    return 0


def move_note(args: argparse.Namespace) -> int:
    source_value = args.source or get_nonempty("Source note path: ")
    target_value = args.target or get_nonempty("Target folder or .md path: ")

    source_rel = safe_relative_path(source_value, "source")
    target_rel = safe_relative_path(target_value, "target")
    source = ROOT_DIR / source_rel

    if not source.exists() or not source.is_file():
        raise FileNotFoundError(f"source note does not exist: {source_rel.as_posix()}")
    if source.suffix.lower() != ".md" or source == README_PATH:
        raise ValueError("source must be a Markdown note, not README.md")

    target = ROOT_DIR / (
        target_rel if target_rel.suffix.lower() == ".md" else target_rel / source.name
    )

    if target.exists():
        raise FileExistsError(f"target already exists: {target.relative_to(ROOT_DIR)}")

    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(target))

    parent = source.parent
    while parent != ROOT_DIR and parent.exists():
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent

    print(
        f"Moved {source_rel.as_posix()} -> "
        f"{target.relative_to(ROOT_DIR).as_posix()}"
    )
    reindex()
    return 0


def index_body_from_readme(readme: str) -> str | None:
    if readme.count(INDEX_START) != 1 or readme.count(INDEX_END) != 1:
        return None
    _, rest = readme.split(INDEX_START, 1)
    body, _ = rest.split(INDEX_END, 1)
    return body.strip()


def doctor() -> int:
    problems: list[str] = []
    warnings: list[str] = []

    if not README_PATH.exists():
        problems.append("README.md is missing")
    else:
        readme = README_PATH.read_text(encoding="utf-8")
        body = index_body_from_readme(readme)

        if body is None:
            problems.append("README index markers are missing, duplicated, or malformed")
        else:
            expected = build_index().strip()
            if body != expected:
                problems.append(
                    "README index is stale; run: python scripts/capture.py reindex"
                )

            for encoded in re.findall(r"\]\(\./([^)]+)\)", body):
                linked = ROOT_DIR / unquote(encoded)
                if not linked.exists():
                    problems.append(f"README index has a broken link: {unquote(encoded)}")

    for path in note_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"^#\s+.+$", text, flags=re.MULTILINE):
            warnings.append(
                f"No H1 title in {path.relative_to(ROOT_DIR).as_posix()}; "
                "the filename will be used in the index"
            )

    for warning in warnings:
        print(f"WARNING: {warning}")

    if problems:
        for problem in problems:
            print(f"ERROR: {problem}")
        return 1

    print(f"OK: {len(note_files())} note(s); README index is consistent.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Capture Scratchpad notes and regenerate the README index."
    )
    subparsers = parser.add_subparsers(dest="command")

    add = subparsers.add_parser("add", help="create a new note")
    add.add_argument(
        "--category",
        help="classes, architecture, research, ideas, misc, or a custom folder",
    )
    add.add_argument("--course", help="course folder when category is classes")
    add.add_argument("--title", help="note title")
    add.add_argument(
        "--destination",
        help="optional repo/project this note may eventually belong to",
    )
    body_group = add.add_mutually_exclusive_group()
    body_group.add_argument(
        "--paste",
        action="store_true",
        help="paste a multiline body and finish with a line containing ::end",
    )
    body_group.add_argument(
        "--stdin",
        action="store_true",
        help="read the note body from standard input",
    )

    subparsers.add_parser("reindex", help="rebuild README index from files on disk")
    subparsers.add_parser("list", help="list captured Markdown notes")

    move = subparsers.add_parser("move", help="move a note and rebuild the index")
    move.add_argument("source", nargs="?", help="existing note path")
    move.add_argument("target", nargs="?", help="target folder or target .md path")

    subparsers.add_parser("doctor", help="check index consistency and broken links")
    return parser


def main() -> int:
    if len(sys.argv) == 1:
        sys.argv.append("add")

    parser = build_parser()
    args = parser.parse_args()

    try:
        if args.command == "add":
            return add_note(args)
        if args.command == "reindex":
            reindex()
            return 0
        if args.command == "list":
            return list_notes()
        if args.command == "move":
            return move_note(args)
        if args.command == "doctor":
            return doctor()

        parser.print_help()
        return 0
    except (FileNotFoundError, FileExistsError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
