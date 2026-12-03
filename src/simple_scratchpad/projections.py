"""Configurable Markdown catalog projections with strict byte ownership."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import posixpath
import re
from typing import Iterable, Protocol
from urllib.parse import quote, unquote

from .configuration import ConfigStore, ConfigurationError
from .io_utils import atomic_write_text
from .models import ArtifactKind, Projection


LEGACY_START = "<!-- SCRATCHPAD_INDEX_START -->"
LEGACY_END = "<!-- SCRATCHPAD_INDEX_END -->"


class CatalogItem(Protocol):
    path: Path
    title: str


@dataclass(frozen=True)
class ProjectionDiagnostic:
    level: str
    message: str


def markers(spec: Projection) -> tuple[str, str]:
    if spec.id == "legacy-readme" and spec.target == Path("README.md"):
        return LEGACY_START, LEGACY_END
    return (
        f"<!-- SCRATCHPAD_PROJECTION_START:{spec.id} -->",
        f"<!-- SCRATCHPAD_PROJECTION_END:{spec.id} -->",
    )


def _read_utf8(path: Path, *, errors: str = "strict") -> str:
    """Decode without text-mode newline translation so owner bytes round-trip."""

    return path.read_bytes().decode("utf-8", errors=errors)


def _line_ending(text: str) -> str:
    match = re.search(r"\r\n|\r|\n", text)
    return match.group(0) if match else "\n"


def marker_positions(text: str, start_marker: str, end_marker: str) -> tuple[int | None, int | None]:
    starts, ends = text.count(start_marker), text.count(end_marker)
    if starts == 0 and ends == 0:
        return None, None
    if starts != 1 or ends != 1:
        raise ValueError(f"projection markers for {start_marker} are missing, duplicated, or malformed")
    start, end = text.find(start_marker), text.find(end_marker)
    if start > end:
        raise ValueError(f"projection end marker appears before its start marker: {start_marker}")
    return start, end


def replace_projection(text: str, spec: Projection, body: str) -> str:
    """Replace only one declared marker region, preserving every owner byte."""

    start_marker, end_marker = markers(spec)
    start, end = marker_positions(text, start_marker, end_marker)
    newline = _line_ending(text)
    normalized_body = body.rstrip().replace("\r\n", "\n").replace("\r", "\n")
    rendered_body = normalized_body.replace("\n", newline)
    rendered = f"{start_marker}{newline}{newline}{rendered_body}{newline}{newline}{end_marker}"
    if start is not None and end is not None:
        return f"{text[:start]}{rendered}{text[end + len(end_marker):]}"
    separator = "" if not text or text.endswith(newline * 2) else (newline if text.endswith(newline) else newline * 2)
    heading = f"## {spec.title}{newline}{newline}"
    return f"{text}{separator}{heading}{rendered}{newline}"


class ProjectionManager:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.config = ConfigStore(self.root)

    def specs(self) -> tuple[Projection, ...]:
        if not self.config.path.exists():
            return (Projection("legacy-readme", Path("README.md")),)
        return self.config.load().projections

    def _target(self, spec: Projection) -> Path:
        target = (self.root / spec.target).resolve(strict=False)
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise ConfigurationError(f"projection target escapes the workspace: {spec.target}") from exc
        return target

    def preflight(self) -> None:
        for spec in self.specs():
            target = self._target(spec)
            if target.exists():
                if not target.is_file():
                    raise ValueError(f"projection target is not a file: {spec.target.as_posix()}")
                start, end = markers(spec)
                marker_positions(_read_utf8(target), start, end)

    @staticmethod
    def _matches(item: CatalogItem, spec: Projection) -> bool:
        if spec.kinds:
            raw_kind = getattr(item, "kind", ArtifactKind.NOTE)
            kind = raw_kind if isinstance(raw_kind, ArtifactKind) else ArtifactKind.parse(str(raw_kind))
            if kind not in spec.kinds:
                return False
        if spec.tags:
            tags = set(getattr(item, "tags", ()))
            if not set(spec.tags) <= tags:
                return False
        return True

    def render(
        self,
        spec: Projection,
        items: Iterable[CatalogItem],
        *,
        group_root: Path | None = None,
    ) -> str:
        """Render links relative to the catalog; optionally group within a note root."""

        def group(item: CatalogItem) -> str:
            path = item.path if group_root is None else item.path.relative_to(group_root)
            if len(path.parts) > 1:
                return path.parts[0]
            return "Loose Notes" if group_root is None else "Uncategorized (root files)"

        def sort_key(item: CatalogItem) -> tuple[str, ...]:
            if group_root is None:
                return (item.path.parent.as_posix().casefold(), item.title.casefold())
            category = group(item)
            return (
                category.casefold(), category,
                item.path.parent.as_posix().casefold(), item.title.casefold(),
                item.path.as_posix(),
            )

        selected = sorted(
            (item for item in items if self._matches(item, spec)),
            key=sort_key,
        )
        if spec.style == "summary":
            selected = selected[:8]
        if not selected:
            return "_No matching notes._" if spec.kinds or spec.tags else "_No notes captured yet._"
        base = spec.target.parent.as_posix()
        lines: list[str] = []
        current_group: str | None = None
        for item in selected:
            category = group(item)
            if category != current_group:
                if lines:
                    lines.append("")
                heading = (
                    "Uncategorized"
                    if group_root is not None and len(item.path.relative_to(group_root).parts) == 1
                    else category.replace("-", " ").title()
                )
                lines.extend([f"### {heading}", ""])
                current_group = category
            relative = posixpath.relpath(item.path.as_posix(), base or ".")
            encoded = quote(relative, safe="/._-")
            label = item.title.replace("\\", "\\\\").replace("[", r"\[").replace("]", r"\]")
            lines.append(f"- [{label}]({encoded})")
        return "\n".join(lines).rstrip()

    def refresh(self, items: Iterable[CatalogItem], *, check: bool = False) -> bool:
        materialized = tuple(items)
        self.preflight()
        changed = False
        for spec in self.specs():
            target = self._target(spec)
            current = _read_utf8(target) if target.exists() else ""
            updated = replace_projection(current, spec, self.render(spec, materialized))
            if updated == current:
                continue
            changed = True
            if not check:
                atomic_write_text(target, updated)
        return changed

    def diagnostics(self, items: Iterable[CatalogItem]) -> list[ProjectionDiagnostic]:
        materialized = tuple(items)
        diagnostics: list[ProjectionDiagnostic] = []
        try:
            for spec in self.specs():
                target = self._target(spec)
                if not target.is_file():
                    diagnostics.append(ProjectionDiagnostic("error", f"projection target is missing: {spec.target.as_posix()}"))
                    continue
                text = _read_utf8(target, errors="replace")
                start_marker, end_marker = markers(spec)
                start, end = marker_positions(text, start_marker, end_marker)
                if start is None or end is None:
                    diagnostics.append(ProjectionDiagnostic("error", f"projection markers are missing: {spec.target.as_posix()}#{spec.id}"))
                    continue
                if replace_projection(text, spec, self.render(spec, materialized)) != text:
                    diagnostics.append(ProjectionDiagnostic("error", f"projection is stale: {spec.target.as_posix()}#{spec.id}"))
                body = text[start + len(start_marker):end]
                for encoded in re.findall(r"\]\(([^)]+)\)", body):
                    linked = (target.parent / unquote(encoded)).resolve(strict=False)
                    if not linked.exists():
                        diagnostics.append(ProjectionDiagnostic("error", f"projection has a broken link: {spec.target.as_posix()} -> {unquote(encoded)}"))
        except (ConfigurationError, OSError, UnicodeError, ValueError) as exc:
            diagnostics.append(ProjectionDiagnostic("error", str(exc)))
        return diagnostics
