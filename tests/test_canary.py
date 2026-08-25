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
    assert "simple-scratchpad-canary-" not in serialized_report
    assert "simple-scratchpad-canary-" not in log
    attachment_commands = [
        record["command"]
        for record in report["commands"]
        if record["command"][3:4] == ["attach"]
    ]
    assert len(attachment_commands) == 1
    assert attachment_commands[0][-1].startswith("<CANARY>")
    assert not Path(attachment_commands[0][-1]).is_absolute()
    checksum_manifest = (output / "SHA256SUMS").read_bytes()
    assert b"\r\n" not in checksum_manifest
    assert checksum_manifest.endswith(b"\n")
