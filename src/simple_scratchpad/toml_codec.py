"""Small TOML codec for Scratchpad's deliberately narrow configuration schema.

Python 3.11+ supplies the reader through :mod:`tomllib`.  The compatibility
reader keeps the dependency-free Python 3.10 wheel usable and supports the
TOML shapes Scratchpad emits: tables, arrays of tables, strings, numbers,
booleans, arrays, and inline tables.  This is not presented as a general TOML
implementation; unsupported syntax fails closed with a useful error.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
import re
from typing import Any

try:  # pragma: no branch - interpreter-version boundary
    import tomllib as _stdlib_toml
except ImportError:  # pragma: no cover - executed by the Python 3.10 matrix
    _stdlib_toml = None


class TomlCodecError(ValueError):
    pass


_EMPTY_ARRAY_TABLE_KEYS = {"attachments", "destinations", "files", "projections"}


def loads(source: str) -> dict[str, Any]:
    if _stdlib_toml is not None:
        try:
            return _stdlib_toml.loads(source)
        except Exception as exc:
            raise TomlCodecError(str(exc)) from exc
    return _compat_loads(source)


def parse_value(source: str) -> Any:
    wrapper = f"value = {source}\n"
    try:
        return loads(wrapper)["value"]
    except (KeyError, TomlCodecError) as exc:
        raise TomlCodecError(f"invalid TOML value: {source}") from exc


def dumps(document: Mapping[str, Any]) -> str:
    lines: list[str] = []
    _emit_table(lines, (), document, include_header=False)
    return "\n".join(lines).rstrip() + "\n"


def dump_value(value: Any) -> str:
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value != value or value in {float("inf"), float("-inf")}:
            raise TomlCodecError("non-finite floats are not supported")
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(dump_value(item) for item in value) + "]"
    if value is None:
        raise TomlCodecError("TOML has no null value")
    raise TomlCodecError(f"unsupported TOML value type: {type(value).__name__}")


def _emit_table(
    lines: list[str],
    path: tuple[str, ...],
    table: Mapping[str, Any],
    *,
    include_header: bool,
) -> None:
    scalars: list[tuple[str, Any]] = []
    tables: list[tuple[str, Mapping[str, Any]]] = []
    arrays: list[tuple[str, list[Mapping[str, Any]]]] = []
    for key, value in table.items():
        _validate_key(str(key))
        if value == [] and str(key) in _EMPTY_ARRAY_TABLE_KEYS:
            continue
        if isinstance(value, Mapping):
            tables.append((str(key), value))
        elif isinstance(value, list) and value and all(isinstance(item, Mapping) for item in value):
            arrays.append((str(key), value))
        elif isinstance(value, list) and any(isinstance(item, Mapping) for item in value):
            raise TomlCodecError(f"mixed array/table value is not supported: {key}")
        else:
            scalars.append((str(key), value))

    if include_header:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append(f"[{'.'.join(path)}]")
    for key, value in scalars:
        lines.append(f"{key} = {dump_value(value)}")
    for key, child in tables:
        _emit_table(lines, (*path, key), child, include_header=True)
    for key, entries in arrays:
        for entry in entries:
            if lines and lines[-1] != "":
                lines.append("")
            entry_path = (*path, key)
            lines.append(f"[[{'.'.join(entry_path)}]]")
            nested: list[tuple[str, Mapping[str, Any]]] = []
            for item_key, value in entry.items():
                _validate_key(str(item_key))
                if isinstance(value, Mapping):
                    nested.append((str(item_key), value))
                elif isinstance(value, list) and value and all(isinstance(item, Mapping) for item in value):
                    raise TomlCodecError("nested arrays of tables are not supported by the writer")
                else:
                    lines.append(f"{item_key} = {dump_value(value)}")
            for nested_key, nested_value in nested:
                _emit_table(lines, (*entry_path, nested_key), nested_value, include_header=True)


def _validate_key(key: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
        raise TomlCodecError(f"unsupported TOML key: {key!r}")


def _compat_loads(source: str) -> dict[str, Any]:
    document: dict[str, Any] = {}
    current = document
    for line_number, raw_line in _logical_lines(source):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("[[") and line.endswith("]]" ):
            path = _parse_path(line[2:-2], line_number)
            parent = _ensure_path(document, path[:-1], line_number)
            existing = parent.setdefault(path[-1], [])
            if not isinstance(existing, list):
                raise TomlCodecError(f"line {line_number}: array-of-tables conflicts with another value")
            entry: dict[str, Any] = {}
            existing.append(entry)
            current = entry
            continue
        if line.startswith("[") and line.endswith("]"):
            path = _parse_path(line[1:-1], line_number)
            current = _ensure_path(document, path, line_number)
            continue
        key, separator, raw_value = line.partition("=")
        key = key.strip()
        if not separator or not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            raise TomlCodecError(f"line {line_number}: unsupported assignment")
        if key in current:
            raise TomlCodecError(f"line {line_number}: duplicate key {key}")
        current[key] = _compat_value(raw_value.strip(), line_number)
    return document


def _logical_lines(source: str) -> list[tuple[int, str]]:
    """Join multiline arrays/inline tables without accepting ambiguous syntax."""

    result: list[tuple[int, str]] = []
    pending: list[str] = []
    pending_line = 0
    balance = 0
    for line_number, raw_line in enumerate(source.splitlines(), 1):
        line = _strip_comment(raw_line).strip()
        if not line and not pending:
            continue
        if not pending:
            pending_line = line_number
        pending.append(line)
        balance += _container_balance(line)
        if balance < 0:
            raise TomlCodecError(f"line {pending_line}: mismatched container delimiter")
        if balance == 0:
            result.append((pending_line, " ".join(pending)))
            pending = []
    if pending:
        raise TomlCodecError(f"line {pending_line}: unterminated array or inline table")
    return result


def _container_balance(source: str) -> int:
    balance = 0
    quote: str | None = None
    escaped = False
    for character in source:
        if escaped:
            escaped = False
            continue
        if character == "\\" and quote == '"':
            escaped = True
            continue
        if quote:
            if character == quote:
                quote = None
            continue
        if character in {'"', "'"}:
            quote = character
        elif character in "[{":
            balance += 1
        elif character in "]}":
            balance -= 1
    if quote:
        raise TomlCodecError("multiline strings are not supported")
    return balance


def _parse_path(raw: str, line_number: int) -> tuple[str, ...]:
    parts = tuple(part.strip() for part in raw.split("."))
    if not parts or any(not re.fullmatch(r"[A-Za-z0-9_-]+", part) for part in parts):
        raise TomlCodecError(f"line {line_number}: unsupported table path")
    return parts


def _ensure_path(document: dict[str, Any], path: tuple[str, ...], line_number: int) -> dict[str, Any]:
    current = document
    for part in path:
        value = current.setdefault(part, {})
        if isinstance(value, list):
            if not value or not isinstance(value[-1], dict):
                raise TomlCodecError(f"line {line_number}: invalid array-of-tables path")
            current = value[-1]
        elif isinstance(value, dict):
            current = value
        else:
            raise TomlCodecError(f"line {line_number}: table path conflicts with a value")
    return current


def _strip_comment(line: str) -> str:
    quote: str | None = None
    escaped = False
    for index, character in enumerate(line):
        if escaped:
            escaped = False
            continue
        if character == "\\" and quote == '"':
            escaped = True
            continue
        if quote:
            if character == quote:
                quote = None
            continue
        if character in {'"', "'"}:
            quote = character
        elif character == "#":
            return line[:index]
    return line


def _split_items(source: str) -> list[str]:
    items: list[str] = []
    start = 0
    depth = 0
    quote: str | None = None
    escaped = False
    for index, character in enumerate(source):
        if escaped:
            escaped = False
            continue
        if character == "\\" and quote == '"':
            escaped = True
            continue
        if quote:
            if character == quote:
                quote = None
            continue
        if character in {'"', "'"}:
            quote = character
        elif character in "[{":
            depth += 1
        elif character in "]}":
            depth -= 1
        elif character == "," and depth == 0:
            items.append(source[start:index].strip())
            start = index + 1
    tail = source[start:].strip()
    if tail:
        items.append(tail)
    return items


def _compat_value(source: str, line_number: int) -> Any:
    if not source:
        raise TomlCodecError(f"line {line_number}: missing value")
    if source.startswith('"'):
        try:
            return json.loads(source)
        except json.JSONDecodeError as exc:
            raise TomlCodecError(f"line {line_number}: invalid string") from exc
    if source.startswith("'") and source.endswith("'"):
        return source[1:-1]
    if source in {"true", "false"}:
        return source == "true"
    if source.startswith("[") and source.endswith("]"):
        inner = source[1:-1].strip()
        return [] if not inner else [_compat_value(item, line_number) for item in _split_items(inner)]
    if source.startswith("{") and source.endswith("}"):
        result: dict[str, Any] = {}
        for item in _split_items(source[1:-1]):
            key, separator, value = item.partition("=")
            if not separator or not re.fullmatch(r"[A-Za-z0-9_-]+", key.strip()):
                raise TomlCodecError(f"line {line_number}: invalid inline table")
            result[key.strip()] = _compat_value(value.strip(), line_number)
        return result
    normalized = source.replace("_", "")
    if re.fullmatch(r"[+-]?\d+", normalized):
        return int(normalized)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\d*\.\d+)(?:[eE][+-]?\d+)?", normalized):
        return float(normalized)
    raise TomlCodecError(f"line {line_number}: unsupported TOML value {source!r}")
