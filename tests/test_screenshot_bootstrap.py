from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]


def load_generator():
    spec = importlib.util.spec_from_file_location(
        "screenshot_generator_under_test", ROOT / "scripts" / "generate_screenshots.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.gui
def test_host_interpreter_relaunches_the_project_environment(monkeypatch, tmp_path):
    generator = load_generator()
    calls = []
    project_environment = tmp_path / ".venv"
    project_python = project_environment / (
        Path("Scripts/python.exe") if generator.os.name == "nt" else Path("bin/python")
    )
    project_python.parent.mkdir(parents=True)
    project_python.write_text("", encoding="utf-8")
    script = Path(generator.__file__).resolve()
    original_resolve = Path.resolve

    aliases = {
        Path(sys._base_executable): tmp_path / "same-python",
        project_python: tmp_path / "same-python",
        Path(sys.base_prefix): tmp_path / "host-prefix",
        project_environment: tmp_path / "project-prefix",
    }

    def simulated_resolve(path, *args, **kwargs):
        if path in aliases:
            return aliases[path]
        return original_resolve(path, *args, **kwargs)

    class Relaunched(Exception):
        pass

    def relaunch(executable, arguments):
        calls.append((executable, arguments))
        raise Relaunched

    monkeypatch.setattr(generator.importlib.util, "find_spec", lambda _name: None)
    monkeypatch.setattr(generator, "ROOT", tmp_path)
    monkeypatch.setattr(generator.sys, "executable", sys._base_executable)
    monkeypatch.setattr(generator.sys, "prefix", sys.base_prefix)
    monkeypatch.setattr(generator.sys, "argv", [str(script)])
    monkeypatch.setattr(generator.os, "execv", relaunch)
    monkeypatch.setattr(Path, "resolve", simulated_resolve)

    with pytest.raises(Relaunched):
        generator.ensure_gui_interpreter()

    assert calls == [
        (
            str(project_python),
            [str(project_python), str(script)],
        )
    ]


@pytest.mark.gui
def test_available_gui_dependency_does_not_relaunch(monkeypatch):
    generator = load_generator()
    monkeypatch.setattr(generator.importlib.util, "find_spec", lambda _name: object())
    monkeypatch.setattr(
        generator.os,
        "execv",
        lambda *_args: pytest.fail("an available GUI dependency must not relaunch"),
    )

    generator.ensure_gui_interpreter()


@pytest.mark.gui
def test_trash_screenshot_transcript_redacts_run_specific_entry_identifier():
    generator = load_generator()
    entry_id = "20260825T120000Z-0123456789abcdef"

    transcript = generator.trash_workflow_text(
        f"Trashed ideas/example.md as {entry_id}\n",
        f"{entry_id} - ideas/example.md - Example - 2026-08-25T12:00:00Z\n",
        f"Restored {entry_id} to ideas/example.md\n",
        entry_id,
    )

    assert entry_id not in transcript
    assert "$ scratchpad trash restore <entry-id>" in transcript
    assert "Trashed ideas/example.md as <entry-id>" in transcript
    assert "<entry-id> - ideas/example.md" in transcript
    assert "<deleted-at>" in transcript
    assert "2026-08-25T12:00:00Z" not in transcript
    assert "Restored <entry-id> to ideas/example.md" in transcript
