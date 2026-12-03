from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

from simple_scratchpad import ScratchpadRepository
from simple_scratchpad import cli as cli_module
from simple_scratchpad.cli import resolve_root
from simple_scratchpad.github_api import (
    GitHubAccount,
    GitHubDirectory,
    GitHubRepository,
)

ROOT = Path(__file__).resolve().parents[1]


def run_cli(root: Path, *args: str, input_text: str | None = None, extra_env: dict[str, str] | None = None):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, "-m", "simple_scratchpad.cli", "--root", str(root), *args],
        input=input_text,
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )


def test_cli_commands_outputs_and_exit_codes(tmp_path: Path):
    assert run_cli(tmp_path, "init", "--title", "CLI Test").returncode == 0
    created = run_cli(tmp_path, "add", "--category", "ideas", "--title", "CLI Note", "--stdin", input_text="searchable\n")
    assert created.returncode == 0 and created.stdout == "Created ideas/cli-note.md\n"
    listed = run_cli(tmp_path, "list")
    assert listed.stdout == "ideas/cli-note.md - CLI Note\n"
    assert "ideas/cli-note.md" in run_cli(tmp_path, "search", "searchable").stdout
    edited = run_cli(
        tmp_path,
        "edit",
        "ideas/cli-note.md",
        "--stdin",
        input_text="# CLI Note Edited\n\nreplacement\n",
    )
    assert edited.returncode == 0 and edited.stdout == "Updated ideas/cli-note.md\n"
    assert run_cli(tmp_path, "list").stdout == "ideas/cli-note.md - CLI Note Edited\n"
    assert run_cli(tmp_path, "reindex", "--check").returncode == 0
    assert run_cli(tmp_path, "doctor").stdout.startswith("OK: 1 note(s)")
    assert run_cli(tmp_path, "move", "missing.md", "ideas/").returncode == 1


def test_cli_health_checks_accept_a_fresh_empty_workspace(tmp_path: Path):
    initialized = run_cli(tmp_path, "init", "--title", "Empty CLI")

    doctor = run_cli(tmp_path, "doctor")
    checked = run_cli(tmp_path, "reindex", "--check")

    assert initialized.returncode == 0
    assert doctor.returncode == 0
    assert doctor.stdout.startswith("OK: 0 note(s)")
    assert checked.returncode == 0
    assert checked.stdout == "Catalog projections are current.\n"


def test_cli_trash_confirmation_and_restore(tmp_path: Path):
    run_cli(tmp_path, "init")
    run_cli(tmp_path, "add", "--category", "ideas", "--title", "Disposable")
    put = run_cli(tmp_path, "trash", "put", "ideas/disposable.md")
    entry_id = put.stdout.strip().rsplit(" ", 1)[-1]
    assert entry_id in run_cli(tmp_path, "trash", "list").stdout
    refused = run_cli(tmp_path, "trash", "empty")
    assert refused.returncode == 1 and "confirmation or --yes" in refused.stderr
    restored = run_cli(tmp_path, "trash", "restore", entry_id, "--target", "research/restored.md")
    assert restored.returncode == 0 and (tmp_path / "research" / "restored.md").is_file()


def test_cli_trash_empty_refuses_devnull_and_preserves_entries(tmp_path: Path):
    run_cli(tmp_path, "init")
    run_cli(tmp_path, "add", "--category", "ideas", "--title", "Keep Me")
    put = run_cli(tmp_path, "trash", "put", "ideas/keep-me.md")
    entry_id = put.stdout.strip().rsplit(" ", 1)[-1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")

    refused = subprocess.run(
        [
            sys.executable,
            "-m",
            "simple_scratchpad.cli",
            "--root",
            str(tmp_path),
            "trash",
            "empty",
        ],
        stdin=subprocess.DEVNULL,
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )

    assert refused.returncode == 1
    assert "trash empty requires interactive confirmation or --yes" in refused.stderr
    assert "Traceback" not in refused.stderr
    assert entry_id in run_cli(tmp_path, "trash", "list").stdout


def test_cli_trash_empty_handles_eof_from_character_device(
    tmp_path: Path, monkeypatch, capsys
):
    run_cli(tmp_path, "init")
    run_cli(tmp_path, "add", "--category", "ideas", "--title", "Keep Me")
    put = run_cli(tmp_path, "trash", "put", "ideas/keep-me.md")
    entry_id = put.stdout.strip().rsplit(" ", 1)[-1]

    class CharacterDeviceAtEof:
        @staticmethod
        def isatty() -> bool:
            return True

    monkeypatch.setattr(cli_module.sys, "stdin", CharacterDeviceAtEof())
    monkeypatch.setattr(
        "builtins.input",
        lambda _prompt="": (_ for _ in ()).throw(EOFError),
    )

    assert cli_module.main(["--root", str(tmp_path), "trash", "empty"]) == 1
    captured = capsys.readouterr()
    assert "trash empty requires interactive confirmation or --yes" in captured.err
    assert "Traceback" not in captured.err
    assert entry_id in run_cli(tmp_path, "trash", "list").stdout


def test_root_precedence(tmp_path: Path, monkeypatch):
    explicit, environment, default, cwd = [tmp_path / name for name in ("explicit", "environment", "default", "cwd")]
    for path in (explicit, environment, default, cwd):
        path.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("SCRATCHPAD_ROOT", str(environment))
    assert resolve_root(str(explicit), default) == explicit
    assert resolve_root(None, default) == environment
    monkeypatch.delenv("SCRATCHPAD_ROOT")
    assert resolve_root(None, default) == default
    assert resolve_root(None) == cwd


def test_compatibility_wrapper_uses_repository_fallback():
    result = subprocess.run([sys.executable, "scripts/capture.py", "--version"], cwd=ROOT, text=True, capture_output=True, check=False)
    assert result.returncode == 0 and result.stdout.strip() == "1.2.0"


def test_cli_edit_from_body_file_preserves_exact_text(tmp_path: Path):
    run_cli(tmp_path, "init")
    run_cli(tmp_path, "add", "--category", "ideas", "--title", "Body File")
    replacement = tmp_path / "replacement.txt"
    replacement.write_text("# From a file  \n\nExact trailing bytes.\n\n", encoding="utf-8", newline="")
    result = run_cli(tmp_path, "edit", "ideas/body-file.md", "--body-file", str(replacement))
    assert result.returncode == 0
    assert (tmp_path / "ideas" / "body-file.md").read_bytes() == replacement.read_bytes()


def test_cli_configured_editor_commits_only_after_success(tmp_path: Path):
    run_cli(tmp_path, "init")
    run_cli(tmp_path, "add", "--category", "ideas", "--title", "Editor")
    editor = tmp_path / "editor_helper.py"
    editor.write_text(
        "from pathlib import Path\nimport sys\nPath(sys.argv[1]).write_text('# Edited in terminal\\n\\nSaved.\\n', encoding='utf-8')\n",
        encoding="utf-8",
    )
    environment = {"VISUAL": f'"{sys.executable}" "{editor}"', "EDITOR": ""}
    result = run_cli(tmp_path, "edit", "ideas/editor.md", extra_env=environment)
    assert result.returncode == 0
    assert (tmp_path / "ideas" / "editor.md").read_text(encoding="utf-8") == "# Edited in terminal\n\nSaved.\n"

    failing = tmp_path / "failing_editor.py"
    failing.write_text("raise SystemExit(7)\n", encoding="utf-8")
    before = (tmp_path / "ideas" / "editor.md").read_bytes()
    result = run_cli(
        tmp_path,
        "edit",
        "ideas/editor.md",
        extra_env={"VISUAL": f'"{sys.executable}" "{failing}"', "EDITOR": ""},
    )
    assert result.returncode == 1
    assert (tmp_path / "ideas" / "editor.md").read_bytes() == before


def test_cli_can_add_destination_from_authenticated_github_choices(
    tmp_path: Path, monkeypatch, capsys
):
    ScratchpadRepository(tmp_path).initialize("GitHub CLI")

    class FakeGitHub:
        @staticmethod
        def account():
            return GitHubAccount("octocat")

        @staticmethod
        def repositories():
            return (
                GitHubRepository("octocat/notes", "main", True, False, True),
            )

        @staticmethod
        def branches(repository):
            assert repository == "octocat/notes"
            return ("main", "release")

        @staticmethod
        def directories(repository, branch):
            assert (repository, branch) == ("octocat/notes", "main")
            return (GitHubDirectory(""), GitHubDirectory("docs/notes"))

    answers = iter(["1", "1", "2", "course-notes"])
    monkeypatch.setattr(cli_module, "_github_api", lambda: FakeGitHub())
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    assert cli_module.main(["--root", str(tmp_path), "config", "destination", "browse"]) == 0
    destination = ScratchpadRepository(tmp_path).projection_manager.config.load().destinations[0]
    assert destination.repository == "octocat/notes"
    assert destination.directory == "docs/notes"
    assert destination.base_branch == "main"
    assert "Connected to GitHub as octocat" in capsys.readouterr().out


def test_cli_persists_category_preservation_policy(tmp_path: Path):
    result = run_cli(
        tmp_path, "config", "destination", "add", "work", "owner/project",
        "--directory", "docs/notes", "--catalog-path", "README.md",
        "--preserve-categories",
    )
    assert result.returncode == 0, result.stderr
    config = ScratchpadRepository(tmp_path).projection_manager.config
    assert config.load().destination("work").catalog_preserve_categories is True
    refused = run_cli(
        tmp_path, "config", "destination", "add", "invalid", "owner/project",
        "--preserve-categories",
    )
    assert refused.returncode != 0
    assert "requires a catalog_path" in refused.stderr
