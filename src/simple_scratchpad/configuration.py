"""Validated, recoverable user customization in ``scratchpad.toml``.

The file stores user choices only: modes, categories, templates, appearance,
shortcuts, saved views, catalog projections, and GitHub destinations.  It never
stores credentials, repository clones, live CI state, or proof claims.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
import re
from typing import Any, Iterable

from .io_utils import atomic_write_text
from .models import ArtifactKind, GitHubDestination, Projection
from .toml_codec import TomlCodecError, dump_value, dumps, loads, parse_value


CONFIG_SCHEMA = 1
DEFAULT_MODES = ("notes", "tasks", "code", "research", "promotions")
DEFAULT_CATEGORIES = ("ideas", "research", "architecture", "classes", "misc")

_DEFAULTS: dict[str, Any] = {
    "schema": CONFIG_SCHEMA,
    "workspace": {
        "default_mode": "notes",
        "enabled_modes": list(DEFAULT_MODES),
        "categories": list(DEFAULT_CATEGORIES),
    },
    "appearance": {
        "theme": "system",
        "interface_scale": 1.0,
        "font_scale": 1.0,
    },
    "shortcuts": {},
    "templates": {},
    "saved_views": {},
    "projections": [],
    "github": {"destinations": []},
}


class ConfigurationError(ValueError):
    """The configuration is readable TOML but not a valid Scratchpad config."""


def _merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _validate_repository(value: str) -> str:
    candidate = value.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", candidate):
        raise ConfigurationError("GitHub repository must be OWNER/REPOSITORY")
    return candidate


def _safe_relative_directory(value: str, label: str) -> str:
    candidate = value.strip().strip("/")
    path = PurePosixPath(candidate)
    if path.is_absolute() or ".." in path.parts or any(part.startswith(".") for part in path.parts):
        raise ConfigurationError(f"{label} must be a non-hidden repository-relative directory")
    return candidate


@dataclass(frozen=True)
class ScratchpadConfig:
    data: dict[str, Any]

    @property
    def enabled_modes(self) -> tuple[str, ...]:
        return tuple(str(item) for item in self.data["workspace"]["enabled_modes"])

    @property
    def default_mode(self) -> str:
        return str(self.data["workspace"]["default_mode"])

    @property
    def categories(self) -> tuple[str, ...]:
        return tuple(str(item) for item in self.data["workspace"]["categories"])

    @property
    def appearance(self) -> dict[str, Any]:
        return dict(self.data["appearance"])

    @property
    def shortcuts(self) -> dict[str, str]:
        return {
            str(key): str(value)
            for key, value in self.data.get("shortcuts", {}).items()
        }

    @property
    def destinations(self) -> tuple[GitHubDestination, ...]:
        values = self.data.get("github", {}).get("destinations", [])
        return tuple(
            GitHubDestination.from_mapping(item)
            for item in values
        )

    @property
    def projections(self) -> tuple[Projection, ...]:
        result: list[Projection] = []
        for item in self.data.get("projections", []):
            result.append(
                Projection(
                    id=str(item["id"]),
                    target=Path(str(item["target"])),
                    style=str(item.get("style", "full")),
                    title=str(item.get("title", "Index")),
                    kinds=tuple(ArtifactKind.parse(str(value)) for value in item.get("kinds", [])),
                    tags=tuple(str(value) for value in item.get("tags", [])),
                )
            )
        return tuple(result)

    def destination(self, name: str) -> GitHubDestination:
        for item in self.destinations:
            if item.name.casefold() == name.casefold():
                return item
        raise KeyError(f"unknown GitHub destination: {name}")


class ConfigStore:
    """Read and safely mutate one workspace's portable user configuration."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.path = self.root / "scratchpad.toml"
        self.backup_root = self.root / ".scratchpad" / "config-backups"

    def _document(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            document = loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, TomlCodecError) as exc:
            raise ConfigurationError(f"scratchpad.toml is not valid TOML: {exc}") from exc
        if not isinstance(document, dict):
            raise ConfigurationError("scratchpad.toml must contain a TOML table")
        return document

    def load(self) -> ScratchpadConfig:
        merged = _merge(_DEFAULTS, self._document())
        self.validate(merged)
        return ScratchpadConfig(merged)

    @staticmethod
    def validate(data: dict[str, Any]) -> None:
        if data.get("schema", CONFIG_SCHEMA) != CONFIG_SCHEMA:
            raise ConfigurationError(f"unsupported scratchpad.toml schema: {data.get('schema')!r}")
        workspace = data.get("workspace", {})
        modes = workspace.get("enabled_modes", [])
        if not isinstance(modes, list) or not modes:
            raise ConfigurationError("workspace.enabled_modes must be a non-empty string array")
        if not all(isinstance(item, str) and re.fullmatch(r"[A-Za-z0-9_-]+", item) for item in modes):
            raise ConfigurationError("workspace.enabled_modes contains an invalid mode id")
        if len({item.casefold() for item in modes}) != len(modes):
            raise ConfigurationError("workspace.enabled_modes must not contain duplicates")
        default_mode = workspace.get("default_mode", "notes")
        if default_mode not in modes:
            raise ConfigurationError("workspace.default_mode must name an enabled mode")
        categories = workspace.get("categories", [])
        if not isinstance(categories, list) or not all(isinstance(item, str) and item.strip() for item in categories):
            raise ConfigurationError("workspace.categories must be a string array")
        for category in categories:
            _safe_relative_directory(category, "workspace category")
        if len({item.casefold() for item in categories}) != len(categories):
            raise ConfigurationError("workspace.categories must not contain duplicates")
        appearance = data.get("appearance", {})
        if appearance.get("theme", "system") not in {"system", "light", "dark"}:
            raise ConfigurationError("appearance.theme must be system, light, or dark")
        font_scale = appearance.get("font_scale", 1.0)
        if not isinstance(font_scale, (int, float)) or not 0.75 <= float(font_scale) <= 2.0:
            raise ConfigurationError("appearance.font_scale must be between 0.75 and 2.0")
        interface_scale = appearance.get("interface_scale", 1.0)
        if (
            not isinstance(interface_scale, (int, float))
            or not 0.75 <= float(interface_scale) <= 1.5
        ):
            raise ConfigurationError(
                "appearance.interface_scale must be between 0.75 and 1.5"
            )
        for name in ("shortcuts", "templates", "saved_views"):
            if not isinstance(data.get(name, {}), dict):
                raise ConfigurationError(f"{name} must be a TOML table")
        shortcuts = data.get("shortcuts", {})
        if not all(
            isinstance(key, str)
            and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", key)
            and isinstance(value, str)
            and value.strip()
            for key, value in shortcuts.items()
        ):
            raise ConfigurationError(
                "shortcuts must map safe command ids to non-empty shortcut strings"
            )
        normalized_shortcuts = [
            "".join(str(value).casefold().split()) for value in shortcuts.values()
        ]
        if len(set(normalized_shortcuts)) != len(normalized_shortcuts):
            raise ConfigurationError("shortcut overrides must not conflict")

        seen_destinations: set[str] = set()
        destinations = data.get("github", {}).get("destinations", [])
        if not isinstance(destinations, list):
            raise ConfigurationError("github.destinations must be an array of tables")
        for destination in destinations:
            if not isinstance(destination, dict):
                raise ConfigurationError("github.destinations entries must be tables")
            name = str(destination.get("name", "")).strip()
            if not name or name.casefold() in seen_destinations:
                raise ConfigurationError("GitHub destination names must be non-empty and unique")
            seen_destinations.add(name.casefold())
            _validate_repository(str(destination.get("repository", "")))
            _safe_relative_directory(str(destination.get("directory", "")), "GitHub destination directory")
            branch = destination.get("base_branch")
            if branch is not None and (not isinstance(branch, str) or not branch.strip() or ".." in branch):
                raise ConfigurationError("GitHub base_branch must be a safe non-empty branch name")
            try:
                GitHubDestination.from_mapping(destination)
            except (TypeError, ValueError) as exc:
                raise ConfigurationError(str(exc)) from exc

        projection_ids: set[str] = set()
        projections = data.get("projections", [])
        if not isinstance(projections, list):
            raise ConfigurationError("projections must be an array of tables")
        for projection in projections:
            if not isinstance(projection, dict):
                raise ConfigurationError("projections entries must be tables")
            identity = str(projection.get("id", ""))
            target = str(projection.get("target", ""))
            if not re.fullmatch(r"[A-Za-z0-9._-]+", identity) or identity.casefold() in projection_ids:
                raise ConfigurationError("projection ids must be unique safe identifiers")
            projection_ids.add(identity.casefold())
            path = Path(target)
            if not target or path.is_absolute() or ".." in path.parts or path.suffix.lower() != ".md":
                raise ConfigurationError("projection targets must be repository-relative Markdown paths")
            if any(part.startswith(".") for part in path.parts):
                raise ConfigurationError("projection targets cannot use hidden path components")
            if projection.get("style", "full") not in {"full", "summary"}:
                raise ConfigurationError("projection style must be full or summary")
            for kind in projection.get("kinds", []):
                ArtifactKind.parse(str(kind))
            if not all(isinstance(tag, str) and tag.strip() for tag in projection.get("tags", [])):
                raise ConfigurationError("projection tags must be non-empty strings")

    def _backup(self) -> Path | None:
        if not self.path.exists():
            return None
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        target = self.backup_root / f"scratchpad-{stamp}.toml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.path.read_bytes())
        return target

    def _save_text(self, text: str) -> None:
        try:
            parsed = loads(text)
        except TomlCodecError as exc:
            raise ConfigurationError(f"scratchpad.toml is not valid TOML: {exc}") from exc
        self.validate(_merge(_DEFAULTS, parsed))
        if self.path.exists() and self.path.read_text(encoding="utf-8") == text:
            return
        self._backup()
        atomic_write_text(self.path, text)
        self.load()

    def save_document(self, document: dict[str, Any]) -> None:
        self._save_text(
            "# Simple Scratchpad user customization; credentials never belong here.\n\n" + dumps(document)
        )

    def initialize(self, preset: str = "personal") -> bool:
        if self.path.exists():
            self.load()
            return False
        if preset not in {"personal", "project", "hybrid", "legacy", "none"}:
            raise ConfigurationError("preset must be personal, project, hybrid, legacy, or none")
        document = deepcopy(_DEFAULTS)
        declared: list[dict[str, Any]] = []
        if preset == "personal":
            declared.append({"id": "catalog", "target": "INDEX.md", "style": "full", "title": "Note Index"})
        elif preset == "project":
            declared.append(
                {
                    "id": "catalog",
                    "target": "docs/scratchpad-index.md",
                    "style": "full",
                    "title": "Scratchpad Index",
                }
            )
        elif preset == "hybrid":
            declared.extend(
                [
                    {"id": "catalog", "target": "INDEX.md", "style": "full", "title": "Note Index"},
                    {
                        "id": "readme-summary",
                        "target": "README.md",
                        "style": "summary",
                        "title": "Scratchpad Notes",
                    },
                ]
            )
        elif preset == "legacy":
            declared.append(
                {"id": "legacy-readme", "target": "README.md", "style": "full", "title": "Index"}
            )
        document["projections"] = declared
        self.save_document(document)
        return True

    def raw(self) -> str:
        return self.path.read_text(encoding="utf-8") if self.path.exists() else ""

    def save_raw(self, text: str) -> None:
        self._save_text(text)

    def get(self, dotted_key: str) -> Any:
        value: Any = self.load().data
        for part in dotted_key.split("."):
            if not isinstance(value, dict) or part not in value:
                raise KeyError(dotted_key)
            value = value[part]
        return value

    @staticmethod
    def _parse_value(raw: str) -> Any:
        try:
            return parse_value(raw)
        except TomlCodecError:
            return raw

    @staticmethod
    def _replace_scalar_text(text: str, parts: list[str], value: Any) -> str:
        rendered = dump_value(value)
        key = parts[-1]
        header = ".".join(parts[:-1])
        lines = text.splitlines(keepends=True)
        section_start = 0
        section_end = next((index for index, line in enumerate(lines) if line.lstrip().startswith("[")), len(lines))
        if header:
            header_pattern = re.compile(rf"^\s*\[{re.escape(header)}\]\s*(?:#.*)?$")
            matches = [index for index, line in enumerate(lines) if header_pattern.match(line.rstrip("\r\n"))]
            if matches:
                section_start = matches[0] + 1
                section_end = next(
                    (index for index in range(section_start, len(lines)) if lines[index].lstrip().startswith("[")),
                    len(lines),
                )
            else:
                separator = "" if not text or text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
                return f"{text}{separator}[{header}]\n{key} = {rendered}\n"
        assignment = re.compile(rf"^(\s*{re.escape(key)}\s*=).*$")
        for index in range(section_start, section_end):
            if assignment.match(lines[index].rstrip("\r\n")):
                ending = "\r\n" if lines[index].endswith("\r\n") else "\n"
                lines[index] = f"{key} = {rendered}{ending}"
                return "".join(lines)
        lines.insert(section_end, f"{key} = {rendered}\n")
        return "".join(lines)

    @staticmethod
    def _remove_scalar_text(text: str, parts: list[str]) -> str:
        """Remove one assignment while preserving every neighboring owner byte."""

        key = parts[-1]
        header = ".".join(parts[:-1])
        lines = text.splitlines(keepends=True)
        inside = not header
        assignment = re.compile(rf"^\s*{re.escape(key)}\s*=")
        output: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("["):
                inside = stripped == f"[{header}]"
            if inside and assignment.match(line):
                continue
            output.append(line)
        return "".join(output)

    def set(self, dotted_key: str, raw_value: str) -> None:
        parts = dotted_key.split(".")
        if not parts or any(not re.fullmatch(r"[A-Za-z0-9_-]+", part) for part in parts):
            raise ConfigurationError("configuration keys use dotted letters, digits, '_' and '-'")
        if len(parts) > 2:
            raise ConfigurationError("config set supports root or one-table scalar keys")
        if not self.path.exists():
            self.initialize("personal")
        value = self._parse_value(raw_value)
        updated = self._replace_scalar_text(self.raw(), parts, value)
        self._save_text(updated)

    def unset(self, dotted_key: str) -> None:
        parts = dotted_key.split(".")
        self.get(dotted_key)
        if len(parts) > 2:
            raise ConfigurationError("config unset supports root or one-table scalar keys")
        key = parts[-1]
        header = ".".join(parts[:-1])
        lines = self.raw().splitlines(keepends=True)
        inside = not header
        removed = False
        output: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("["):
                inside = stripped == f"[{header}]"
            if inside and re.match(rf"^\s*{re.escape(key)}\s*=", line):
                removed = True
                continue
            output.append(line)
        if not removed:
            raise KeyError(dotted_key)
        self._save_text("".join(output))

    def add_destination(self, destination: GitHubDestination) -> None:
        _validate_repository(destination.repository)
        _safe_relative_directory(destination.directory, "GitHub destination directory")
        if not self.path.exists():
            self.initialize("personal")
        if any(item.name.casefold() == destination.name.casefold() for item in self.load().destinations):
            raise ConfigurationError(f"GitHub destination already exists: {destination.name}")
        block = [
            "[[github.destinations]]",
            f"name = {dump_value(destination.name)}",
            f"repository = {dump_value(destination.repository)}",
            f"directory = {dump_value(destination.directory.strip('/'))}",
        ]
        if destination.base_branch:
            block.append(f"base_branch = {dump_value(destination.base_branch)}")
        block.extend(f"{key} = {dump_value(value)}" for key, value in destination.catalog_fields().items())
        separator = "" if self.raw().endswith("\n\n") else "\n"
        rendered_block = "\n".join(block)
        self._save_text(f"{self.raw()}{separator}{rendered_block}\n")

    def remove_destination(self, name: str) -> None:
        self._remove_array_table("github.destinations", "name", name)

    def add_projection(self, projection: Projection) -> None:
        if not self.path.exists():
            self.initialize("none")
        if any(item.id.casefold() == projection.id.casefold() for item in self.load().projections):
            raise ConfigurationError(f"projection already exists: {projection.id}")
        values: list[tuple[str, Any]] = [
            ("id", projection.id),
            ("target", projection.target.as_posix()),
            ("style", projection.style),
            ("title", projection.title),
        ]
        if projection.kinds:
            values.append(("kinds", [item.value for item in projection.kinds]))
        if projection.tags:
            values.append(("tags", list(projection.tags)))
        block = ["[[projections]]", *[f"{key} = {dump_value(value)}" for key, value in values]]
        separator = "" if self.raw().endswith("\n\n") else "\n"
        rendered_block = "\n".join(block)
        self._save_text(f"{self.raw()}{separator}{rendered_block}\n")

    def remove_projection(self, identity: str) -> None:
        self._remove_array_table("projections", "id", identity)

    def update_user_settings(
        self,
        *,
        default_mode: str,
        enabled_modes: Iterable[str],
        categories: Iterable[str],
        theme: str,
        interface_scale: float,
        font_scale: float,
        destinations: Iterable[GitHubDestination],
        projections: Iterable[Projection],
        shortcuts: dict[str, str] | None = None,
    ) -> None:
        """Apply the guided settings surface as one validated, recoverable write."""

        if not self.path.exists():
            self.initialize("personal")
        text = self.raw()
        changes = {
            "workspace.enabled_modes": list(enabled_modes),
            "workspace.default_mode": default_mode,
            "workspace.categories": list(categories),
            "appearance.theme": theme,
            "appearance.interface_scale": float(interface_scale),
            "appearance.font_scale": float(font_scale),
        }
        for dotted_key, value in changes.items():
            text = self._replace_scalar_text(text, dotted_key.split("."), value)
        if shortcuts is not None:
            existing_shortcuts = self.load().shortcuts
            for identity in sorted(set(existing_shortcuts) | set(shortcuts)):
                parts = ["shortcuts", identity]
                if identity in shortcuts:
                    text = self._replace_scalar_text(text, parts, shortcuts[identity])
                else:
                    text = self._remove_scalar_text(text, parts)
        text = self._without_array_tables(text, "github.destinations")
        text = self._without_array_tables(text, "projections")
        blocks: list[str] = []
        for destination in destinations:
            values = [
                ("name", destination.name),
                ("repository", destination.repository),
                ("directory", destination.directory.strip("/")),
            ]
            if destination.base_branch:
                values.append(("base_branch", destination.base_branch))
            values.extend(destination.catalog_fields().items())
            blocks.append(
                "\n".join(
                    ["[[github.destinations]]", *[f"{key} = {dump_value(value)}" for key, value in values]]
                )
            )
        for projection in projections:
            values: list[tuple[str, Any]] = [
                ("id", projection.id),
                ("target", projection.target.as_posix()),
                ("style", projection.style),
                ("title", projection.title),
            ]
            if projection.kinds:
                values.append(("kinds", [item.value for item in projection.kinds]))
            if projection.tags:
                values.append(("tags", list(projection.tags)))
            blocks.append(
                "\n".join(["[[projections]]", *[f"{key} = {dump_value(value)}" for key, value in values]])
            )
        base = text.rstrip()
        suffix = "\n\n" + "\n\n".join(blocks) if blocks else ""
        self._save_text(base + suffix + "\n")

    @staticmethod
    def _without_array_tables(text: str, table: str) -> str:
        pattern = re.compile(
            rf"(?ms)^\[\[{re.escape(table)}\]\][^\n]*\n.*?(?=^\[\[?[^\n]+\]\]?[^\n]*\n|\Z)"
        )
        return pattern.sub("", text)

    def _remove_array_table(self, table: str, key: str, expected: str) -> None:
        pattern = re.compile(
            rf"(?ms)^\[\[{re.escape(table)}\]\][^\n]*\n.*?(?=^\[\[?[^\n]+\]\]?[^\n]*\n|\Z)"
        )
        text = self.raw()
        for match in pattern.finditer(text):
            assignment = re.search(rf"(?m)^\s*{re.escape(key)}\s*=\s*(.+?)\s*$", match.group(0))
            if not assignment:
                continue
            try:
                value = parse_value(assignment.group(1))
            except TomlCodecError:
                continue
            if str(value).casefold() == expected.casefold():
                updated = text[: match.start()] + text[match.end() :]
                self._save_text(updated.rstrip() + "\n")
                return
        raise KeyError(expected)

    def backups(self) -> Iterable[Path]:
        if not self.backup_root.exists():
            return ()
        return tuple(sorted(self.backup_root.glob("scratchpad-*.toml"), reverse=True))

    def restore(self, backup_name: str) -> None:
        if Path(backup_name).name != backup_name:
            raise ConfigurationError("backup name must not contain a path")
        source = self.backup_root / backup_name
        if not source.is_file():
            raise FileNotFoundError(f"configuration backup does not exist: {backup_name}")
        self.save_raw(source.read_text(encoding="utf-8"))
