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
