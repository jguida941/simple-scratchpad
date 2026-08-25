"""Shared presentation vocabulary for configured Scratchpad modes.

Storage continues to use :class:`ArtifactKind`.  This module owns the small
projection needed by both graphical adapters: human labels, destination views,
and mode-specific field names.  Keeping it outside either adapter prevents the
desktop and web interfaces from quietly diverging.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import ArtifactKind


@dataclass(frozen=True)
class ModeDefinition:
    """One configured navigation mode and its portable artifact meaning."""

    id: str
    label: str
    artifact_kind: ArtifactKind | None
    view: str = "artifacts"
    field_schema: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "label": self.label,
            "artifact_kind": self.artifact_kind.value if self.artifact_kind else None,
            "view": self.view,
            "field_schema": list(self.field_schema),
        }


BUILTIN_MODES: dict[str, ModeDefinition] = {
    "notes": ModeDefinition("notes", "Notes", ArtifactKind.NOTE),
    "tasks": ModeDefinition(
        "tasks",
        "Tasks",
        ArtifactKind.TASK,
        field_schema=("priority", "due"),
    ),
    "code": ModeDefinition(
        "code",
        "Code",
        ArtifactKind.SNIPPET,
        field_schema=("language", "source"),
    ),
    "research": ModeDefinition(
        "research",
        "Research",
        ArtifactKind.RESEARCH,
        field_schema=("question", "related_project"),
    ),
    "promotions": ModeDefinition(
        "promotions",
        "Send to GitHub",
        None,
        view="promotions",
    ),
    "trash": ModeDefinition("trash", "Trash", None, view="trash"),
}


def definition_for(identity: str) -> ModeDefinition:
    """Return a built-in definition or a safe note-like custom view."""

    if identity in BUILTIN_MODES:
        return BUILTIN_MODES[identity]
    label = identity.replace("-", " ").replace("_", " ").title()
    return ModeDefinition(identity, label, ArtifactKind.NOTE)


def mode_definitions(
    enabled_modes: tuple[str, ...],
    *,
    include_trash: bool = True,
) -> tuple[ModeDefinition, ...]:
    """Project validated config into one ordered adapter-neutral vocabulary."""

    result = [definition_for(identity) for identity in enabled_modes]
    if include_trash and not any(item.id == "trash" for item in result):
        result.append(BUILTIN_MODES["trash"])
    return tuple(result)


def available_mode_options(enabled_modes: tuple[str, ...]) -> tuple[ModeDefinition, ...]:
    """Return built-in configurable modes followed by configured custom modes."""

    identities = [identity for identity in BUILTIN_MODES if identity != "trash"]
    identities.extend(identity for identity in enabled_modes if identity not in identities)
    return tuple(definition_for(identity) for identity in identities)
