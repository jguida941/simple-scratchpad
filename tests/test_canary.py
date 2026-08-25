from __future__ import annotations

import json
from pathlib import Path

import pytest

from simple_scratchpad import canary


pytestmark = pytest.mark.gui


def test_canary_report_records_runtime_inventory_and_controlled_tools(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    original_write_text = Path.write_text

    def windows_default_write_text(
        path: Path,
        data: str,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> int:
        if path.name == "SHA256SUMS" and newline is None:
            newline = "\r\n"
        return original_write_text(
            path,
            data,
            encoding=encoding,
            errors=errors,
            newline=newline,
        )

    monkeypatch.setattr(Path, "write_text", windows_default_write_text)
    output = tmp_path / "canary"
    assert canary.main(["--output", str(output)]) == 0
    report = json.loads((output / "canary-report.json").read_text(encoding="utf-8"))
    assert set(report["command_inventory"]) == {
        " ".join(command) for command in canary._command_inventory()
    }
    assert report["fake_tools"]["events"] > 0
    assert set(report["fake_tools"]["resolved"]) == {"gh", "canary-editor"}
    assert "authority" not in report
    assert "note" not in report
    serialized_report = json.dumps(report, sort_keys=True)
    log = (output / "canary.log").read_text(encoding="utf-8")
    assert (
        "simple-scratchpad-canary-" not in serialized_report
    ), "canary report retained a disposable path"
    assert "simple-scratchpad-canary-" not in log, "canary log retained a disposable path"
    attachment_records = [
        record
        for record in report["commands"]
        if record["command"][3:4] == ["attach"]
    ]
    assert len(attachment_records) == 3
    attachment_sources = [
        token
        for record in attachment_records
        for token in record["command"][4:]
        if token.endswith(".txt")
    ]
    assert {Path(source).name for source in attachment_sources} == {
        "synthetic-attachment.txt",
        "synthetic-linked-attachment.txt",
        "missing-attachment.txt",
    }
    assert all(source.startswith("<CANARY>") for source in attachment_sources)
    assert all(not Path(source).is_absolute() for source in attachment_sources)
    assert any(
        "<CANARY>" in record["stdout"] for record in attachment_records
    ), "canary stdout receipt did not exercise path sanitization"
    assert any(
        "<CANARY>" in record["stderr"] for record in attachment_records
    ), "canary stderr receipt did not exercise path sanitization"
    linked_record = next(
        record
        for record in attachment_records
        if any(
            Path(token).name == "synthetic-linked-attachment.txt"
            for token in record["command"][4:]
        )
    )
    missing_record = next(
        record
        for record in attachment_records
        if any(
            Path(token).name == "missing-attachment.txt"
            for token in record["command"][4:]
        )
    )
    linked_path = str(Path("<CANARY>") / "synthetic-linked-attachment.txt")
    missing_path = str(Path("<CANARY>") / "missing-attachment.txt")
    assert linked_record["stdout"] == (
        "Attached synthetic-linked-attachment.txt to "
        f"research/local-first-notes.md ({linked_path})\n"
    ), "canary stdout receipt did not use the exact placeholder"
    assert missing_record["stderr"] == (
        f"Error: attachment does not exist: {missing_path}\n"
    ), "canary stderr receipt did not use the exact placeholder"
    checksum_manifest = (output / "SHA256SUMS").read_bytes()
    assert b"\r\n" not in checksum_manifest
    assert checksum_manifest.endswith(b"\n")
