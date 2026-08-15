#!/usr/bin/env python3
"""Capture loose notes while keeping a Scratchpad README index in sync.

The filesystem is the source of truth. README.md contains a generated view of
Markdown files that actually exist in the repository.

This interim version intentionally stays small and dependency-free while fixing
several correctness gaps in the original script:

- one managed-path rule is used by discovery, add, and move;
- hidden, excluded, and symlink-backed destinations are rejected;
- README marker order is validated;
- writes use atomic file replacement;
- ``reindex --check`` checks without modifying files;
- Unicode titles produce usable filenames;
- a simple full-text ``search`` command is available;
- ``--root`` and ``SCRATCHPAD_ROOT`` allow explicit repository selection.

Run without arguments for interactive capture:

    python scripts/capture.py

Useful commands:

    python scripts/capture.py init
    python scripts/capture.py reindex
    python scripts/capture.py reindex --check
    python scripts/capture.py list
    python scripts/capture.py search QUERY
    python scripts/capture.py move SOURCE TARGET
    python scripts/capture.py doctor

Author: Justin Guida (@jguida941)
Repository: https://github.com/jguida941/scratchpad
Version: 1.1.0-interim
"""

from __future__ import annotations

__author__ = "Justin Guida"
__version__ = "1.1.0-interim"

import argparse
from dataclasses import dataclass
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
from urllib.parse import quote, unquote


# ---------------------------------------------------------------------------
# Repository rules
# ---------------------------------------------------------------------------

INDEX_START = "<!-- SCRATCHPAD_INDEX_START -->"
INDEX_END = "<!-- SCRATCHPAD_INDEX_END -->"

# These top-level directories contain repository/tooling state rather than
# Scratchpad content. Add another name here only when Markdown under that root
# must never be treated as a note.
EXCLUDED_TOP_LEVEL = {"scripts", "tests", ".git", ".github"}

# Known categories appear in this order. Custom directories are still allowed
# and appear after these entries.
CATEGORY_ORDER = ["classes", "architecture", "research", "ideas", "misc"]

# Maps what a user can type to (storage directory, human metadata kind).
CATEGORY_ALIASES = {
    "class": ("classes", "class-note"),
    "classes": ("classes", "class-note"),
    "architecture": ("architecture", "architecture"),
    "design": ("architecture", "architecture"),
    "research": ("research", "research"),
    "idea": ("ideas", "idea"),
    "ideas": ("ideas", "idea"),
    "misc": ("misc", "misc"),
}


@dataclass(frozen=True)
class RepoContext:
    """Resolved repository locations used by every command."""

    root: Path
    readme: Path


class ProjectionUpdateError(RuntimeError):
    """The canonical file changed, but README projection refresh failed."""

    def __init__(self, changed_path: Path, operation: str, cause: Exception) -> None:
        self.changed_path = changed_path
        self.operation = operation
        self.cause = cause
        super().__init__(str(cause))


# ---------------------------------------------------------------------------
# General helpers
# ---------------------------------------------------------------------------


def get_nonempty(prompt: str) -> str:
    """Keep asking until the user enters non-whitespace text."""

    while True:
        value = input(prompt).strip()
        if value:
            return value
        print("Input cannot be empty.")


def one_line(value: str, label: str) -> str:
    """Reject embedded newlines in values used as headings or metadata."""

    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} cannot be empty")
    if "\n" in cleaned or "\r" in cleaned:
        raise ValueError(f"{label} must be one line")
    return cleaned


def resolve_context(root_argument: str | None) -> RepoContext:
    """Resolve the active Scratchpad root.

    Selection order:

    1. explicit ``--root``;
    2. ``SCRATCHPAD_ROOT`` environment variable;
    3. the parent of this script's ``scripts/`` directory.

    The explicit forms make this script useful before it becomes an installed
    package, without pretending script-relative discovery is a universal law.
    """

    supplied = root_argument or os.environ.get("SCRATCHPAD_ROOT")
    if supplied:
        root = Path(supplied).expanduser().resolve()
    else:
        root = Path(__file__).resolve().parent.parent

    if not root.exists():
        raise FileNotFoundError(f"Scratchpad root does not exist: {root}")
    if not root.is_dir():
        raise ValueError(f"Scratchpad root is not a directory: {root}")

    return RepoContext(root=root, readme=root / "README.md")


def atomic_write_text(path: Path, text: str) -> None:
    """Replace a UTF-8 text file atomically within its current directory.

    Writing to a temporary file and then using ``os.replace`` prevents an
    interrupted write from leaving half of README.md or half of a new note.
    This is atomic for one file; a note and README are still two separate files,
    so callers report projection failure honestly rather than claiming a false
    all-or-nothing transaction.
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    existing_mode = path.stat().st_mode & 0o777 if path.exists() else 0o644

    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
        text=True,
    )
    temporary = Path(temporary_name)

    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())

        try:
            os.chmod(temporary, existing_mode)
        except OSError:
            # Permission-mode changes are not meaningful on every platform.
            pass

        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def safe_relative_path(value: str, label: str = "path") -> Path:
    """Parse user text as a repository-relative path without ``..`` escape."""

    raw = value.strip()
    if not raw:
        raise ValueError(f"{label} cannot be empty")

    path = Path(raw)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{label} must stay inside the Scratchpad repository")
    if path == Path(".") or not path.parts:
        raise ValueError(f"{label} cannot be empty")

    return path


def _has_symlink_component(root: Path, relative: Path) -> Path | None:
    """Return the first symlink component in a candidate managed path."""

    current = root
    for part in relative.parts:
        current = current / part
        # is_symlink() also detects broken links, for which exists() is False.
        if current.is_symlink():
            return current
    return None


def validate_managed_path(
    context: RepoContext,
    relative: Path,
    *,
    label: str = "path",
    require_markdown: bool = False,
    allow_readme: bool = False,
) -> Path:
    """Apply the one managed-path law used by discovery and mutations.

    A command must not successfully create a note somewhere that indexing later
    refuses to see. Hidden components, excluded top-level roots, README.md, and
    symlink-backed paths are therefore rejected consistently.
    """

    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"{label} must stay inside the Scratchpad repository")
    if relative == Path(".") or not relative.parts:
        raise ValueError(f"{label} cannot be empty")
    if any(part.startswith(".") for part in relative.parts):
        raise ValueError(f"{label} cannot use hidden path components: {relative}")
    if relative.parts[0] in EXCLUDED_TOP_LEVEL:
        raise ValueError(
            f"{label} cannot use excluded top-level directory "
            f"'{relative.parts[0]}'"
        )
    if not allow_readme and relative == Path("README.md"):
        raise ValueError("README.md is the generated index owner, not a note")
    if require_markdown and relative.suffix.lower() != ".md":
        raise ValueError(f"{label} must be a Markdown (.md) path")

    symlink = _has_symlink_component(context.root, relative)
    if symlink is not None:
        raise ValueError(
            f"{label} passes through a symbolic link, which is not managed: "
            f"{symlink.relative_to(context.root)}"
        )

    resolved = (context.root / relative).resolve(strict=False)
    try:
        resolved.relative_to(context.root)
    except ValueError as exc:
        raise ValueError(f"{label} resolves outside the Scratchpad repository") from exc

    return relative


def validate_single_directory(value: str, label: str) -> str:
    """Validate a value intended to become exactly one directory name."""

    cleaned = one_line(value, label)
    path = Path(cleaned)
    if path.name != cleaned or len(path.parts) != 1:
        raise ValueError(f"{label} must be one directory name, not a path")
    if cleaned.startswith("."):
        raise ValueError(f"{label} cannot be hidden")
    if cleaned in EXCLUDED_TOP_LEVEL:
        raise ValueError(f"{label} cannot be an excluded directory name")
    return cleaned


def slugify(title: str) -> str:
    """Turn a title into a readable, Unicode-safe filename stem."""

    normalized = unicodedata.normalize("NFKC", one_line(title, "title")).casefold()
    slug = re.sub(r"[^\w]+", "-", normalized, flags=re.UNICODE)
    slug = slug.replace("_", "-")
    slug = re.sub(r"-+", "-", slug).strip("-")

    # Emoji-only or punctuation-only titles still get a stable usable filename.
    if not slug:
        digest = hashlib.sha256(title.encode("utf-8")).hexdigest()[:10]
        slug = f"note-{digest}"

    # Keep paths manageable without allowing two long titles with the same
    # prefix to collapse onto one filename.
    if len(slug) > 100:
        digest = hashlib.sha256(title.encode("utf-8")).hexdigest()[:10]
        slug = f"{slug[:88].rstrip('-')}-{digest}"

    return slug


def display_name(value: str) -> str:
    """Turn a path fragment into a readable README heading."""

    if re.fullmatch(r"[A-Za-z]{2,}\d{2,}", value):
        return value.upper()
    return value.replace("_", " ").replace("-", " ").title()


def extract_title(path: Path) -> str:
    """Use the first Markdown H1, falling back to the filename."""

    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^#\s+(.+?)\s*$", text, flags=re.MULTILINE)
    if match:
        return match.group(1).strip()
    return display_name(path.stem)


# ---------------------------------------------------------------------------
# Filesystem discovery and generated index
# ---------------------------------------------------------------------------


def note_files(context: RepoContext) -> list[Path]:
    """Discover managed Markdown notes without following symbolic links."""

    notes: list[Path] = []

    # os.walk lets us prune excluded and hidden directories before descent. It
    # also makes the no-symlink traversal rule explicit instead of depending on
    # version-specific pathlib recursion behavior.
    for current_root, directory_names, file_names in os.walk(
        context.root,
        followlinks=False,
    ):
        current = Path(current_root)
        kept_directories: list[str] = []
        for directory_name in directory_names:
            child = current / directory_name
            child_relative = child.relative_to(context.root)
            top = child_relative.parts[0] if child_relative.parts else ""

            if directory_name.startswith("."):
                continue
            if top in EXCLUDED_TOP_LEVEL:
                continue
            if child.is_symlink():
                continue
            kept_directories.append(directory_name)

        directory_names[:] = kept_directories

        for file_name in file_names:
            if not file_name.lower().endswith(".md"):
                continue

            path = current / file_name
            relative = path.relative_to(context.root)

            if relative == Path("README.md"):
                continue
            if path.is_symlink():
                continue
            if any(part.startswith(".") for part in relative.parts):
                continue
            if relative.parts and relative.parts[0] in EXCLUDED_TOP_LEVEL:
                continue
            if not path.is_file():
                continue

            notes.append(path)

    return sorted(
        notes,
        key=lambda item: item.relative_to(context.root).as_posix().casefold(),
    )


def category_sort_key(name: str | None) -> tuple[int, str]:
    """Place configured categories first and custom categories afterward."""

    if name is None:
        return (len(CATEGORY_ORDER), "")
    try:
        return (CATEGORY_ORDER.index(name), "")
    except ValueError:
        return (len(CATEGORY_ORDER) + 1, name.casefold())


def markdown_link(context: RepoContext, path: Path, title: str) -> str:
    """Build a repository-relative GitHub-compatible Markdown link."""

    relative = path.relative_to(context.root).as_posix()
    encoded = quote(relative, safe="/._-")
    label = title.replace("\\", "\\\\").replace("[", r"\[").replace("]", r"\]")
    return f"- [{label}](./{encoded})"


def build_index(context: RepoContext) -> str:
    """Generate the complete index from current managed files."""

    notes = note_files(context)
    if not notes:
        return "_No notes captured yet._"

    grouped: dict[str | None, dict[tuple[str, ...], list[Path]]] = {}

    for path in notes:
        relative = path.relative_to(context.root)
        parent_parts = relative.parent.parts
        top = parent_parts[0] if parent_parts else None
        remainder = tuple(parent_parts[1:]) if parent_parts else ()
        grouped.setdefault(top, {}).setdefault(remainder, []).append(path)

    lines: list[str] = []

    for top in sorted(grouped, key=category_sort_key):
        lines.append(f"### {'Loose Notes' if top is None else display_name(top)}")
        lines.append("")

        subgroups = grouped[top]
        direct = subgroups.get((), [])

        for path in sorted(direct, key=lambda item: extract_title(item).casefold()):
            lines.append(markdown_link(context, path, extract_title(path)))

        if direct and any(parts for parts in subgroups):
            lines.append("")

        nested = [(parts, paths) for parts, paths in subgroups.items() if parts]
        nested.sort(key=lambda item: tuple(part.casefold() for part in item[0]))

        for index, (parts, paths) in enumerate(nested):
            heading = " / ".join(display_name(part) for part in parts)
            lines.append(f"#### {heading}")
            lines.append("")

            for path in sorted(paths, key=lambda item: extract_title(item).casefold()):
                lines.append(markdown_link(context, path, extract_title(path)))

            if index != len(nested) - 1:
                lines.append("")

        lines.append("")

    return "\n".join(lines).rstrip()


def validate_index_markers(readme: str) -> tuple[int | None, int | None]:
    """Validate unique marker presence and ordering.

    Both markers may be absent on first use. If either is present, both must be
    present exactly once and START must precede END.
    """

    start_count = readme.count(INDEX_START)
    end_count = readme.count(INDEX_END)

    if start_count == 0 and end_count == 0:
        return (None, None)

    if start_count != 1 or end_count != 1:
        raise ValueError("README index markers are missing, duplicated, or malformed")

    start_position = readme.find(INDEX_START)
    end_position = readme.find(INDEX_END)
    if start_position > end_position:
        raise ValueError("README index end marker appears before the start marker")

    return (start_position, end_position)


def replace_index(readme: str, index_body: str) -> str:
    """Replace only the script-owned README section."""

    start_position, end_position = validate_index_markers(readme)

    if start_position is None or end_position is None:
        base = readme.rstrip()
        return (
            f"{base}\n\n## Index\n\n{INDEX_START}\n\n"
            f"{index_body.rstrip()}\n\n{INDEX_END}\n"
        )

    before = readme[:start_position]
    after = readme[end_position + len(INDEX_END) :]
    return (
        f"{before}{INDEX_START}\n\n{index_body.rstrip()}\n\n"
        f"{INDEX_END}{after}"
    )


def preflight_readme(context: RepoContext) -> None:
    """Reject known README ownership problems before changing a note."""

    if not context.readme.exists():
        raise FileNotFoundError(
            "README.md does not exist; run: python scripts/capture.py init"
        )
    readme = context.readme.read_text(encoding="utf-8")
    validate_index_markers(readme)


def reindex(
    context: RepoContext,
    *,
    check: bool = False,
    verbose: bool = True,
) -> bool:
    """Regenerate README.md, or check whether it is already current.

    Returns True when the generated form differs from the current file. In check
    mode no file is written.
    """

    if not context.readme.exists():
        raise FileNotFoundError(
            "README.md does not exist; run: python scripts/capture.py init"
        )

    current = context.readme.read_text(encoding="utf-8")
    updated = replace_index(current, build_index(context))
    changed = updated != current

    if check:
        if verbose:
            if changed:
                print("README.md index is stale.")
            else:
                print("README.md index is current.")
        return changed

    if changed:
        atomic_write_text(context.readme, updated)
        if verbose:
            print("Updated README.md index.")
    elif verbose:
        print("README.md index is already current.")

    return changed


# ---------------------------------------------------------------------------
# Note creation and movement
# ---------------------------------------------------------------------------


def choose_category() -> str:
    """Run the low-friction interactive category prompt."""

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
        value = get_nonempty("> ").casefold()
        if value in choices:
            return choices[value]
        if value in CATEGORY_ALIASES:
            return value
        if value in {"6", "custom"}:
            return get_nonempty("Folder path: ")
        print("Choose 1-6 or enter a category name.")


def read_pasted_body() -> str:
    """Read multiline terminal input until a line containing only ``::end``."""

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


def resolve_category(
    context: RepoContext,
    category: str,
) -> tuple[Path, str]:
    """Resolve a category to a managed folder and human metadata kind."""

    key = category.strip().casefold()
    if key in CATEGORY_ALIASES:
        folder_name, kind = CATEGORY_ALIASES[key]
        folder = Path(folder_name)
    else:
        folder = safe_relative_path(category, "category folder")
        kind = "note"

    validate_managed_path(context, folder, label="category folder")
    return (folder, kind)


def note_document(
    title: str,
    kind: str,
    body: str = "",
    course: str | None = None,
    destination: str | None = None,
) -> str:
    """Build a new Markdown note.

    The frontmatter remains intentionally small and human-readable. This interim
    script does not make those fields a second source of truth; directory path
    and H1 remain the current organization/title authorities.
    """

    metadata = [
        "---",
        f"kind: {kind}",
        f"captured: {date.today().isoformat()}",
    ]

    if course:
        metadata.append(f"course: {json.dumps(course, ensure_ascii=False)}")
    if destination:
        metadata.append(
            "possible_destination: "
            f"{json.dumps(one_line(destination, 'destination'), ensure_ascii=False)}"
        )

    metadata.extend(["---", "", f"# {one_line(title, 'title')}"])

    if body:
        metadata.extend(["", body.rstrip()])

    return "\n".join(metadata).rstrip() + "\n"


def read_body(args: argparse.Namespace) -> str:
    """Read a note body from exactly one selected source."""

    if args.stdin:
        return sys.stdin.read().rstrip()
    if args.paste:
        return read_pasted_body()
    if args.body_file:
        source = Path(args.body_file).expanduser()
        if not source.exists() or not source.is_file():
            raise FileNotFoundError(f"body file does not exist: {source}")
        return source.read_text(encoding="utf-8").rstrip()
    return ""


def add_note(context: RepoContext, args: argparse.Namespace) -> int:
    """Create one canonical note, then refresh its README projection."""

    fully_interactive = (
        args.category is None
        and args.title is None
        and not args.stdin
        and not args.paste
        and args.body_file is None
    )

    category = args.category or choose_category()
    folder, kind = resolve_category(context, category)

    course = args.course
    if folder == Path("classes"):
        course = course or get_nonempty("Course (for example CS410): ")
        course = validate_single_directory(course, "course")
        folder = folder / course
        validate_managed_path(context, folder, label="course folder")
    elif course:
        raise ValueError("--course is only valid for the classes category")

    title = one_line(args.title or get_nonempty("Title: "), "title")
    note_relative = folder / f"{slugify(title)}.md"
    validate_managed_path(
        context,
        note_relative,
        label="note path",
        require_markdown=True,
    )
    note_path = context.root / note_relative

    if note_path.exists():
        raise FileExistsError(
            f"{note_relative.as_posix()} already exists; choose another title"
        )

    # Catch malformed README ownership before creating the canonical note. This
    # avoids the most common partial-success case while preserving the rule that
    # captured user content is never silently deleted if a later write fails.
    preflight_readme(context)

    body = read_body(args)
    if fully_interactive:
        answer = input("Add the note text now? [y/N]: ").strip().casefold()
        if answer in {"y", "yes"}:
            body = read_pasted_body()

    note_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(
        note_path,
        note_document(
            title=title,
            kind=kind,
            body=body,
            course=course,
            destination=args.destination,
        ),
    )

    print(f"Created {note_relative.as_posix()}")

    try:
        reindex(context)
    except (OSError, ValueError) as exc:
        raise ProjectionUpdateError(note_relative, "created", exc) from exc

    return 0


def remove_empty_parents(context: RepoContext, start: Path) -> None:
    """Remove empty directories left by a move, never climbing above root."""

    parent = start
    while parent != context.root and parent.exists():
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


def move_note(context: RepoContext, args: argparse.Namespace) -> int:
    """Move or rename one Markdown note, then rebuild the index."""

    source_value = args.source or get_nonempty("Source note path: ")
    target_value = args.target or get_nonempty("Target folder or .md path: ")

    source_relative = safe_relative_path(source_value, "source")
    validate_managed_path(
        context,
        source_relative,
        label="source",
        require_markdown=True,
    )
    source = context.root / source_relative

    if not source.exists() or not source.is_file():
        raise FileNotFoundError(
            f"source note does not exist: {source_relative.as_posix()}"
        )

    target_input = safe_relative_path(target_value, "target")
    if target_input.suffix.lower() == ".md":
        target_relative = target_input
    else:
        validate_managed_path(context, target_input, label="target folder")
        target_relative = target_input / source.name

    validate_managed_path(
        context,
        target_relative,
        label="target",
        require_markdown=True,
    )
    target = context.root / target_relative

    if target.exists():
        raise FileExistsError(f"target already exists: {target_relative.as_posix()}")

    preflight_readme(context)
    target.parent.mkdir(parents=True, exist_ok=True)

    # Both paths are inside one repository root, so os.replace gives us an
    # atomic rename rather than a copy-then-delete move.
    os.replace(source, target)
    remove_empty_parents(context, source.parent)

    print(f"Moved {source_relative.as_posix()} -> {target_relative.as_posix()}")

    try:
        reindex(context)
    except (OSError, ValueError) as exc:
        raise ProjectionUpdateError(target_relative, "moved", exc) from exc

    return 0


# ---------------------------------------------------------------------------
# Read-only commands
# ---------------------------------------------------------------------------


def list_notes(context: RepoContext, category: str | None = None) -> int:
    """List note paths and titles, optionally restricted to one path prefix."""

    notes = note_files(context)
    if category:
        prefix = safe_relative_path(category, "category").as_posix().casefold()
        notes = [
            path
            for path in notes
            if path.relative_to(context.root).as_posix().casefold() == prefix
            or path.relative_to(context.root).as_posix().casefold().startswith(
                prefix.rstrip("/") + "/"
            )
        ]

    if not notes:
        print("No matching notes.")
        return 0

    for path in notes:
        relative = path.relative_to(context.root).as_posix()
        print(f"{relative} - {extract_title(path)}")

    return 0


def search_notes(context: RepoContext, query: str) -> int:
    """Search note paths, titles, and bodies using a simple case-insensitive scan."""

    needle = one_line(query, "query").casefold()
    matches = 0

    for path in note_files(context):
        relative = path.relative_to(context.root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        title = extract_title(path)

        path_or_title_match = needle in relative.casefold() or needle in title.casefold()
        matching_line_number: int | None = None
        matching_line = ""

        for line_number, line in enumerate(text.splitlines(), start=1):
            if needle in line.casefold():
                matching_line_number = line_number
                matching_line = line.strip()
                break

        if not path_or_title_match and matching_line_number is None:
            continue

        matches += 1
        if matching_line_number is None:
            print(f"{relative} - {title}")
        else:
            preview = matching_line[:160]
            print(f"{relative}:{matching_line_number}: {preview}")

    if matches == 0:
        print("No matches.")

    return 0


def current_index_body(readme: str) -> str | None:
    """Return the generated block when markers are valid."""

    start_position, end_position = validate_index_markers(readme)
    if start_position is None or end_position is None:
        return None

    body_start = start_position + len(INDEX_START)
    return readme[body_start:end_position].strip()


def managed_symlinks(context: RepoContext) -> list[Path]:
    """Find symbolic links located in otherwise managed parts of the tree."""

    found: list[Path] = []

    for current_root, directory_names, file_names in os.walk(
        context.root,
        followlinks=False,
    ):
        current = Path(current_root)

        for name in [*directory_names, *file_names]:
            path = current / name
            relative = path.relative_to(context.root)

            if any(part.startswith(".") for part in relative.parts):
                continue
            if relative.parts and relative.parts[0] in EXCLUDED_TOP_LEVEL:
                continue
            if path.is_symlink():
                found.append(relative)

    return sorted(found, key=lambda item: item.as_posix().casefold())


def doctor(context: RepoContext) -> int:
    """Read and validate repository consistency without modifying anything."""

    problems: list[str] = []
    warnings: list[str] = []

    if not context.readme.exists():
        problems.append("README.md is missing")
    else:
        readme = context.readme.read_text(encoding="utf-8")
        try:
            body = current_index_body(readme)
        except ValueError as exc:
            body = None
            problems.append(str(exc))

        if body is None and not problems:
            problems.append("README index markers are missing")
        elif body is not None:
            expected = build_index(context).strip()
            if body != expected:
                problems.append(
                    "README index is stale; run: "
                    "python scripts/capture.py reindex"
                )

            for encoded in re.findall(r"\]\(\./([^)]+)\)", body):
                linked = context.root / unquote(encoded)
                if not linked.exists():
                    problems.append(
                        f"README index has a broken link: {unquote(encoded)}"
                    )

    notes = note_files(context)

    seen_casefolded: dict[str, str] = {}
    for path in notes:
        relative = path.relative_to(context.root).as_posix()
        normalized = relative.casefold()
        previous = seen_casefolded.get(normalized)
        if previous is not None and previous != relative:
            problems.append(
                "Paths differ only by letter case and may collide on some systems: "
                f"{previous} / {relative}"
            )
        else:
            seen_casefolded[normalized] = relative

        text = path.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"^#\s+.+$", text, flags=re.MULTILINE):
            warnings.append(
                f"No H1 title in {relative}; the filename will be used in the index"
            )

    for relative in managed_symlinks(context):
        problems.append(
            "Managed note paths cannot use symbolic links: "
            f"{relative.as_posix()}"
        )

    for warning in warnings:
        print(f"WARNING: {warning}")

    if problems:
        for problem in problems:
            print(f"ERROR: {problem}")
        return 1

    print(f"OK: {len(notes)} note(s); README index is consistent.")
    return 0


# ---------------------------------------------------------------------------
# Repository initialization and command line
# ---------------------------------------------------------------------------


def initialize_repository(context: RepoContext, title: str | None) -> int:
    """Create a minimal README when absent, otherwise add/update its index."""

    if context.readme.exists():
        reindex(context)
        return 0

    heading = one_line(title or display_name(context.root.name) or "Scratchpad", "title")
    initial = (
        f"# {heading}\n\n"
        "A low-friction place for notes and unfinished material.\n\n"
        "## Index\n\n"
        f"{INDEX_START}\n\n"
        "_No notes captured yet._\n\n"
        f"{INDEX_END}\n"
    )
    atomic_write_text(context.readme, initial)
    print("Created README.md with a managed index section.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Define the small public CLI."""

    parser = argparse.ArgumentParser(
        description="Capture Scratchpad notes and maintain a generated README index."
    )
    parser.add_argument(
        "--root",
        help=(
            "Scratchpad repository root. Defaults to SCRATCHPAD_ROOT or the "
            "parent of scripts/."
        ),
    )
    parser.add_argument("--version", action="version", version=__version__)

    subparsers = parser.add_subparsers(dest="command")

    initialize = subparsers.add_parser("init", help="initialize README index markers")
    initialize.add_argument("--title", help="README title when creating a new file")

    add = subparsers.add_parser("add", help="create a new note")
    add.add_argument(
        "--category",
        help="classes, architecture, research, ideas, misc, or a custom folder",
    )
    add.add_argument("--course", help="single course folder for class notes")
    add.add_argument("--title", help="note title")
    add.add_argument(
        "--destination",
        help="optional human hint for a possible future repository/project",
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
    body_group.add_argument(
        "--body-file",
        help="read the note body from an existing UTF-8 text/Markdown file",
    )

    reindex_parser = subparsers.add_parser(
        "reindex",
        help="rebuild README index from files on disk",
    )
    reindex_parser.add_argument(
        "--check",
        action="store_true",
        help="exit nonzero when README is stale without modifying it",
    )

    list_parser = subparsers.add_parser("list", help="list captured Markdown notes")
    list_parser.add_argument(
        "--category",
        help="optional repository-relative directory prefix",
    )

    search = subparsers.add_parser("search", help="search note paths, titles, and text")
    search.add_argument("query", help="case-insensitive text to find")

    move = subparsers.add_parser("move", help="move a note and rebuild the index")
    move.add_argument("source", nargs="?", help="existing note path")
    move.add_argument("target", nargs="?", help="target folder or target .md path")

    subparsers.add_parser("doctor", help="check consistency without changing files")
    return parser


def main() -> int:
    if len(sys.argv) == 1:
        sys.argv.append("add")

    parser = build_parser()
    args = parser.parse_args()

    try:
        context = resolve_context(args.root)

        if args.command == "init":
            return initialize_repository(context, args.title)
        if args.command == "add":
            return add_note(context, args)
        if args.command == "reindex":
            changed = reindex(context, check=args.check)
            return 1 if args.check and changed else 0
        if args.command == "list":
            return list_notes(context, args.category)
        if args.command == "search":
            return search_notes(context, args.query)
        if args.command == "move":
            return move_note(context, args)
        if args.command == "doctor":
            return doctor(context)

        parser.print_help()
        return 0

    except ProjectionUpdateError as exc:
        print(
            f"Error: note was {exc.operation} at {exc.changed_path.as_posix()}, "
            "but README.md could not be refreshed.",
            file=sys.stderr,
        )
        print(f"Cause: {exc.cause}", file=sys.stderr)
        print(
            "The Markdown note remains the source of truth. Repair README.md, "
            "then run: python scripts/capture.py reindex",
            file=sys.stderr,
        )
        return 2
    except (FileNotFoundError, FileExistsError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
