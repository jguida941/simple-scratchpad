"""NodePad: portable notes, tasks, snippets, and research."""

from .application import ContentConflict, NodePadApplication

from .core import (
    CreateNoteRequest,
    Diagnostic,
    NoteRecord,
    NodePadRepository,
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
    "NodePadApplication",
    "NodePadRepository",
    "SearchHit",
    "TrashEntry",
]
__version__ = "1.2.0"
