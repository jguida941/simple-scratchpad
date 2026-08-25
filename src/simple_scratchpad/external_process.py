"""Cross-platform external command resolution without shell interpolation."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
from typing import Callable, Mapping, Sequence


Which = Callable[..., str | None]
Runner = Callable[..., subprocess.CompletedProcess[str]]
_BATCH_SUFFIXES = {".bat", ".cmd"}
_UNSAFE_BATCH_CHARACTERS = {"\r", "\n", "\x00"}


class ExternalProcessError(OSError):
    """An external command could not be represented or started safely."""


@dataclass(frozen=True)
class PreparedCommand:
    """A resolved subprocess invocation and its selected executable."""

    arguments: tuple[str, ...] | str
    executable: str | None
    resolved_program: Path
    batch: bool = False


def _environment_value(environment: Mapping[str, str] | None, name: str) -> str | None:
    source = os.environ if environment is None else environment
    expected = name.casefold()
    for key, value in source.items():
        if key.casefold() == expected:
            return value
    return None


def resolve_program(
    program: str,
    *,
    environment: Mapping[str, str] | None = None,
    which: Which = shutil.which,
) -> Path:
    """Resolve one program using the child process PATH and platform extensions."""

    if not program:
        raise FileNotFoundError("external command does not name a program")
    path = _environment_value(environment, "PATH")
    resolved = which(program, path=path)
    if resolved is None:
        raise FileNotFoundError(f"external command was not found: {program}")
    return Path(resolved).resolve(strict=False)


def _quote_batch_argument(value: str) -> str:
    """Quote one argument using cmd.exe's batch-file parsing rules."""

    if any(character in value for character in _UNSAFE_BATCH_CHARACTERS):
        raise ExternalProcessError(
            "Windows batch command arguments cannot contain NUL or line breaks"
        )
    quoted: list[str] = ['"']
    backslashes = 0
    for character in value:
        if character == "\\":
            backslashes += 1
            quoted.append(character)
            continue
        if character == '"':
            quoted.extend("\\" for _ in range(backslashes))
            quoted.append('"')
        elif character == "%":
            # A zero-length expansion prevents cmd.exe from interpreting the
            # following percent sign as a variable or batch parameter.
            quoted.append("%%cd:~,")
        backslashes = 0
        quoted.append(character)
    quoted.extend("\\" for _ in range(backslashes))
    quoted.append('"')
    return "".join(quoted)


def prepare_external_command(
    arguments: Sequence[str],
    *,
    environment: Mapping[str, str] | None = None,
    os_name: str | None = None,
    which: Which = shutil.which,
) -> PreparedCommand:
    """Resolve argv[0] and safely represent Windows batch-file invocations."""

    values = tuple(str(item) for item in arguments)
    if not values:
        raise ValueError("external command cannot be empty")
    resolved = resolve_program(values[0], environment=environment, which=which)
    selected_os = os.name if os_name is None else os_name
    if selected_os != "nt" or resolved.suffix.casefold() not in _BATCH_SUFFIXES:
        return PreparedCommand((str(resolved), *values[1:]), None, resolved)

    command_processor = _environment_value(environment, "COMSPEC")
    if command_processor:
        comspec = resolve_program(
            command_processor,
            environment=environment,
            which=which,
        )
    else:
        comspec = resolve_program("cmd.exe", environment=environment, which=which)
    if "%" in str(resolved) or '"' in str(resolved):
        raise ExternalProcessError(
            "Windows batch command paths cannot contain quotes or percent signs"
        )
    payload = " ".join(_quote_batch_argument(item) for item in (str(resolved), *values[1:]))
    command_line = f'{_quote_batch_argument(str(comspec))} /e:on /v:off /d /c "{payload}"'
    return PreparedCommand(command_line, str(comspec), resolved, batch=True)


def run_external(
    arguments: Sequence[str],
    *,
    environment: Mapping[str, str] | None = None,
    runner: Runner = subprocess.run,
    os_name: str | None = None,
    which: Which = shutil.which,
    **kwargs,
) -> subprocess.CompletedProcess[str]:
    """Resolve and execute an argument-array command without an ambient shell."""

    prepared = prepare_external_command(
        arguments,
        environment=environment,
        os_name=os_name,
        which=which,
    )
    options = dict(kwargs)
    if environment is not None:
        options["env"] = environment
    if prepared.executable is not None:
        options["executable"] = prepared.executable
    return runner(prepared.arguments, **options)
