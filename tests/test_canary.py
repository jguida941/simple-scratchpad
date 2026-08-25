from __future__ import annotations

from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess

import pytest

from simple_scratchpad import canary


pytestmark = pytest.mark.gui


ROOT = Path(__file__).resolve().parents[1]


def load_idempotence_verifier():
    spec = importlib.util.spec_from_file_location(
        "install_idempotence_under_test",
        ROOT / "scripts" / "verify_install_idempotence.py",
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def test_idempotence_receipt_is_in_the_final_checksum_manifest(
    tmp_path: Path, monkeypatch
):
    verifier = load_idempotence_verifier()
    artifacts = tmp_path / "canary-artifacts"
    artifacts.mkdir()
    payloads = {
        "canary-report.json": b"{}\n",
        "canary.log": b"canary\n",
        "canary-gui.png": b"png",
    }
    for name, content in payloads.items():
        (artifacts / name).write_bytes(content)
    (artifacts / "SHA256SUMS").write_text(
        "".join(
            f"{sha256(content).hexdigest()}  {name}\n"
            for name, content in payloads.items()
        ),
        encoding="utf-8",
        newline="\n",
    )
    monkeypatch.setattr(verifier, "LOG", artifacts / "second-install.log")
    monkeypatch.setattr(
        verifier.subprocess,
        "run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            [], 0, stdout="dependency installation skipped\n", stderr=""
        ),
    )

    assert verifier.main() == 0

    manifest = (artifacts / "SHA256SUMS").read_bytes()
    assert b"\r\n" not in manifest
    entries = {
        name: checksum
        for checksum, name in (
            line.split("  ", 1)
            for line in manifest.decode("utf-8").splitlines()
        )
    }
    expected_names = {
        path.name
        for path in artifacts.iterdir()
        if path.is_file() and path.name != "SHA256SUMS"
    }
    assert set(entries) == expected_names
    for name, checksum in entries.items():
        assert checksum == sha256((artifacts / name).read_bytes()).hexdigest()
