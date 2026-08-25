"""Simple Scratchpad: portable notes, tasks, snippets, and research."""

from .application import ContentConflict, ScratchpadApplication

from .core import (
    CreateNoteRequest,
    Diagnostic,
    NoteRecord,
    ScratchpadRepository,
    SearchHit,
    TrashEntry,
)
from .models import (
    ArtifactDraft,
    ArtifactKind,
    ArtifactRecord,
    GitHubDestination,
    Projection,
    PromotionPlan,
)

__all__ = [
    "CreateNoteRequest",
    "ArtifactDraft",
    "ArtifactKind",
    "ArtifactRecord",
    "ContentConflict",
    "Diagnostic",
    "GitHubDestination",
    "NoteRecord",
    "Projection",
    "PromotionPlan",
    "ScratchpadApplication",
    "ScratchpadRepository",
    "SearchHit",
    "TrashEntry",
]
__version__ = "1.2.0"
