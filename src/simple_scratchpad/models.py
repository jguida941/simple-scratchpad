"""Stable domain vocabulary shared by the CLI, Qt, and web frontends."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PurePosixPath
import re
from typing import Any


class ArtifactKind(str, Enum):
    NOTE = "note"
    TASK = "task"
    SNIPPET = "snippet"
    RESEARCH = "research"

    @classmethod
    def parse(cls, value: str) -> "ArtifactKind":
        try:
            return cls(value.strip().casefold())
        except ValueError as exc:
            choices = ", ".join(item.value for item in cls)
            raise ValueError(f"unknown mode {value!r}; choose one of: {choices}") from exc


@dataclass(frozen=True)
class ArtifactRecord:
    id: str
    path: Path
    title: str
    content: str
    kind: ArtifactKind = ArtifactKind.NOTE
    format: str = "markdown"
    tags: tuple[str, ...] = ()
    status: str = "inbox"
    fields: dict[str, Any] = field(default_factory=dict)
    sha256: str = ""


@dataclass(frozen=True)
class ArtifactDraft:
    category: str
    title: str
    body: str = ""
    kind: ArtifactKind = ArtifactKind.NOTE
    format: str = "markdown"
    course: str | None = None
    destination: str | None = None
    tags: tuple[str, ...] = ()
    status: str = "inbox"
    fields: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TaskFields:
    status: str = "open"
    priority: str = "normal"
    due: str | None = None


@dataclass(frozen=True)
class SnippetFields:
    language: str = "text"
    source: str | None = None
    related_path: str | None = None


@dataclass(frozen=True)
class ResearchFields:
    question: str | None = None
    sources: tuple[str, ...] = ()
    related_project: str | None = None


@dataclass(frozen=True)
class Projection:
    id: str
    target: Path
    style: str = "full"
    title: str = "Index"
    kinds: tuple[ArtifactKind, ...] = ()
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class GitHubDestination:
    name: str
    repository: str
    directory: str = ""
    base_branch: str | None = None
    catalog_path: str | None = None
    catalog_marker: str = "scratchpad"
    catalog_create: bool = False
    catalog_format: str = "both"
    catalog_preserve_categories: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.catalog_create, bool):
            raise ValueError("catalog_create must be a boolean")
        if not isinstance(self.catalog_preserve_categories, bool):
            raise ValueError("catalog_preserve_categories must be a boolean")
        if self.catalog_format not in {"both", "markdown", "text"}:
            raise ValueError("catalog_format must be both, markdown, or text")
        if not isinstance(self.catalog_marker, str) or not re.fullmatch(
            r"[A-Za-z0-9._-]+", self.catalog_marker
        ):
            raise ValueError("catalog_marker must be a safe marker ID")
        if self.catalog_path is None:
            if self.catalog_create:
                raise ValueError("catalog_create requires a catalog_path")
            if self.catalog_preserve_categories:
                raise ValueError("preserving categories requires a catalog_path")
            return
        if not isinstance(self.catalog_path, str):
            raise ValueError("catalog_path must be a repository-relative Markdown path")
        path = PurePosixPath(self.catalog_path)
        if (
            path.is_absolute()
            or path.as_posix() != self.catalog_path
            or path.suffix.lower() != ".md"
            or any(part.startswith(".") for part in path.parts)
            or any(char in self.catalog_path for char in ("\\", ":", "\r", "\n", "\x00"))
        ):
            raise ValueError("catalog_path must be a non-hidden repository-relative Markdown path")
        if self.catalog_marker == "legacy-readme" and self.catalog_path != "README.md":
            raise ValueError("legacy-readme markers are only supported in README.md")

    @classmethod
    def from_mapping(cls, item: dict[str, Any]) -> "GitHubDestination":
        return cls(
            str(item["name"]),
            str(item["repository"]),
            str(item.get("directory", "")).strip("/"),
            str(item["base_branch"]) if item.get("base_branch") else None,
            item.get("catalog_path") or None,
            item.get("catalog_marker", "scratchpad"),
            item.get("catalog_create", False),
            item.get("catalog_format", "both"),
            item.get("catalog_preserve_categories", False),
        )

    def catalog_fields(self) -> dict[str, Any]:
        if self.catalog_path is None:
            return {}
        return {
            "catalog_path": self.catalog_path,
            "catalog_marker": self.catalog_marker,
            "catalog_create": self.catalog_create,
            "catalog_format": self.catalog_format,
            "catalog_preserve_categories": self.catalog_preserve_categories,
        }


@dataclass(frozen=True)
class PromotionFile:
    source_path: Path
    target_path: Path
    sha256: str


class PromotionState(str, Enum):
    PREPARED = "prepared"
    PREVIEWED = "previewed"
    PUBLISHING = "publishing"
    PUSHED = "pushed"
    SUBMITTED = "submitted"

    def __str__(self) -> str:
        return self.value

    @property
    def recoverable(self) -> bool:
        return self in (self.PUBLISHING, self.PUSHED)


@dataclass(frozen=True)
class PromotionPlan:
    id: str
    destination: GitHubDestination
    source_revision: str
    files: tuple[PromotionFile, ...]
    created_at: str
    state: PromotionState = PromotionState.PREPARED
    base_revision: str | None = None
    preview_sha256: str | None = None
    branch: str | None = None
    pull_request_url: str | None = None
    preview_base_branch: str | None = None
    preview_tree: str | None = None
    publication_commit: str | None = None
    bundle_sha256: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "state", PromotionState(self.state))
