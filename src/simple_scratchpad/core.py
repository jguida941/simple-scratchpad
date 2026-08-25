"""Compatibility repository API over Scratchpad's portable text storage.

This module deliberately performs no terminal I/O and never imports Qt.
Markdown and plain-text files are canonical; generated indexes are projections.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import unicodedata
import uuid

from .io_utils import atomic_write_bytes, atomic_write_text
from .configuration import ConfigurationError
from .projections import ProjectionManager

INDEX_START = "<!-- SCRATCHPAD_INDEX_START -->"
INDEX_END = "<!-- SCRATCHPAD_INDEX_END -->"
TRASH_MANIFEST_VERSION = 2
SUPPORTED_NOTE_SUFFIXES = {".md", ".txt"}

RESERVED_TOP_LEVEL = {
    ".git",
    ".github",
    ".scratchpad",
    "build",
    "contracts",
    "dist",
    "docs",
    "node_modules",
    "scripts",
    "site",
    "src",
    "tests",
}
RESERVED_ROOT_MARKDOWN = {
    "AGENTS.md",
    "CHANGELOG.md",
    "CLAUDE.md",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "LICENSE.md",
    "README.md",
    "SECURITY.md",
    "INDEX.md",
    "SUPPORT.md",
    "ROADMAP.md",
}
_RESERVED_TOP_LEVEL_CASEFOLD = {name.casefold() for name in RESERVED_TOP_LEVEL}
_RESERVED_ROOT_MARKDOWN_CASEFOLD = {name.casefold() for name in RESERVED_ROOT_MARKDOWN}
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
class CreateNoteRequest:
    category: str
    title: str
    body: str = ""
    course: str | None = None
    destination: str | None = None
    kind: str | None = None
    format: str = "markdown"
    tags: tuple[str, ...] = ()
    status: str = "inbox"
    fields: dict[str, object] | None = None


@dataclass(frozen=True)
class NoteRecord:
    path: Path
    title: str
    content: str


@dataclass(frozen=True)
class SearchHit:
    note: NoteRecord
    line_number: int | None
    line: str


@dataclass(frozen=True)
class Diagnostic:
    level: str
    message: str


@dataclass(frozen=True)
class TrashEntry:
    id: str
    original_path: Path
    deleted_at: str
    title: str
    size: int
    sha256: str
    state: str = "stored"
    restore_target: Path | None = None
    payload_name: str = "note.md"


class ProjectionUpdateError(RuntimeError):
    """A note mutation succeeded but its README projection did not."""

    def __init__(self, changed_path: Path, operation: str, cause: Exception) -> None:
        self.changed_path = changed_path
        self.operation = operation
        self.cause = cause
        super().__init__(str(cause))


def one_line(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} cannot be empty")
    if "\n" in cleaned or "\r" in cleaned:
        raise ValueError(f"{label} must be one line")
    return cleaned


def safe_relative_path(value: str | Path, label: str = "path") -> Path:
    raw = str(value).strip()
    if not raw:
        raise ValueError(f"{label} cannot be empty")
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{label} must stay inside the Scratchpad repository")
    if path == Path(".") or not path.parts:
        raise ValueError(f"{label} cannot be empty")
    return path


def slugify(title: str) -> str:
    normalized = unicodedata.normalize("NFKC", one_line(title, "title")).casefold()
    slug = re.sub(r"[^\w]+", "-", normalized, flags=re.UNICODE)
    slug = re.sub(r"-+", "-", slug.replace("_", "-")).strip("-")
    if not slug:
        slug = f"note-{hashlib.sha256(title.encode('utf-8')).hexdigest()[:10]}"
    if len(slug) > 100:
        digest = hashlib.sha256(title.encode("utf-8")).hexdigest()[:10]
        slug = f"{slug[:88].rstrip('-')}-{digest}"
    return slug


def display_name(value: str) -> str:
    if re.fullmatch(r"[A-Za-z]{2,}\d{2,}", value):
        return value.upper()
    return value.replace("_", " ").replace("-", " ").title()


def validate_index_markers(readme: str) -> tuple[int | None, int | None]:
    starts, ends = readme.count(INDEX_START), readme.count(INDEX_END)
    if starts == 0 and ends == 0:
        return None, None
    if starts != 1 or ends != 1:
        raise ValueError("README index markers are missing, duplicated, or malformed")
    start, end = readme.find(INDEX_START), readme.find(INDEX_END)
    if start > end:
        raise ValueError("README index end marker appears before the start marker")
    return start, end


def replace_index(readme: str, body: str) -> str:
    start, end = validate_index_markers(readme)
    if start is None or end is None:
        if not readme or readme.endswith("\n\n"):
            separator = ""
        elif readme.endswith("\n"):
            separator = "\n"
        else:
            separator = "\n\n"
        return f"{readme}{separator}## Index\n\n{INDEX_START}\n\n{body.rstrip()}\n\n{INDEX_END}\n"
    return f"{readme[:start]}{INDEX_START}\n\n{body.rstrip()}\n\n{INDEX_END}{readme[end + len(INDEX_END):]}"


def readme_outside_index(readme: str) -> tuple[str, str]:
    start, end = validate_index_markers(readme)
    if start is None or end is None:
        return readme, ""
    return readme[:start], readme[end + len(INDEX_END) :]


class ScratchpadRepository:
    """Filesystem repository API used identically by every front end."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        if not self.root.exists():
            raise FileNotFoundError(f"Scratchpad root does not exist: {self.root}")
        if not self.root.is_dir():
            raise ValueError(f"Scratchpad root is not a directory: {self.root}")
        self.readme = self.root / "README.md"
        self.trash_root = self.root / ".scratchpad" / "trash"
        self.projection_manager = ProjectionManager(self.root)

    def _has_symlink_component(self, relative: Path) -> Path | None:
        current = self.root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                return current
        return None

    def validate_path(
        self,
        value: str | Path,
        *,
        label: str = "path",
        require_markdown: bool = False,
        require_note: bool = False,
    ) -> Path:
        relative = safe_relative_path(value, label)
        if any(part.startswith(".") for part in relative.parts):
            raise ValueError(f"{label} cannot use hidden path components: {relative}")
        if relative.parts[0].casefold() in _RESERVED_TOP_LEVEL_CASEFOLD:
            raise ValueError(f"{label} cannot use reserved top-level directory '{relative.parts[0]}'")
        if len(relative.parts) == 1 and relative.name.casefold() in _RESERVED_ROOT_MARKDOWN_CASEFOLD:
            raise ValueError(f"{relative.name} is a reserved project document, not a note")
        if require_markdown and relative.suffix.lower() != ".md":
            raise ValueError(f"{label} must be a Markdown (.md) path")
        if require_note and relative.suffix.lower() not in SUPPORTED_NOTE_SUFFIXES:
            raise ValueError(f"{label} must be a Markdown (.md) or plain-text (.txt) path")
        symlink = self._has_symlink_component(relative)
        if symlink is not None:
            raise ValueError(
                f"{label} passes through a symbolic link, which is not managed: "
                f"{symlink.relative_to(self.root)}"
            )
        resolved = (self.root / relative).resolve(strict=False)
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise ValueError(f"{label} resolves outside the Scratchpad repository") from exc
        return relative

    def initialize(self, title: str | None = None) -> bool:
        if self.projection_manager.config.path.exists():
            return self.projection_manager.refresh(self.notes())
        if self.readme.exists():
            return self.reindex()
        heading = one_line(title or display_name(self.root.name) or "Scratchpad", "title")
        spec = self.projection_manager.specs()[0]
        body = self.projection_manager.render(spec, self.notes())
        initial = (
            f"# {heading}\n\nA low-friction place for notes and unfinished material.\n\n"
            f"## Index\n\n{INDEX_START}\n\n{body}\n\n{INDEX_END}\n"
        )
        atomic_write_text(self.readme, initial)
        return True

    def _preflight_readme(self) -> str:
        specs = self.projection_manager.specs()
        if any(spec.id == "legacy-readme" and spec.target == Path("README.md") for spec in specs) and not self.readme.exists():
            raise FileNotFoundError("README.md does not exist; run: scratchpad init")
        self.projection_manager.preflight()
        return self.readme.read_text(encoding="utf-8") if self.readme.exists() else ""

    def note_paths(self) -> list[Path]:
        found: list[Path] = []
        try:
            projection_targets = {spec.target for spec in self.projection_manager.specs()}
        except ConfigurationError:
            projection_targets = set()
        for current_raw, directory_names, file_names in os.walk(self.root, followlinks=False):
            current = Path(current_raw)
            kept: list[str] = []
            for name in directory_names:
                child = current / name
                relative = child.relative_to(self.root)
                if name.startswith(".") or relative.parts[0].casefold() in _RESERVED_TOP_LEVEL_CASEFOLD or child.is_symlink():
                    continue
                kept.append(name)
            directory_names[:] = kept
            for name in file_names:
                if Path(name).suffix.lower() not in SUPPORTED_NOTE_SUFFIXES:
                    continue
                path = current / name
                relative = path.relative_to(self.root)
                if path.is_symlink() or not path.is_file():
                    continue
                if any(part.startswith(".") for part in relative.parts):
                    continue
                if relative.parts[0].casefold() in _RESERVED_TOP_LEVEL_CASEFOLD:
                    continue
                if len(relative.parts) == 1 and relative.name.casefold() in _RESERVED_ROOT_MARKDOWN_CASEFOLD:
                    continue
                if relative in projection_targets:
                    continue
                found.append(path)
        return sorted(found, key=lambda p: p.relative_to(self.root).as_posix().casefold())

    @staticmethod
    def _extract_title(path: Path) -> str:
        text = path.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"^#\s+(.+?)\s*$", text, flags=re.MULTILINE)
        return match.group(1).strip() if match else display_name(path.stem)

    def notes(self, category: str | None = None) -> list[NoteRecord]:
        records = [
            NoteRecord(
                path=path.relative_to(self.root),
                title=self._extract_title(path),
                content=path.read_text(encoding="utf-8", errors="replace"),
            )
            for path in self.note_paths()
        ]
        if category:
            prefix = safe_relative_path(category, "category").as_posix().casefold().rstrip("/")
            records = [
                note for note in records
                if note.path.as_posix().casefold() == prefix
                or note.path.as_posix().casefold().startswith(prefix + "/")
            ]
        return records

    def search(self, query: str) -> list[SearchHit]:
        needle = one_line(query, "query").casefold()
        hits: list[SearchHit] = []
        for note in self.notes():
            line_number: int | None = None
            line = ""
            for number, candidate in enumerate(note.content.splitlines(), 1):
                if needle in candidate.casefold():
                    line_number, line = number, candidate.strip()[:160]
                    break
            if needle in note.path.as_posix().casefold() or needle in note.title.casefold() or line_number:
                hits.append(SearchHit(note, line_number, line))
        return hits

    def reindex(self, *, check: bool = False) -> bool:
        self._preflight_readme()
        return self.projection_manager.refresh(self.notes(), check=check)

    def _resolve_category(self, request: CreateNoteRequest) -> tuple[Path, str, str | None]:
        key = request.category.strip().casefold()
        if key in CATEGORY_ALIASES:
            folder_name, kind = CATEGORY_ALIASES[key]
            folder = Path(folder_name)
        else:
            folder, kind = safe_relative_path(request.category, "category folder"), "note"
        self.validate_path(folder, label="category folder")
        course = request.course
        if folder == Path("classes"):
            if not course:
                raise ValueError("course is required for the classes category")
            course = one_line(course, "course")
            if Path(course).name != course or len(Path(course).parts) != 1 or course.startswith("."):
                raise ValueError("course must be one non-hidden directory name")
            folder /= course
            self.validate_path(folder, label="course folder")
        elif course:
            raise ValueError("course is only valid for the classes category")
        return folder, kind, course

    def create(self, request: CreateNoteRequest) -> NoteRecord:
        self._preflight_readme()
        folder, kind, course = self._resolve_category(request)
        title = one_line(request.title, "title")
        requested_format = request.format.strip().casefold()
        if requested_format not in {"markdown", "text"}:
            raise ValueError("format must be markdown or text")
        suffix = ".md" if requested_format == "markdown" else ".txt"
        relative = self.validate_path(folder / f"{slugify(title)}{suffix}", label="note path", require_note=True)
        target = self.root / relative
        if target.exists():
            raise FileExistsError(f"{relative.as_posix()} already exists; choose another title")
        if requested_format == "markdown":
            requested_kind = getattr(request.kind, "value", request.kind)
            metadata = ["---", f"kind: {requested_kind or kind}", f"captured: {date.today().isoformat()}"]
            if course:
                metadata.append(f"course: {json.dumps(course, ensure_ascii=False)}")
            if request.destination:
                destination = one_line(request.destination, "destination")
                metadata.append(f"possible_destination: {json.dumps(destination, ensure_ascii=False)}")
            document = "\n".join([*metadata, "---", "", f"# {title}", "", request.body.rstrip()]).rstrip() + "\n"
        else:
            document = request.body.rstrip() + "\n" if request.body else ""
        atomic_write_text(target, document)
        try:
            self.reindex()
        except (OSError, ValueError) as exc:
            raise ProjectionUpdateError(relative, "created", exc) from exc
        return NoteRecord(relative, title, document)

    def move(self, source: str | Path, target: str | Path) -> NoteRecord:
        self._preflight_readme()
        source_relative = self.validate_path(source, label="source", require_note=True)
        source_path = self.root / source_relative
        if not source_path.is_file():
            raise FileNotFoundError(f"source note does not exist: {source_relative.as_posix()}")
        target_input = safe_relative_path(target, "target")
        target_relative = target_input if target_input.suffix.lower() in SUPPORTED_NOTE_SUFFIXES else target_input / source_path.name
        target_relative = self.validate_path(target_relative, label="target", require_note=True)
        if target_relative.suffix.lower() != source_relative.suffix.lower():
            raise ValueError("move cannot change a note's file format; edit or export it instead")
        target_path = self.root / target_relative
        if target_path.exists():
            raise FileExistsError(f"target already exists: {target_relative.as_posix()}")
        target_path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source_path, target_path)
        self._remove_empty_parents(source_path.parent)
        try:
            self.reindex()
        except (OSError, ValueError) as exc:
            raise ProjectionUpdateError(target_relative, "moved", exc) from exc
        return NoteRecord(target_relative, self._extract_title(target_path), target_path.read_text(encoding="utf-8"))

    def update(self, source: str | Path, content: str) -> NoteRecord:
        """Atomically replace one portable text artifact, then refresh projections."""

        self._preflight_readme()
        relative = self.validate_path(source, label="note", require_note=True)
        path = self.root / relative
        if not path.is_file():
            raise FileNotFoundError(f"note does not exist: {relative.as_posix()}")
        if not isinstance(content, str):
            raise TypeError("note content must be text")
        atomic_write_text(path, content)
        try:
            self.reindex()
        except (OSError, ValueError) as exc:
            raise ProjectionUpdateError(relative, "updated", exc) from exc
        return NoteRecord(relative, self._extract_title(path), content)

    def _remove_empty_parents(self, start: Path) -> None:
        parent = start
        while parent != self.root and parent.exists():
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent

    @staticmethod
    def _sha256(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def _manifest(entry: TrashEntry) -> dict[str, object]:
        data: dict[str, object] = {
            "version": TRASH_MANIFEST_VERSION,
            "id": entry.id,
            "original_path": entry.original_path.as_posix(),
            "deleted_at": entry.deleted_at,
            "title": entry.title,
            "size": entry.size,
            "sha256": entry.sha256,
            "state": entry.state,
            "payload_name": entry.payload_name,
        }
        if entry.restore_target:
            data["restore_target"] = entry.restore_target.as_posix()
        return data

    def _write_manifest(self, directory: Path, entry: TrashEntry) -> None:
        atomic_write_text(directory / "manifest.json", json.dumps(self._manifest(entry), ensure_ascii=False, indent=2, sort_keys=True) + "\n")

    def trash_put(
        self,
        source: str | Path,
        *,
        sidecars: dict[str, bytes] | None = None,
    ) -> TrashEntry:
        self._preflight_readme()
        relative = self.validate_path(source, label="source", require_note=True)
        path = self.root / relative
        if not path.is_file():
            raise FileNotFoundError(f"source note does not exist: {relative.as_posix()}")
        data = path.read_bytes()
        digest = self._sha256(data)
        timestamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        entry_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:10]}"
        payload_name = f"note{relative.suffix.lower()}"
        entry = TrashEntry(entry_id, relative, timestamp, self._extract_title(path), len(data), digest, payload_name=payload_name)
        directory = self.trash_root / entry_id
        directory.mkdir(parents=True, exist_ok=False)
        try:
            atomic_write_bytes(directory / payload_name, data)
            for name, sidecar in (sidecars or {}).items():
                if Path(name).name != name or name in {"manifest.json", payload_name}:
                    raise ValueError(f"invalid trash sidecar name: {name}")
                atomic_write_bytes(directory / name, sidecar)
                if (directory / name).read_bytes() != sidecar:
                    raise OSError(f"trash sidecar verification failed: {name}")
            self._write_manifest(directory, entry)
            if (directory / payload_name).read_bytes() != data or self._sha256((directory / payload_name).read_bytes()) != digest:
                raise OSError("trash backup verification failed")
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        path.unlink()
        self._remove_empty_parents(path.parent)
        try:
            self.reindex()
        except (OSError, ValueError) as exc:
            raise ProjectionUpdateError(relative, "moved to trash", exc) from exc
        return entry

    def _read_entry(self, directory: Path) -> TrashEntry:
        manifest = directory / "manifest.json"
        if not manifest.is_file():
            raise ValueError(f"trash entry {directory.name} is missing manifest.json")
        try:
            raw = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"trash entry {directory.name} has a corrupt manifest") from exc
        required = {"version", "id", "original_path", "deleted_at", "title", "size", "sha256", "state"}
        if not isinstance(raw, dict) or not required <= raw.keys() or raw.get("version") not in {1, TRASH_MANIFEST_VERSION}:
            raise ValueError(f"trash entry {directory.name} has an unsupported or incomplete manifest")
        if raw["id"] != directory.name:
            raise ValueError(f"trash entry {directory.name} manifest id does not match its directory")
        original = self.validate_path(str(raw["original_path"]), label="trash original path", require_note=True)
        target_raw = raw.get("restore_target")
        target = self.validate_path(str(target_raw), label="restore target", require_note=True) if target_raw else None
        if not isinstance(raw["size"], int) or raw["size"] < 0 or not re.fullmatch(r"[0-9a-f]{64}", str(raw["sha256"])):
            raise ValueError(f"trash entry {directory.name} has invalid size or checksum metadata")
        return TrashEntry(
            str(raw["id"]), original, str(raw["deleted_at"]), str(raw["title"]),
            int(raw["size"]), str(raw["sha256"]), str(raw["state"]), target,
            str(raw.get("payload_name", "note.md")),
        )

    def trash_entries(self, *, strict: bool = True) -> list[TrashEntry]:
        if not self.trash_root.exists():
            return []
        entries: list[TrashEntry] = []
        for directory in sorted(self.trash_root.iterdir(), key=lambda p: p.name):
            if not directory.is_dir():
                if strict:
                    raise ValueError(f"unexpected file in trash: {directory.name}")
                continue
            try:
                entries.append(self._read_entry(directory))
            except ValueError:
                if strict:
                    raise
        return sorted(entries, key=lambda entry: entry.deleted_at, reverse=True)

    def _verified_payload(self, entry: TrashEntry) -> bytes:
        payload = self.trash_root / entry.id / entry.payload_name
        if not payload.is_file():
            raise ValueError(f"trash entry {entry.id} is missing {entry.payload_name}")
        data = payload.read_bytes()
        if len(data) != entry.size or self._sha256(data) != entry.sha256:
            raise ValueError(f"trash entry {entry.id} payload checksum does not match its manifest")
        return data

    def trash_restore(
        self,
        entry_id: str,
        target: str | Path | None = None,
        *,
        retain_entry: bool = False,
    ) -> NoteRecord:
        self._preflight_readme()
        if not re.fullmatch(r"[A-Za-z0-9._-]+", entry_id):
            raise ValueError("trash id contains invalid characters")
        directory = self.trash_root / entry_id
        if not directory.is_dir():
            raise FileNotFoundError(f"trash entry does not exist: {entry_id}")
        entry = self._read_entry(directory)
        data = self._verified_payload(entry)
        destination = self.validate_path(target or entry.original_path, label="restore target", require_note=True)
        if destination.suffix.lower() != entry.original_path.suffix.lower():
            raise ValueError("restore target cannot change the artifact's file format")
        destination_path = self.root / destination
        if destination_path.exists():
            raise FileExistsError(f"restore target already exists: {destination.as_posix()}")
        restoring = replace(entry, state="restoring", restore_target=destination)
        self._write_manifest(directory, restoring)
        atomic_write_bytes(destination_path, data)
        if destination_path.read_bytes() != data:
            raise OSError("restored note verification failed")
        try:
            self.reindex()
        except (OSError, ValueError) as exc:
            raise ProjectionUpdateError(destination, "restored", exc) from exc
        if not retain_entry:
            self.finalize_restore(entry_id)
        return NoteRecord(destination, self._extract_title(destination_path), data.decode("utf-8", errors="replace"))

    def finalize_restore(self, entry_id: str) -> None:
        """Remove a restoring entry after every adapter-owned sidecar is safe."""

        directory = self.trash_root / entry_id
        entry = self._read_entry(directory)
        if entry.state != "restoring" or entry.restore_target is None:
            raise ValueError(f"trash entry is not awaiting restore finalization: {entry_id}")
        data = self._verified_payload(entry)
        target = self.root / entry.restore_target
        if not target.is_file() or target.read_bytes() != data:
            raise OSError(f"restored note is not verified; retained trash entry {entry_id}")
        shutil.rmtree(directory)
        self._remove_empty_parents(directory.parent)

    def trash_empty(self) -> int:
        entries = self.trash_entries(strict=True)
        for entry in entries:
            self._verified_payload(entry)
        for entry in entries:
            shutil.rmtree(self.trash_root / entry.id)
        self._remove_empty_parents(self.trash_root)
        return len(entries)

    def _managed_symlinks(self) -> list[Path]:
        found: list[Path] = []
        for current_raw, dirs, files in os.walk(self.root, followlinks=False):
            current = Path(current_raw)
            for name in [*dirs, *files]:
                path = current / name
                relative = path.relative_to(self.root)
                if any(part.startswith(".") for part in relative.parts) or relative.parts[0].casefold() in _RESERVED_TOP_LEVEL_CASEFOLD:
                    continue
                if path.is_symlink():
                    found.append(relative)
        return sorted(found, key=lambda p: p.as_posix().casefold())

    def doctor(self, *, catalog_items=None) -> list[Diagnostic]:
        diagnostics: list[Diagnostic] = []
        notes = self.notes()
        diagnostics.extend(
            Diagnostic(item.level, item.message)
            for item in self.projection_manager.diagnostics(notes if catalog_items is None else catalog_items)
        )
        seen: dict[str, str] = {}
        for note in notes:
            normalized = note.path.as_posix().casefold()
            if normalized in seen and seen[normalized] != note.path.as_posix():
                diagnostics.append(Diagnostic("error", f"Paths differ only by letter case: {seen[normalized]} / {note.path.as_posix()}"))
            seen[normalized] = note.path.as_posix()
            if note.path.suffix.lower() == ".md" and not re.search(r"^#\s+.+$", note.content, flags=re.MULTILINE):
                diagnostics.append(Diagnostic("warning", f"No H1 title in {note.path.as_posix()}; filename is used"))
        for relative in self._managed_symlinks():
            diagnostics.append(Diagnostic("error", f"Managed note paths cannot use symbolic links: {relative.as_posix()}"))
        if self.trash_root.exists():
            for item in sorted(self.trash_root.iterdir(), key=lambda p: p.name):
                if not item.is_dir():
                    diagnostics.append(Diagnostic("error", f"Unexpected file in trash: {item.name}"))
                    continue
                try:
                    entry = self._read_entry(item)
                    self._verified_payload(entry)
                    if entry.state == "restoring":
                        target = self.root / (entry.restore_target or entry.original_path)
                        detail = "restored note exists alongside its retained trash copy" if target.exists() else "restore was interrupted before the note was secured"
                        diagnostics.append(Diagnostic("error", f"Incomplete recovery for {entry.id}: {detail}"))
                    elif entry.state != "stored":
                        diagnostics.append(Diagnostic("error", f"Trash entry {entry.id} has unknown state: {entry.state}"))
                except (ValueError, OSError) as exc:
                    diagnostics.append(Diagnostic("error", str(exc)))
        return diagnostics
