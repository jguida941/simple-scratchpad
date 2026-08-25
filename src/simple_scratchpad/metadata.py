"""Portable per-artifact metadata stored separately from user-authored text."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import re
import uuid
from typing import Any

from .io_utils import atomic_write_text
from .models import ArtifactKind, ArtifactRecord
from .toml_codec import dumps, loads


METADATA_SCHEMA = 1
_IDENTIFIER = re.compile(r"[0-9a-f]{32}")
_FALLBACK_NAMESPACE = uuid.UUID("a8df90e0-6fc6-42a3-98bf-b77c5849c86a")


@dataclass(frozen=True)
class MetadataEntry:
    id: str
    path: Path
    title: str
    kind: ArtifactKind
    format: str
    tags: tuple[str, ...]
    status: str
    fields: dict[str, Any]


class MetadataError(ValueError):
    pass


def fallback_id(path: Path) -> str:
    """Return a stable ID for an unadopted file without writing metadata."""

    return uuid.uuid5(_FALLBACK_NAMESPACE, path.as_posix()).hex


def _omit_optional_values(value: Any) -> Any:
    """Project Python optionals into TOML's value model.

    Mode forms naturally represent an omitted due date, source, or related
    project as ``None``. TOML has no null value, so optional mapping entries are
    absent on disk and null list items are discarded before serialization.
    """

    if isinstance(value, dict):
        return {
            str(key): _omit_optional_values(item)
            for key, item in value.items()
            if item is not None
        }
    if isinstance(value, (list, tuple)):
        return [_omit_optional_values(item) for item in value if item is not None]
    return value


class MetadataStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.directory = self.root / ".scratchpad" / "meta"

    def _path(self, identity: str) -> Path:
        if not _IDENTIFIER.fullmatch(identity):
            raise MetadataError("artifact id must be 32 lowercase hexadecimal characters")
        return self.directory / f"{identity}.toml"

    def read(self, path: Path) -> MetadataEntry | None:
        relative = Path(path)
        matches = [item for item in self.entries(strict=False) if item.path == relative]
        if len(matches) > 1:
            raise MetadataError(f"multiple metadata records claim {relative.as_posix()}")
        return matches[0] if matches else None

    def entries(self, *, strict: bool = True) -> tuple[MetadataEntry, ...]:
        if not self.directory.exists():
            return ()
        entries: list[MetadataEntry] = []
        for path in sorted(self.directory.glob("*.toml")):
            try:
                document = loads(path.read_text(encoding="utf-8"))
                required = {"schema", "id", "path", "title", "kind", "format", "tags", "status"}
                if not isinstance(document, dict) or not required <= document.keys():
                    raise MetadataError(f"metadata {path.name} is incomplete")
                identity = str(document["id"])
                if document["schema"] != METADATA_SCHEMA or identity != path.stem or not _IDENTIFIER.fullmatch(identity):
                    raise MetadataError(f"metadata {path.name} has an unsupported schema or mismatched id")
                relative = Path(str(document["path"]))
                if relative.is_absolute() or ".." in relative.parts or relative == Path("."):
                    raise MetadataError(f"metadata {path.name} has an unsafe artifact path")
                entries.append(
                    MetadataEntry(
                        identity,
                        relative,
                        str(document["title"]),
                        ArtifactKind.parse(str(document["kind"])),
                        str(document["format"]),
                        tuple(str(item) for item in document["tags"]),
                        str(document["status"]),
                        dict(document.get("fields", {})),
                    )
                )
            except Exception as exc:
                if strict:
                    if isinstance(exc, MetadataError):
                        raise
                    raise MetadataError(f"metadata {path.name} is corrupt: {exc}") from exc
        return tuple(entries)

    def write(
        self,
        *,
        path: Path,
        title: str,
        kind: ArtifactKind,
        format: str,
        tags: tuple[str, ...] = (),
        status: str = "inbox",
        fields: dict[str, Any] | None = None,
        identity: str | None = None,
    ) -> MetadataEntry:
        existing = self.read(path)
        identity = identity or (existing.id if existing else uuid.uuid4().hex)
        portable_fields = _omit_optional_values(dict(fields or {}))
        entry = MetadataEntry(
            identity,
            Path(path),
            title,
            kind,
            format,
            tuple(dict.fromkeys(tags)),
            status,
            portable_fields,
        )
        document: dict[str, Any] = {
            "schema": METADATA_SCHEMA,
            "id": entry.id,
            "path": entry.path.as_posix(),
            "title": entry.title,
            "kind": entry.kind.value,
            "format": entry.format,
            "tags": list(entry.tags),
            "status": entry.status,
        }
        if entry.fields:
            document["fields"] = entry.fields
        atomic_write_text(self._path(identity), dumps(document))
        return entry

    def rebind(self, source: Path, target: Path) -> MetadataEntry | None:
        entry = self.read(source)
        if entry is None:
            return None
        return self.write(
            path=target,
            title=entry.title,
            kind=entry.kind,
            format=entry.format,
            tags=entry.tags,
            status=entry.status,
            fields=entry.fields,
            identity=entry.id,
        )

    def remove(self, path: Path) -> MetadataEntry | None:
        entry = self.read(path)
        if entry:
            self._path(entry.id).unlink(missing_ok=True)
        return entry

    def artifact(self, path: Path, title: str, content: str) -> ArtifactRecord:
        entry = self.read(path)
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if entry is None:
            return ArtifactRecord(
                id=fallback_id(path),
                path=path,
                title=title,
                content=content,
                format="markdown" if path.suffix.lower() == ".md" else "text",
                sha256=digest,
            )
        return ArtifactRecord(
            id=entry.id,
            path=path,
            title=entry.title or title,
            content=content,
            kind=entry.kind,
            format=entry.format,
            tags=entry.tags,
            status=entry.status,
            fields=entry.fields,
            sha256=digest,
        )

    def diagnostics(self, known_paths: set[Path]) -> list[str]:
        messages: list[str] = []
        seen: dict[Path, str] = {}
        try:
            entries = self.entries()
        except MetadataError as exc:
            return [str(exc)]
        for entry in entries:
            previous = seen.get(entry.path)
            if previous:
                messages.append(f"metadata {previous} and {entry.id} both claim {entry.path.as_posix()}")
            seen[entry.path] = entry.id
            if entry.path not in known_paths:
                messages.append(f"metadata {entry.id} points to missing artifact {entry.path.as_posix()}")
        return messages
