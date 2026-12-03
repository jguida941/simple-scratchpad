from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

import pytest

import run as bootstrap


def configure_paths(monkeypatch, tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    environment = tmp_path / ".venv"
    monkeypatch.setattr(bootstrap, "ROOT", tmp_path)
    monkeypatch.setattr(bootstrap, "VENV", environment)
    monkeypatch.setattr(bootstrap, "FINGERPRINT", environment / ".nodepad-fingerprint.json")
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
    assert calls[0][0] == [
        str(python), "-I", "-m", "pip", "--isolated", "install",
        "--require-virtualenv", "--no-cache-dir", "--disable-pip-version-check",
        "-e", ".[gui,test]",
    ]
    assert all(kwargs.get("shell") is None for _, kwargs in calls)
    assert all(kwargs["env"]["PIP_CONFIG_FILE"] == os.devnull for _, kwargs in calls)
    assert calls[1][0] == [str(python), "-I", "-m", "pip", "--isolated", "check"]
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


def test_switching_to_cli_does_not_reinstall_or_forget_gui_extras(monkeypatch, tmp_path):
    configure_paths(monkeypatch, tmp_path)
    python = bootstrap.venv_python()
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    expected = bootstrap.desired_fingerprint(("gui", "web"))
    bootstrap.FINGERPRINT.write_text(json.dumps(expected), encoding="utf-8")
    monkeypatch.setattr(bootstrap, "environment_usable", lambda: True)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("pip must not run"))
    for extras in ((), ("web",), ("gui",), ("gui", "web")):
        assert bootstrap.ensure_environment(extras) == python
    assert json.loads(bootstrap.FINGERPRINT.read_text(encoding="utf-8")) == expected


def test_failed_install_invalidates_receipt_and_cannot_redirect_pip(monkeypatch, tmp_path):
    configure_paths(monkeypatch, tmp_path)
    python = bootstrap.venv_python()
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    bootstrap.FINGERPRINT.write_text(
        json.dumps(bootstrap.desired_fingerprint(("gui",))), encoding="utf-8"
    )
    monkeypatch.setattr(bootstrap, "environment_usable", lambda: True)
    monkeypatch.setenv("PIP_TARGET", str(tmp_path / "outside"))
    monkeypatch.setenv("PIP_CACHE_DIR", str(tmp_path / "cache"))

    def fail(args, **kwargs):
        assert "PIP_TARGET" not in kwargs["env"]
        assert "PIP_CACHE_DIR" not in kwargs["env"]
        assert "--no-cache-dir" in args
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        bootstrap.ensure_environment(("web",))
    assert not bootstrap.FINGERPRINT.exists()


def make_environment(path: Path) -> Path:
    path.mkdir()
    (path / "pyvenv.cfg").write_text(
        "home = synthetic\ninclude-system-site-packages = false\n", encoding="utf-8"
    )
    (path / "payload").write_bytes(b"synthetic dependency bytes")
    return path


def test_cleanup_previews_then_removes_only_recognized_checkout_environments(monkeypatch, tmp_path, capsys):
    environment = configure_paths(monkeypatch, tmp_path)
    make_environment(environment)
    old = make_environment(tmp_path / ".venv.quarantine-20261203T120000Z")
    unrelated = make_environment(tmp_path / ".venv.other")
    notes = tmp_path / "ideas"
    notes.mkdir()
    (notes / "keep.md").write_text("Owner note", encoding="utf-8")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("cleanup must not install"))
    assert bootstrap.main(["status"]) == 0
    assert bootstrap.main(["clean"]) == 0
    assert "Preview only" in capsys.readouterr().out
    assert environment.exists() and old.exists()
    assert bootstrap.main(["clean", "--quarantines-only", "--yes"]) == 0
    assert environment.exists() and not old.exists()
    assert bootstrap.main(["clean", "--yes"]) == 0
    assert not environment.exists()
    assert unrelated.exists()
    assert (notes / "keep.md").read_text(encoding="utf-8") == "Owner note"


def test_cleanup_refuses_unrecognized_directory_before_deleting_anything(monkeypatch, tmp_path):
    environment = configure_paths(monkeypatch, tmp_path)
    make_environment(environment)
    unknown = tmp_path / ".venv.quarantine-20261203T120000Z"
    unknown.mkdir()
    (unknown / "owner.txt").write_text("not identified as an environment", encoding="utf-8")
    with pytest.raises(ValueError, match="unrecognized environment"):
        bootstrap.main(["clean", "--yes"])
    assert environment.exists()
    assert (unknown / "owner.txt").exists()


def test_cleanup_refuses_linked_environment(monkeypatch, tmp_path):
    environment = configure_paths(monkeypatch, tmp_path)
    outside = make_environment(tmp_path / "other")
    try:
        environment.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks are unavailable on this host")
    with pytest.raises(ValueError, match="unrecognized environment"):
        bootstrap.main(["clean", "--yes"])
    assert environment.is_symlink()
    assert (outside / "payload").exists()


def test_cleanup_refuses_to_remove_interpreter_environment(monkeypatch, tmp_path):
    environment = configure_paths(monkeypatch, tmp_path)
    make_environment(environment)
    monkeypatch.setattr(bootstrap.sys, "prefix", str(environment))
    with pytest.raises(ValueError, match="Exit the environment"):
        bootstrap.main(["clean", "--yes"])
    assert environment.exists()


def test_gui_launch_requests_only_gui_dependencies(monkeypatch, tmp_path):
    configure_paths(monkeypatch, tmp_path)
    requests = []
    python = bootstrap.venv_python()

    def ensure(extras, *, refresh=False):
        requests.append(extras)
        return python

    monkeypatch.setattr(bootstrap, "ensure_environment", ensure)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0))
    assert bootstrap.main(["gui"]) == 0
    assert bootstrap.main(["web"]) == 0
    assert bootstrap.main(["cli", "list"]) == 0
    assert requests == [("gui",), ("web",), ()]


def test_real_interpreter_is_bound_to_the_checkout_and_cleanup_is_local(monkeypatch, tmp_path):
    environment = configure_paths(monkeypatch, tmp_path)
    subprocess.run(
        [bootstrap.bootstrap_python(), "-I", "-m", "venv", "--without-pip", str(environment)],
        check=True,
    )
    assert bootstrap.environment_usable()
    config = environment / "pyvenv.cfg"
    before = config.read_text(encoding="utf-8")
    assert "include-system-site-packages = false" in before
    config.write_text(
        before.replace("include-system-site-packages = false", "include-system-site-packages = true"),
        encoding="utf-8",
    )
    assert not bootstrap.environment_usable()
    assert bootstrap.main(["clean", "--yes"]) == 0
    assert not environment.exists()


@pytest.mark.parametrize("command", ["clean", "uninstall"])
def test_uninstall_alias_is_permanent_local_and_does_not_bootstrap(
    monkeypatch, tmp_path, capsys, command
):
    environment = configure_paths(monkeypatch, tmp_path)
    make_environment(environment)
    old = make_environment(tmp_path / ".venv.quarantine-20261203T120000Z")
    workspace = tmp_path / "nodepad.toml"
    workspace.write_text("owner configuration", encoding="utf-8")
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: pytest.fail("uninstall must not run a subprocess")
    )

    assert bootstrap.main([command, "--help"]) == 0
    assert bootstrap.main([command]) == 0
    assert environment.exists() and old.exists()
    assert bootstrap.main([command, "--yes"]) == 0
    assert not os.path.lexists(environment)
    assert not os.path.lexists(old)
    assert workspace.read_text(encoding="utf-8") == "owner configuration"
    assert "not moved to Trash" in capsys.readouterr().out
    assert bootstrap.main(["status"]) == 0
    assert bootstrap.main([command, "--yes"]) == 0
    assert not environment.exists()


@pytest.mark.parametrize(
    "flags, extras",
    [
        ([], ("gui", "web")),
        (["--cli-only"], ()),
        (["--gui-only"], ("gui",)),
        (["--web-only"], ("web",)),
    ],
)
def test_install_requests_only_the_selected_profile(monkeypatch, flags, extras):
    calls = []
    monkeypatch.setattr(
        bootstrap, "ensure_environment",
        lambda selected, *, refresh=False: calls.append((selected, refresh)),
    )
    assert bootstrap.main(["install", *flags]) == 0
    assert calls == [(extras, False)]


def test_help_and_invalid_maintenance_commands_never_install(monkeypatch):
    monkeypatch.setattr(
        bootstrap, "ensure_environment", lambda *a, **k: pytest.fail("must not install")
    )
    assert bootstrap.main(["--help"]) == 0
    assert bootstrap.main(["install", "--help"]) == 0
    with pytest.raises(ValueError, match="Unknown command"):
        bootstrap.main(["uninstal"])
    with pytest.raises(ValueError, match="at most one"):
        bootstrap.main(["install", "--gui-only", "--web-only"])
    with pytest.raises(ValueError, match="uninstall accepts only"):
        bootstrap.main(["uninstall", "--refresh", "--yes"])
