"""Frontend-neutral application services for Simple Scratchpad."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import hashlib
import re
import shutil
from typing import Any, Iterable

from .configuration import ConfigStore
from .core import CreateNoteRequest, Diagnostic, NoteRecord, ScratchpadRepository, one_line
from .metadata import MetadataStore
from .models import ArtifactDraft, ArtifactKind, ArtifactRecord
from .toml_codec import loads


class ContentConflict(RuntimeError):
    """The source changed after a frontend loaded it."""


class MetadataUpdateError(RuntimeError):
    """Content is safe, but its optional structured metadata needs repair."""


class ScratchpadApplication:
    """One use-case surface shared by terminal, Qt, and browser adapters.

    The compatibility repository remains available as ``repository``.  New
    frontends consume artifacts through this facade so metadata, concurrency,
    and projection behavior cannot drift between adapters.
    """

    def __init__(self, root: str | Path | ScratchpadRepository) -> None:
        self.repository = root if isinstance(root, ScratchpadRepository) else ScratchpadRepository(root)
        self.root = self.repository.root
        self.config = ConfigStore(self.root)
        self.metadata = MetadataStore(self.root)

    def initialize(self, title: str | None = None, *, preset: str | None = None) -> bool:
        if preset is None:
            return self.repository.initialize(title)
        config_changed = self.config.initialize(preset)
        projection_changed = self.repository.initialize(title)
        return config_changed or projection_changed

    def artifacts(
        self,
        *,
        category: str | None = None,
        kind: ArtifactKind | str | None = None,
        tags: Iterable[str] = (),
        status: str | None = None,
    ) -> list[ArtifactRecord]:
        expected_kind = ArtifactKind.parse(kind) if isinstance(kind, str) else kind
        required_tags = set(tags)
        records = [
            self.metadata.artifact(note.path, note.title, note.content)
            for note in self.repository.notes(category)
        ]
        return [
            item for item in records
            if (expected_kind is None or item.kind == expected_kind)
            and (not required_tags or required_tags <= set(item.tags))
            and (status is None or item.status == status)
        ]

    def artifact(self, path: str | Path) -> ArtifactRecord:
        relative = self.repository.validate_path(path, label="artifact", require_note=True)
        for item in self.artifacts():
            if item.path == relative:
                return item
        raise FileNotFoundError(f"artifact does not exist: {relative.as_posix()}")

    def search(self, query: str, **filters: Any) -> list[ArtifactRecord]:
        needle = query.strip().casefold()
        if not needle:
            raise ValueError("query cannot be empty")
        return [
            item for item in self.artifacts(**filters)
            if needle in item.path.as_posix().casefold()
            or needle in item.title.casefold()
            or needle in item.content.casefold()
            or any(needle in tag.casefold() for tag in item.tags)
        ]

    def create(self, draft: ArtifactDraft) -> ArtifactRecord:
        kind = draft.kind if isinstance(draft.kind, ArtifactKind) else ArtifactKind.parse(str(draft.kind))
        note = self.repository.create(
            CreateNoteRequest(
                draft.category,
                draft.title,
                draft.body,
                draft.course,
                draft.destination,
                kind.value,
                draft.format,
                draft.tags,
                draft.status,
                draft.fields,
            )
        )
        try:
            self.metadata.write(
                path=note.path,
                title=draft.title,
                kind=kind,
                format=draft.format,
                tags=draft.tags,
                status=draft.status,
                fields=draft.fields,
            )
            self.reindex()
        except Exception as exc:
            raise MetadataUpdateError(
                f"created {note.path.as_posix()}, but its structured metadata was not secured: {exc}"
            ) from exc
        return self.artifact(note.path)

    def update(
        self,
        path: str | Path,
        content: str,
        *,
        title: str | None = None,
        expected_sha256: str | None = None,
    ) -> ArtifactRecord:
        current = self.artifact(path)
        if expected_sha256 and current.sha256 != expected_sha256:
            raise ContentConflict(f"{current.path.as_posix()} changed outside this editor; reload before saving")
        selected_title = one_line(title, "title") if title is not None else current.title
        if title is not None and current.format == "markdown":
            content = self._replace_markdown_title(content, selected_title)
        note = self.repository.update(current.path, content)
        if title is None and current.format == "markdown":
            selected_title = self.repository._extract_title(self.root / note.path)
        metadata = self.metadata.read(note.path)
        if metadata:
            self.metadata.write(
                path=note.path,
                title=selected_title,
                kind=metadata.kind,
                format=metadata.format,
                tags=metadata.tags,
                status=metadata.status,
                fields=metadata.fields,
                identity=metadata.id,
            )
        return self.artifact(note.path)

    @staticmethod
    def _replace_markdown_title(content: str, title: str) -> str:
        """Keep the portable Markdown heading aligned with editor title metadata."""

        updated, count = re.subn(r"^#\s+.*$", f"# {title}", content, count=1, flags=re.MULTILINE)
        if count:
            return updated
        frontmatter = re.match(r"\A---\r?\n.*?\r?\n---\r?\n", content, flags=re.DOTALL)
        if frontmatter:
            insertion = frontmatter.end()
            return f"{content[:insertion]}\n# {title}\n\n{content[insertion:].lstrip()}"
        return f"# {title}\n\n{content.lstrip()}"

    def update_metadata(
        self,
        path: str | Path,
        *,
        title: str | None = None,
        kind: ArtifactKind | str | None = None,
        tags: Iterable[str] | None = None,
        status: str | None = None,
        fields: dict[str, Any] | None = None,
    ) -> ArtifactRecord:
        current = self.artifact(path)
        selected_kind = current.kind if kind is None else (ArtifactKind.parse(kind) if isinstance(kind, str) else kind)
        self.metadata.write(
            path=current.path,
            title=one_line(title, "title") if title is not None else current.title,
            kind=selected_kind,
            format=current.format,
            tags=current.tags if tags is None else tuple(tags),
            status=current.status if status is None else status,
            fields=current.fields if fields is None else fields,
            identity=current.id if self.metadata.read(current.path) else None,
        )
        self.reindex()
        return self.artifact(current.path)

    def move(self, source: str | Path, target: str | Path) -> ArtifactRecord:
        current = self.artifact(source)
        moved = self.repository.move(current.path, target)
        try:
            self.metadata.rebind(current.path, moved.path)
            self.reindex()
        except Exception as exc:
            raise MetadataUpdateError(
                f"moved {current.path.as_posix()} to {moved.path.as_posix()}, but metadata needs repair: {exc}"
            ) from exc
        return self.artifact(moved.path)

    def trash_put(self, path: str | Path):
        current = self.artifact(path)
        metadata = self.metadata.read(current.path)
        raw_metadata = self.metadata._path(metadata.id).read_bytes() if metadata else None
        sidecars = {"metadata.toml": raw_metadata} if raw_metadata is not None else None
        try:
            entry = self.repository.trash_put(current.path, sidecars=sidecars)
        except Exception:
            if not (self.root / current.path).exists() and metadata is not None:
                self.metadata.remove(current.path)
            raise
        if metadata is not None:
            self.metadata.remove(current.path)
            self.reindex()
        return entry

    def trash_restore(self, entry_id: str, target: str | Path | None = None) -> ArtifactRecord:
        directory = self.repository.trash_root / entry_id
        metadata_text = (directory / "metadata.toml").read_text(encoding="utf-8") if (directory / "metadata.toml").is_file() else None
        restored = self.repository.trash_restore(entry_id, target, retain_entry=metadata_text is not None)
        if metadata_text:
            try:
                document = loads(metadata_text)
                self.metadata.write(
                    path=restored.path,
                    title=str(document["title"]),
                    kind=ArtifactKind.parse(str(document["kind"])),
                    format=str(document["format"]),
                    tags=tuple(str(item) for item in document.get("tags", [])),
                    status=str(document.get("status", "inbox")),
                    fields=dict(document.get("fields", {})),
                    identity=str(document["id"]),
                )
                self.reindex()
                self.repository.finalize_restore(entry_id)
            except Exception as exc:
                raise MetadataUpdateError(
                    f"restored {restored.path.as_posix()}, but metadata needs repair: {exc}"
                ) from exc
        return self.artifact(restored.path)

    def attach(self, artifact_path: str | Path, source: str | Path, *, copy: bool = True) -> ArtifactRecord:
        artifact = self.artifact(artifact_path)
        source_path = Path(source).expanduser().resolve()
        if not source_path.is_file():
            raise FileNotFoundError(f"attachment does not exist: {source_path}")
        fields = dict(artifact.fields)
        attachments = list(fields.get("attachments", []))
        if copy:
            target = self.root / ".scratchpad" / "attachments" / artifact.id / source_path.name
            if target.exists():
                raise FileExistsError(f"attachment already exists: {source_path.name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_path, target)
            location = target.relative_to(self.root).as_posix()
        else:
            location = str(source_path)
        attachments.append({
            "name": source_path.name,
            "path": location,
            "copied": copy,
            "sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        })
        fields["attachments"] = attachments
        return self.update_metadata(artifact.path, fields=fields)

    def diagnostics(self) -> list[Diagnostic]:
        artifacts = self.artifacts()
        diagnostics = list(self.repository.doctor(catalog_items=artifacts))
        known = {item.path for item in self.repository.notes()}
        diagnostics.extend(Diagnostic("error", message) for message in self.metadata.diagnostics(known))
        try:
            self.config.load()
        except Exception as exc:
            diagnostics.append(Diagnostic("error", str(exc)))
        return diagnostics

    # Compatibility helpers let adapters migrate incrementally without
    # reimplementing repository rules.
    def notes(self, category: str | None = None) -> list[NoteRecord]:
        return self.repository.notes(category)

    def reindex(self, *, check: bool = False) -> bool:
        self.repository._preflight_readme()
        return self.repository.projection_manager.refresh(self.artifacts(), check=check)

    def trash_entries(self, *, strict: bool = True):
        return self.repository.trash_entries(strict=strict)

    def trash_empty(self) -> int:
        return self.repository.trash_empty()
