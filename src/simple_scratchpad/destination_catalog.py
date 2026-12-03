"""Render a destination-owned catalog against a disposable promotion checkout."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path, PurePosixPath
import re
from typing import Callable

from .core import RESERVED_ROOT_MARKDOWN, display_name
from .models import GitHubDestination, Projection
from .projections import ProjectionManager, marker_positions, markers, replace_projection


class CatalogError(ValueError):
    pass


@dataclass(frozen=True)
class DestinationItem:
    path: Path
    title: str


def checkout_path(root: Path, relative: Path, *, directory: bool = False) -> Path:
    """Reject paths that can resolve differently across machines or leave the checkout."""
    raw = relative.as_posix()
    portable = PurePosixPath(raw)
    if (
        portable.is_absolute()
        or relative.is_absolute()
        or any(part.startswith(".") for part in portable.parts)
        or any(char in raw for char in ("\\", ":", "\r", "\n", "\x00"))
        or (not portable.parts and not directory)
    ):
        raise CatalogError(f"unsafe destination path: {raw}")
    current = root
    for part in portable.parts:
        if current.is_dir():
            matches = [child.name for child in current.iterdir() if child.name.casefold() == part.casefold()]
            if matches and matches != [part]:
                raise CatalogError(f"case-insensitive destination path collision: {raw}")
        current = current / part
        if current.is_symlink():
            raise CatalogError(f"destination path traverses a symlink: {raw}")
        if current.exists() and current != root / relative and not current.is_dir():
            raise CatalogError(f"destination parent is not a directory: {raw}")
    if current.exists() and (not current.is_dir() if directory else not current.is_file()):
        raise CatalogError(f"destination path has the wrong type: {raw}")
    return current


def catalog_bytes(
    root: Path,
    destination: GitHubDestination,
    *,
    promoted: set[Path],
    verify_existing: Callable[[Path], None],
) -> bytes:
    """Discover the destination's own notes and preserve the catalog owner's bytes."""
    if destination.catalog_path is None:
        raise CatalogError("destination catalog is not configured")
    spec = Projection(destination.catalog_marker, Path(destination.catalog_path), title="Scratchpad Index")
    target = checkout_path(root, spec.target)
    before = target.read_bytes().decode("utf-8") if target.exists() else ""
    start_marker, end_marker = markers(spec)
    start, end = marker_positions(before, start_marker, end_marker)
    relevant = [
        line.strip() for line in before.splitlines()
        if (
            ("SCRATCHPAD_PROJECTION_" in line and spec.id in line)
            or (spec.id == "legacy-readme" and "SCRATCHPAD_INDEX_" in line)
        )
    ]
    if any(line not in {start_marker, end_marker} for line in relevant):
        raise CatalogError("malformed destination catalog marker")
    if start is None:
        if not destination.catalog_create:
            raise CatalogError("catalog markers are absent; explicitly allow creating the owned block")
    else:
        if start_marker not in relevant or end_marker not in relevant:
            raise CatalogError("catalog markers must appear on separate lines")
        owned = before[start + len(start_marker):end]
        if re.search(r"SCRATCHPAD_(?:PROJECTION|INDEX)_(?:START|END)", owned):
            raise CatalogError("overlapping destination catalog markers")

    scope = checkout_path(root, Path(destination.directory), directory=True)
    if not scope.is_dir():
        raise CatalogError("configured note directory does not exist")
    extensions = {
        "both": {".md", ".txt"},
        "markdown": {".md"},
        "text": {".txt"},
    }[destination.catalog_format]
    reserved = {name.casefold() for name in RESERVED_ROOT_MARKDOWN}
    items: list[DestinationItem] = []
    seen: set[str] = set()
    for directory, dirs, names in os.walk(scope, followlinks=False):
        parent = Path(directory)
        dirs[:] = sorted(name for name in dirs if not name.startswith("."))
        for name in dirs:
            checkout_path(root, (parent / name).relative_to(root), directory=True)
        for name in sorted(names):
            path = parent / name
            relative = path.relative_to(root)
            if (
                name.startswith(".")
                or name.casefold() in reserved
                or relative == spec.target
                or path.suffix.lower() not in extensions
            ):
                continue
            key = relative.as_posix().casefold()
            if key in seen:
                raise CatalogError(f"case-insensitive catalog entry collision: {relative.as_posix()}")
            seen.add(key)
            checkout_path(root, relative)
            if relative not in promoted:
                verify_existing(relative)
            text = path.read_bytes().decode("utf-8")
            # Existing generated catalogs are not source notes.
            if re.search(r"SCRATCHPAD_(?:PROJECTION|INDEX)_(?:START|END)", text):
                continue
            heading = re.search(r"^#\s+(.+?)\s*$", text, flags=re.MULTILINE)
            title = heading.group(1).strip() if heading else display_name(path.stem)
            items.append(DestinationItem(relative, title))
    group_root = Path(destination.directory) if destination.catalog_preserve_categories else None
    rendered = ProjectionManager(root).render(spec, items, group_root=group_root)
    return replace_projection(before, spec, rendered).encode("utf-8")
