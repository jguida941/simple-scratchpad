from __future__ import annotations

from copy import deepcopy
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
from typing import Any

import pytest


ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = ROOT / "contracts" / "web-design.json"
ASSET_ROOT = ROOT / "src" / "simple_scratchpad" / "web_assets"


class _HtmlFacts(HTMLParser):
    _VOID_ELEMENTS = {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }

    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=True)
        self.nodes: list[tuple[str, dict[str, str], int]] = []
        self.ancestors: dict[int, tuple[int, ...]] = {}
        self._stack: list[tuple[str, int]] = []
        self._position = 0
        self.feed(source)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._record_start(tag, attrs, is_void=tag in self._VOID_ELEMENTS)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._record_start(tag, attrs, is_void=True)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index][0] == tag:
                del self._stack[index:]
                return

    def _record_start(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
        *,
        is_void: bool,
    ) -> None:
        position = self._position
        self.nodes.append((tag, {name: value or "" for name, value in attrs}, position))
        self.ancestors[position] = tuple(parent_position for _, parent_position in self._stack)
        self._position += 1
        if not is_void:
            self._stack.append((tag, position))

    def select(self, selector: str) -> list[tuple[str, dict[str, str], int]]:
        match = re.fullmatch(
            r"(?:(?P<tag>[a-z][a-z0-9-]*))?(?:#(?P<id>[A-Za-z][\w-]*))?"
            r"(?:\.(?P<class>[A-Za-z][\w-]*))?"
            r"(?:\[(?P<attr>[\w-]+)='(?P<value>[^']*)'\])?",
            selector,
        )
        if not match:
            raise AssertionError(f"unsupported contract selector: {selector}")
        expected = match.groupdict()
        result = []
        for tag, attrs, position in self.nodes:
            if expected["tag"] and tag != expected["tag"]:
                continue
            if expected["id"] and attrs.get("id") != expected["id"]:
                continue
            if expected["class"] and expected["class"] not in attrs.get("class", "").split():
                continue
            if expected["attr"] and attrs.get(expected["attr"]) != expected["value"]:
                continue
            result.append((tag, attrs, position))
        return result


def _contract() -> dict[str, Any]:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


def _files() -> dict[str, str]:
    paths = {
        "src/simple_scratchpad/mode_catalog.py",
        "src/simple_scratchpad/web.py",
    }
    paths.update(
        f"src/simple_scratchpad/web_assets/{path.name}"
        for path in ASSET_ROOT.glob("*")
        if path.is_file()
    )
    return {path: (ROOT / path).read_text(encoding="utf-8") for path in paths}


def _html(files: dict[str, str]) -> _HtmlFacts:
    return _HtmlFacts(files["src/simple_scratchpad/web_assets/index.html"])


def _css(files: dict[str, str]) -> str:
    return files["src/simple_scratchpad/web_assets/style.css"]


def _css_blocks(source: str) -> list[tuple[str, str]]:
    without_comments = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return [
        (match.group(1).strip().split("}")[-1].strip(), match.group(2))
        for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", without_comments, flags=re.DOTALL)
    ]


def _css_block(source: str, selector: str) -> str | None:
    for candidate, body in _css_blocks(source):
        if candidate == selector:
            return body
    return None


def _declarations(body: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for declaration in body.split(";"):
        if ":" not in declaration:
            continue
        name, value = declaration.split(":", 1)
        result[name.strip()] = value.strip()
    return result


def _root_tokens(source: str) -> dict[str, str]:
    body = _css_block(source, ":root")
    assert body is not None
    return _declarations(body)


def _relative_luminance(color: str) -> float:
    assert re.fullmatch(r"#[0-9a-fA-F]{6}", color), f"unsupported color literal: {color}"
    channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first: str, second: str) -> float:
    bright, dark = sorted((_relative_luminance(first), _relative_luminance(second)), reverse=True)
    return (bright + 0.05) / (dark + 0.05)


def _evaluate(check: dict[str, Any], files: dict[str, str], removed: set[str] | None = None) -> bool:
    removed = removed or set()
    kind = check["class"]
    params = check.get("params", {})

    if kind == "files_exist":
        return all(path in files and path not in removed for path in params["paths"])
    if kind == "source_contains_all":
        source = files.get(params["path"], "") if params["path"] not in removed else ""
        return all(text in source for text in params["texts"])
    if kind == "source_contains_count":
        source = files.get(params["path"], "") if params["path"] not in removed else ""
        return source.count(params["text"]) == int(params["count"])
    if kind == "source_absent":
        return params["text"] not in files.get(params["path"], "")
    if kind == "source_absent_all_js":
        source = "\n".join(
            text for path, text in files.items() if path.endswith(".js") and path not in removed
        )
        return all(text not in source for text in params["texts"])
    if kind == "html_selector":
        return bool(_html(files).select(params["selector"]))
    if kind == "html_descendants":
        facts = _html(files)
        parents = facts.select(params["parent"])
        if len(parents) != 1:
            return False
        parent_position = parents[0][2]
        for selector in params["children"]:
            children = facts.select(selector)
            if len(children) != 1 or parent_position not in facts.ancestors[children[0][2]]:
                return False
        return True
    if kind == "html_ids":
        facts = _html(files)
        return all(facts.select(f"#{identity}") for identity in params["ids"])
    if kind in {"html_attribute", "html_attributes"}:
        nodes = _html(files).select(params["selector"])
        if not nodes:
            return False
        expected = params.get("attributes")
        if expected is None:
            expected = {params["name"]: params["value"]}
        return all(all(attrs.get(name) == value for name, value in expected.items()) for _, attrs, _ in nodes)
    if kind == "html_order":
        facts = _html(files)
        positions = []
        for identity in params["ids"]:
            nodes = facts.select(f"#{identity}")
            if len(nodes) != 1:
                return False
            positions.append(nodes[0][2])
        return positions == sorted(positions) and len(set(positions)) == len(positions)
    if kind == "html_controls_labeled":
        facts = _html(files)
        labels = {attrs.get("for") for tag, attrs, _ in facts.nodes if tag == "label" and attrs.get("for")}
        for tag, attrs, _ in facts.nodes:
            if tag not in {"input", "select", "textarea"} or attrs.get("type") == "hidden":
                continue
            identity = attrs.get("id")
            if attrs.get("aria-label") or attrs.get("aria-labelledby"):
                continue
            if not identity or identity not in labels:
                return False
        return True
    if kind == "html_dialogs_named":
        facts = _html(files)
        ids = {attrs.get("id") for _, attrs, _ in facts.nodes}
        dialogs = [(attrs, position) for tag, attrs, position in facts.nodes if tag == "dialog"]
        return bool(dialogs) and all(attrs.get("aria-labelledby") in ids for attrs, _ in dialogs)
    if kind == "html_icon_buttons_named":
        facts = _html(files)
        buttons = facts.select("button.command-button-icon")
        icons = facts.select("svg.command-icon")
        if not buttons or len(buttons) != len(icons):
            return False
        button_positions = {position for _, _, position in buttons}
        return all(
            attrs.get("aria-label")
            and attrs.get("title") == attrs.get("aria-label")
            and any(parent in button_positions for parent in facts.ancestors[position])
            for (_, attrs, _), (_, _, position) in zip(buttons, icons, strict=True)
        )
    if kind == "html_no_inline_assets":
        facts = _html(files)
        for tag, attrs, _ in facts.nodes:
            if "style" in attrs or tag == "style":
                return False
            if tag == "script" and not attrs.get("src"):
                return False
        return True
    if kind == "css_declaration":
        body = _css_block(_css(files), params["selector"])
        return body is not None and _declarations(body).get(params["property"]) == params["value"]
    if kind == "css_rule_contains":
        body = _css_block(_css(files), params["selector"])
        if body is None:
            return False
        normalized = " ".join(body.split())
        return all(" ".join(item.split()) in normalized for item in params["declarations"])
    if kind == "css_raw_colors_root_only":
        css = _css(files)
        for selector, body in _css_blocks(css):
            if ":root" in selector:
                continue
            if re.search(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|hsl|lab|lch|color)\(", body):
                return False
        return True
    if kind == "css_properties_tokenized":
        properties = set(params["properties"])
        for _, body in _css_blocks(_css(files)):
            for name, value in _declarations(body).items():
                if name in properties and "var(--space-" not in value:
                    return False
        return True
    if kind == "css_token_values_distinct":
        tokens = _root_tokens(_css(files))
        values = [tokens.get(name) for name in params["tokens"]]
        return all(values) and len(set(values)) == len(values)
    if kind == "css_contrast":
        tokens = _root_tokens(_css(files))
        try:
            ratio = _contrast(tokens[params["foreground"]], tokens[params["background"]])
        except (AssertionError, KeyError):
            return False
        return ratio + 1e-9 >= float(params["minimum"])
    if kind == "frontend_format_clean":
        for path, source in files.items():
            if path in removed or not path.endswith((".js", ".css")):
                continue
            lines = source.splitlines()
            if not lines or any(len(line) > 120 or line.count(";") > 1 for line in lines):
                return False
            if any(re.search(r";\s*(?:const|let|var|class|function)\b", line) for line in lines):
                return False
        return True
    if kind == "python_workspace_modes_structured":
        adapter = files.get("src/simple_scratchpad/web.py", "")
        catalog = files.get("src/simple_scratchpad/mode_catalog.py", "")
        return all(
            text in adapter
            for text in (
                "from .mode_catalog import available_mode_options, mode_definitions",
                '"modes": [item.as_dict() for item in mode_definitions(config.enabled_modes)],',
            )
        ) and all(
            text in catalog
            for text in (
                "class ModeDefinition:",
                "artifact_kind: ArtifactKind | None",
                "field_schema: tuple[str, ...]",
            )
        )
    if kind == "js_listener_ownership":
        return all(
            "addEventListener(" not in source
            for path, source in files.items()
            if path.endswith(".js") and not path.endswith("/app.js") and path not in removed
        )
    raise AssertionError(f"unknown check class: {kind}")


def _apply_fixture_change(
    files: dict[str, str],
    change: dict[str, Any],
) -> tuple[dict[str, str], set[str]]:
    changed = deepcopy(files)
    removed: set[str] = set()
    kind = change["kind"]
    path = change.get("path")
    if kind == "file_remove":
        removed.add(path)
    elif kind == "append":
        changed[path] = changed[path] + change["text"]
    elif kind == "replace_first":
        assert change["find"] in changed[path], (
            f"fixture source changed: {path}: {change['find']!r}"
        )
        changed[path] = changed[path].replace(change["find"], change["replace"], 1)
    elif kind == "swap_fragments":
        first, second = change["first"], change["second"]
        assert first in changed[path] and second in changed[path]
        sentinel = "__SCRATCHPAD_FIXTURE_SENTINEL__"
        changed[path] = changed[path].replace(first, sentinel, 1).replace(second, first, 1).replace(sentinel, second, 1)
    else:
        raise AssertionError(f"unsupported fixture change: {kind}")
    return changed, removed


def test_web_check_inventory_covers_every_required_aspect() -> None:
    contract = _contract()
    checks = contract["checks"]
    ids = [item["id"] for item in checks]
    assert len(ids) == len(set(ids))
    assert set(contract["required_aspects"]) <= {item["aspect"] for item in checks}
    automated = [item for item in checks if item["status"] == "automated"]
    assert len(automated) >= contract["min_checks"]
    for item in checks:
        assert item["expected"]["class"]
        assert item["fixture_change"]["kind"]


@pytest.mark.parametrize(
    "item",
    [item for item in _contract()["checks"] if item["status"] == "automated"],
    ids=lambda item: item["id"],
)
def test_automated_web_design_check(item: dict[str, Any]) -> None:
    files = _files()
    assert _evaluate(item["expected"], files), item["id"]


@pytest.mark.parametrize(
    "item",
    [item for item in _contract()["checks"] if item["status"] == "automated"],
    ids=lambda item: item["id"],
)
def test_each_web_check_detects_its_fixture_change(item: dict[str, Any]) -> None:
    files = _files()
    assert _evaluate(item["expected"], files), f"current source fails {item['id']}"
    changed, removed = _apply_fixture_change(files, item["fixture_change"])
    assert not _evaluate(item["expected"], changed, removed), (
        f"check did not detect its fixture change: {item['id']}: "
        f"{item['fixture_change']}"
    )


def test_manual_checks_are_not_counted_as_static_success() -> None:
    manual = [item for item in _contract()["checks"] if item["status"] == "manual"]
    assert manual
    assert all(item["expected"]["class"] == "manual_browser_test" for item in manual)
