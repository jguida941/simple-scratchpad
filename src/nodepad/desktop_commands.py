"""Portable command identifiers shown by desktop shortcut settings."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ShortcutCommand:
    id: str
    label: str
    default_display: str


SHORTCUT_COMMANDS = (
    ShortcutCommand("new", "New artifact", "Ctrl/Cmd+N"),
    ShortcutCommand("save", "Save", "Ctrl/Cmd+S"),
    ShortcutCommand("find", "Find", "Ctrl/Cmd+F"),
    ShortcutCommand("focusList", "Focus artifact list", "Ctrl/Cmd+Shift+L"),
    ShortcutCommand("focusEditor", "Focus editor", "Ctrl/Cmd+Alt+E"),
    ShortcutCommand("focusInspector", "Focus Inspector", "Ctrl/Cmd+Alt+I"),
    ShortcutCommand("writeView", "Show Write", "Ctrl/Cmd+1"),
    ShortcutCommand("previewView", "Show Preview", "Ctrl/Cmd+2"),
    ShortcutCommand("refresh", "Refresh", "platform default"),
    ShortcutCommand("reindex", "Reindex catalogs", "Ctrl/Cmd+Shift+R"),
    ShortcutCommand("settings", "Workspace settings", "Ctrl/Cmd+,"),
    ShortcutCommand("help", "Getting Started", "F1"),
)


SHORTCUT_COMMAND_IDS = frozenset(item.id for item in SHORTCUT_COMMANDS)
