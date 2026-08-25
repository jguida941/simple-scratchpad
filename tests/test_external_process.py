from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from simple_scratchpad.external_process import (
    ExternalProcessError,
    prepare_external_command,
    resolve_program,
    run_external,
)


def test_windows_batch_command_is_resolved_and_ampersand_argument_is_quoted() -> None:
    environment = {
        "PATH": "/sandbox/tools",
        "COMSPEC": "/sandbox/system/cmd.exe",
    }
    resolutions = {
        "gh": "/sandbox/tools/gh.cmd",
        "/sandbox/system/cmd.exe": "/sandbox/system/cmd.exe",
    }

    def which(program: str, *, path: str | None = None) -> str | None:
        assert path == environment["PATH"]
        return resolutions.get(program)

    prepared = prepare_external_command(
        ["gh", "api", "user/repos?affiliation=owner&sort=updated"],
        environment=environment,
        os_name="nt",
        which=which,
    )
    resolved_tool = Path(resolutions["gh"]).resolve(strict=False)
    resolved_comspec = Path(resolutions[environment["COMSPEC"]]).resolve(strict=False)

    assert prepared.batch is True
    assert prepared.resolved_program == resolved_tool
    assert prepared.executable == str(resolved_comspec)
    assert prepared.arguments == (
        f'"{resolved_comspec}" /e:on /v:off /d /c '
        f'""{resolved_tool}" "api" '
        '"user/repos?affiliation=owner&sort=updated""'
    )


def test_windows_batch_command_escapes_percent_and_embedded_quotes() -> None:
    environment = {"PATH": "/tools", "COMSPEC": "/system/cmd.exe"}

    def which(program: str, *, path: str | None = None) -> str | None:
        assert path == environment["PATH"]
        return {
            "gh": "/tools/gh.cmd",
            "/system/cmd.exe": "/system/cmd.exe",
        }.get(program)

    prepared = prepare_external_command(
        ["gh", "api", 'repos/owner/name/git/trees/feature%2Fone\"quoted'],
        environment=environment,
        os_name="nt",
        which=which,
    )
    resolved_tool = Path("/tools/gh.cmd").resolve(strict=False)
    resolved_comspec = Path(environment["COMSPEC"]).resolve(strict=False)

    assert prepared.arguments == (
        f'"{resolved_comspec}" /e:on /v:off /d /c '
        f'""{resolved_tool}" "api" '
        '"repos/owner/name/git/trees/feature%%cd:~,%2Fone""quoted""'
    )


@pytest.mark.parametrize("unsafe", ["owner\rrepo", "owner\nrepo", "owner\x00repo"])
def test_windows_batch_command_rejects_command_line_breakout(
    unsafe: str,
) -> None:
    environment = {"PATH": "/tools", "COMSPEC": "/system/cmd.exe"}

    def which(program: str, *, path: str | None = None) -> str | None:
        assert path == environment["PATH"]
        return {
            "gh": "/tools/gh.cmd",
            "/system/cmd.exe": "/system/cmd.exe",
        }.get(program)

    with pytest.raises(ExternalProcessError):
        prepare_external_command(
            ["gh", "api", unsafe],
            environment=environment,
            os_name="nt",
            which=which,
        )


def test_regular_external_command_uses_resolved_program_and_child_environment() -> None:
    environment = {"PATH": "/controlled/bin"}
    calls: list[tuple[object, dict[str, object]]] = []

    def which(program: str, *, path: str | None = None) -> str | None:
        assert (program, path) == ("tool", environment["PATH"])
        return "/controlled/bin/tool"

    def runner(arguments, **kwargs):
        calls.append((arguments, kwargs))
        return subprocess.CompletedProcess(arguments, 0, stdout="ok", stderr="")

    result = run_external(
        ["tool", "one&two"],
        environment=environment,
        runner=runner,
        os_name="posix",
        which=which,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.stdout == "ok"
    assert calls == [
        (
            (str(Path("/controlled/bin/tool").resolve(strict=False)), "one&two"),
            {
                "text": True,
                "capture_output": True,
                "check": False,
                "env": environment,
            },
        )
    ]


def test_missing_external_command_fails_before_any_runner_is_called() -> None:
    called = False

    def runner(_arguments, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("runner should not be called")

    with pytest.raises(FileNotFoundError, match="missing-tool"):
        run_external(
            ["missing-tool"],
            environment={"PATH": "/controlled/bin"},
            runner=runner,
            which=lambda _program, **_kwargs: None,
        )
    assert called is False


@pytest.mark.skipif(os.name != "nt", reason="requires native cmd.exe batch parsing")
def test_native_windows_batch_target_receives_special_characters_as_one_argument(tmp_path: Path) -> None:
    capture = tmp_path / "capture.py"
    capture.write_text(
        "import json, sys\nprint(json.dumps(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    batch = tmp_path / "argument-probe.cmd"
    batch.write_text(
        f'@"{sys.executable}" "{capture}" %*\r\n',
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["PATH"] = f"{tmp_path}{os.pathsep}{environment.get('PATH', '')}"

    result = run_external(
        ["argument-probe", 'owner&sort=updated%2F\"quoted'],
        environment=environment,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert json.loads(result.stdout) == ['owner&sort=updated%2F"quoted']


def test_resolve_program_uses_the_child_path() -> None:
    observed: list[str | None] = []

    def which(_program: str, *, path: str | None = None) -> str:
        observed.append(path)
        return "/chosen/tool"

    assert resolve_program(
        "tool",
        environment={"Path": "/child/path"},
        which=which,
    ) == Path("/chosen/tool").resolve(strict=False)
    assert observed == ["/child/path"]
