from __future__ import annotations

import json
from pathlib import Path
import subprocess

import run as bootstrap


def configure_paths(monkeypatch, tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    environment = tmp_path / ".venv"
    monkeypatch.setattr(bootstrap, "ROOT", tmp_path)
    monkeypatch.setattr(bootstrap, "VENV", environment)
    monkeypatch.setattr(bootstrap, "FINGERPRINT", environment / ".scratchpad-fingerprint.json")
    return environment


def test_unusable_environment_is_quarantined_not_deleted(monkeypatch, tmp_path):
    environment = configure_paths(monkeypatch, tmp_path)
    environment.mkdir()
    evidence = environment / "keep-me.txt"
    evidence.write_text("recoverable", encoding="utf-8")
    quarantined = bootstrap.quarantine_environment()
    assert not environment.exists()
    assert (quarantined / "keep-me.txt").read_text(encoding="utf-8") == "recoverable"


def test_matching_fingerprint_skips_dependency_install(monkeypatch, tmp_path):
    environment = configure_paths(monkeypatch, tmp_path)
    python = bootstrap.venv_python()
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    expected = bootstrap.desired_fingerprint(("gui",))
    bootstrap.FINGERPRINT.write_text(json.dumps(expected), encoding="utf-8")
    monkeypatch.setattr(bootstrap, "environment_usable", lambda: True)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("pip must be skipped")))
    assert bootstrap.ensure_environment(("gui",)) == python


def test_changed_fingerprint_reconciles_with_argument_array_and_no_shell(monkeypatch, tmp_path):
    environment = configure_paths(monkeypatch, tmp_path)
    python = bootstrap.venv_python()
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    monkeypatch.setattr(bootstrap, "environment_usable", lambda: True)
    calls = []

    def record(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", record)
    assert bootstrap.ensure_environment(("gui", "test")) == python
    assert calls[0][0] == [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-e", ".[gui,test]"]
    assert calls[0][1].get("shell") is None
    assert json.loads(bootstrap.FINGERPRINT.read_text(encoding="utf-8"))["extras"] == ["gui", "test"]


def test_test_command_composes_gui_and_gui_test_dependencies(monkeypatch, tmp_path):
    configure_paths(monkeypatch, tmp_path)
    python = bootstrap.venv_python()
    requested = []
    calls = []

    def ensure(extras, *, refresh=False):
        requested.append((extras, refresh))
        return python

    def record(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(bootstrap, "ensure_environment", ensure)
    monkeypatch.setattr(subprocess, "run", record)

    assert bootstrap.main(["test", "-q"]) == 0
    assert requested == [(("gui", "gui-test", "web", "test"), False)]
    assert calls[0][0] == [str(python), "-m", "pytest", "-q"]
