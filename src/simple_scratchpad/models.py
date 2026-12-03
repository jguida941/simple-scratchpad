"""Stable domain vocabulary shared by the CLI, Qt, and web frontends."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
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


@dataclass(frozen=True)
class PromotionFile:
    source_path: Path
    target_path: Path
    sha256: str


@dataclass(frozen=True)
class PromotionPlan:
    id: str
    destination: GitHubDestination
    source_revision: str
    files: tuple[PromotionFile, ...]
    created_at: str
    state: str = "prepared"
    base_revision: str | None = None
    preview_sha256: str | None = None
    branch: str | None = None
    pull_request_url: str | None = None
    preview_base_branch: str | None = None
