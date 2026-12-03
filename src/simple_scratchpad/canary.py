"""Clean repository-boot canary used locally and by the CI matrix.

The canary drives public front doors against synthetic files only. Its fake
``gh`` command translates the configured canary repository into a disposable
local bare Git remote, so preview and submission logic run without credentials,
network access, or writes to a real repository.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from . import __version__
from .core import readme_outside_index
from .external_process import resolve_program
from .github_api import REPOSITORIES_ENDPOINT


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _receipt_path_spellings(path: Path) -> tuple[str, ...]:
    return tuple(sorted({str(path), str(path.resolve())}, key=len, reverse=True))


def _sanitize_receipt_text(value: str, *, root: Path, base: Path) -> str:
    sanitized = value
    for spelling in _receipt_path_spellings(root):
        sanitized = sanitized.replace(spelling, "<SCRATCHPAD>")
    for spelling in _receipt_path_spellings(base):
        sanitized = sanitized.replace(spelling, "<CANARY>")
    return sanitized


def _command_receipt(
    arguments: list[str],
    result: subprocess.CompletedProcess[str],
    *,
    root: Path,
    base: Path,
) -> dict[str, object]:
    """Build one path-sanitized command receipt for persistent artifacts."""

    sanitized_arguments = [
        _sanitize_receipt_text(argument, root=root, base=base)
        for argument in arguments
    ]
    sanitized_out = _sanitize_receipt_text(result.stdout, root=root, base=base)
    sanitized_err = _sanitize_receipt_text(result.stderr, root=root, base=base)
    return {
        "command": [
            "scratchpad",
            "--root",
            "<SCRATCHPAD>",
            *sanitized_arguments,
        ],
        "exit_code": result.returncode,
        "stdout_sha256": digest(sanitized_out.encode()),
        "stderr_sha256": digest(sanitized_err.encode()),
        "stdout": sanitized_out,
        "stderr": sanitized_err,
    }


def _command_inventory() -> tuple[tuple[str, ...], ...]:
    """Derive public command leaves from the live recursive argparse tree."""

    from .cli import build_parser

    found: set[tuple[str, ...]] = set()

    def visit(parser: argparse.ArgumentParser, prefix: tuple[str, ...] = ()) -> None:
        for action in parser._actions:
            choices = getattr(action, "choices", None)
            if not isinstance(choices, dict):
                continue
            for name, child in choices.items():
                command = (*prefix, name)
                if callable(child.get_default("func")):
                    found.add(command)
                visit(child, command)

    visit(build_parser())
    return tuple(sorted(found))


def _checked(arguments: list[str], *, cwd: Path, environment: dict[str, str]) -> str:
    result = subprocess.run(
        arguments,
        cwd=cwd,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"canary setup failed ({' '.join(arguments)}): "
            f"{result.stderr.strip() or result.stdout.strip()}"
        )
    return result.stdout


def _prepare_destination(base: Path, environment: dict[str, str]) -> Path:
    """Create a local main-branch remote for exact-diff promotion exercises."""

    seed = base / "destination-seed"
    remote = base / "destination.git"
    seed.mkdir()
    _checked(["git", "init"], cwd=seed, environment=environment)
    _checked(["git", "config", "user.name", "Scratchpad Canary"], cwd=seed, environment=environment)
    _checked(
        ["git", "config", "user.email", "scratchpad-canary@example.invalid"],
        cwd=seed,
        environment=environment,
    )
    (seed / "README.md").write_bytes(
        b"# Synthetic destination\n\nOwner introduction.\n\n"
        b"<!-- SCRATCHPAD_INDEX_START -->\n\n"
        b"- [Existing destination note](docs/notes/existing.md)\n\n"
        b"<!-- SCRATCHPAD_INDEX_END -->\n\nOwner footer.\n"
    )
    (seed / "docs" / "notes").mkdir(parents=True)
    (seed / "docs" / "notes" / "existing.md").write_bytes(b"# Existing destination note\n")
    _checked(["git", "add", "README.md", "docs/notes/existing.md"], cwd=seed, environment=environment)
    _checked(["git", "commit", "-m", "Initialize synthetic destination"], cwd=seed, environment=environment)
    _checked(["git", "branch", "-M", "main"], cwd=seed, environment=environment)
    _checked(["git", "init", "--bare", str(remote)], cwd=base, environment=environment)
    _checked(["git", "remote", "add", "origin", str(remote)], cwd=seed, environment=environment)
    _checked(["git", "push", "-u", "origin", "main"], cwd=seed, environment=environment)
    _checked(
        ["git", "--git-dir", str(remote), "symbolic-ref", "HEAD", "refs/heads/main"],
        cwd=base,
        environment=environment,
    )
    return remote


def _write_fake_tools(directory: Path) -> None:
    """Install cross-platform canary-only ``gh`` and editor commands."""

    directory.mkdir()
    gh_script = directory / "gh"
    gh_script.write_text(
        f"""#!{sys.executable}
import os
import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

arguments = sys.argv[1:]
pr_file = Path(os.environ["SCRATCHPAD_CANARY_TOOL_LOG"]).with_suffix(".prs.json")

def pull_requests():
    return json.loads(pr_file.read_text(encoding="utf-8")) if pr_file.exists() else []

def remote_revision(branch):
    return subprocess.check_output(
        ["git", "--git-dir", os.environ["SCRATCHPAD_CANARY_REMOTE"], "rev-parse", "refs/heads/" + branch],
        text=True,
    ).strip()

with open(os.environ["SCRATCHPAD_CANARY_TOOL_LOG"], "a", encoding="utf-8") as log:
    print(json.dumps({{"tool": "gh", "arguments": arguments}}), file=log)
if arguments[:2] == ["auth", "status"]:
    raise SystemExit(0)
if arguments[:1] == ["api"]:
    endpoint = arguments[-1]
    if endpoint == "user":
        print(json.dumps({{"login": "scratchpad-canary", "name": "Scratchpad Canary"}}))
        raise SystemExit(0)
    if endpoint.startswith("user/repos?"):
        print(json.dumps([[{{
            "full_name": "canary/destination",
            "default_branch": "main",
            "private": True,
            "archived": False,
            "permissions": {{"push": True}},
        }}]]))
        raise SystemExit(0)
    if endpoint == "repos/canary/destination/branches?per_page=100":
        print(json.dumps([[{{"name": "main"}}]]))
        raise SystemExit(0)
    if endpoint == "repos/canary/destination/git/trees/main?recursive=1":
        print(json.dumps({{
            "truncated": False,
            "tree": [{{"path": "docs", "type": "tree"}}, {{"path": "docs/notes", "type": "tree"}}],
        }}))
        raise SystemExit(0)
    if endpoint.startswith("repos/canary/destination/pulls?"):
        owner, head = parse_qs(urlsplit(endpoint).query)["head"][0].split(":", 1)
        assert owner == "canary"
        print(json.dumps([[pr for pr in pull_requests() if pr["head"]["ref"] == head]]))
        raise SystemExit(0)
    print("unsupported canary gh api endpoint", endpoint, file=sys.stderr)
    raise SystemExit(2)
if arguments[:2] == ["repo", "clone"]:
    command = ["git", "clone", os.environ["SCRATCHPAD_CANARY_REMOTE"], arguments[3]]
    if "--" in arguments:
        command.extend(arguments[arguments.index("--") + 1:])
    raise SystemExit(subprocess.run(command, check=False).returncode)
if arguments[:2] == ["pr", "create"]:
    if os.environ.get("SCRATCHPAD_CANARY_FAIL_PR_CREATE") == "1":
        print("injected canary PR creation refusal after push", file=sys.stderr)
        raise SystemExit(1)
    assert arguments[arguments.index("--repo") + 1] == "canary/destination"
    branch = arguments[arguments.index("--head") + 1]
    base = arguments[arguments.index("--base") + 1]
    records = pull_requests()
    url = "https://github.invalid/canary/destination/pull/" + str(len(records) + 1)
    records.append({{
        "state": "open", "draft": "--draft" in arguments, "html_url": url,
        "head": {{"ref": branch, "sha": remote_revision(branch), "repo": {{"full_name": "canary/destination"}}}},
        "base": {{"ref": base, "sha": remote_revision(base), "repo": {{"full_name": "canary/destination"}}}},
    }})
    pr_file.write_text(json.dumps(records), encoding="utf-8")
    print(url)
    raise SystemExit(0)
print("unsupported canary gh command", arguments, file=sys.stderr)
raise SystemExit(2)
""",
        encoding="utf-8",
    )
    gh_script.chmod(0o755)
    (directory / "gh.cmd").write_text(
        f'@"{sys.executable}" "{gh_script}" %*\r\n',
        encoding="utf-8",
    )

    editor_script = directory / "canary-editor"
    editor_script.write_text(
        f"""#!{sys.executable}
import json
import os
import sys

with open(os.environ["SCRATCHPAD_CANARY_TOOL_LOG"], "a", encoding="utf-8") as log:
    print(json.dumps({{"tool": "editor", "arguments": sys.argv[1:]}}), file=log)
raise SystemExit(0)
""",
        encoding="utf-8",
    )
    editor_script.chmod(0o755)
    (directory / "canary-editor.cmd").write_text(
        f'@"{sys.executable}" "{editor_script}" %*\r\n',
        encoding="utf-8",
    )


def _assert_fake_tool_resolution(
    directory: Path,
    environment: dict[str, str],
) -> dict[str, str]:
    """Fail before the canary can reach any ambient editor or GitHub client."""

    resolved: dict[str, str] = {}
    expected = directory.resolve()
    for program in ("gh", "canary-editor"):
        selected = resolve_program(program, environment=environment)
        if selected.parent.resolve() != expected:
            raise RuntimeError(
                f"canary tool escaped its sandbox: {program} resolved to {selected}"
            )
        resolved[program] = selected.name
    return resolved


def _probe_web(root: Path, environment: dict[str, str]) -> dict[str, object]:
    """Start the installed loopback server and hash its public read surfaces."""

    try:
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = int(reservation.getsockname()[1])
    except PermissionError:
        return _probe_web_asgi(root)

    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "simple_scratchpad.web",
            "--root",
            str(root),
            "--port",
            str(port),
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=environment,
    )
    payloads: dict[str, bytes] = {}
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if process.poll() is not None:
                break
            try:
                for route in ("/", "/api/v1/workspace", "/assets/app.js", "/assets/style.css"):
                    with urlopen(f"http://127.0.0.1:{port}{route}", timeout=2) as response:
                        if response.status != 200:
                            raise RuntimeError(f"web route returned {response.status}: {route}")
                        payloads[route] = response.read()
                break
            except OSError:
                time.sleep(0.1)
        if len(payloads) != 4:
            raise RuntimeError("installed web front door did not become ready")
    finally:
        process.terminate()
        try:
            stdout, stderr = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate(timeout=5)

    return {
        "transport": "loopback-http",
        "routes": {
            route: {"bytes": len(payload), "sha256": digest(payload)}
            for route, payload in sorted(payloads.items())
        },
        "exit_code": process.returncode,
        "stdout_sha256": digest(stdout.replace(str(root), "<SCRATCHPAD>").encode()),
        "stderr_sha256": digest(stderr.replace(str(root), "<SCRATCHPAD>").encode()),
    }


def _probe_web_asgi(root: Path) -> dict[str, object]:
    """Exercise the installed ASGI surface when a sandbox denies all sockets."""

    from .web import create_web_app

    app = create_web_app(root)

    async def request(path: str) -> tuple[int, bytes]:
        status = 0
        chunks: list[bytes] = []
        sent_request = False

        async def receive() -> dict[str, object]:
            nonlocal sent_request
            if not sent_request:
                sent_request = True
                return {"type": "http.request", "body": b"", "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message: dict[str, object]) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            elif message["type"] == "http.response.body":
                chunks.append(bytes(message.get("body", b"")))

        await app(
            {
                "type": "http",
                "asgi": {"version": "3.0", "spec_version": "2.3"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": path,
                "raw_path": path.encode(),
                "query_string": b"",
                "root_path": "",
                "headers": [(b"host", b"testserver")],
                "client": ("testclient", 50000),
                "server": ("testserver", 80),
                "state": {},
            },
            receive,
            send,
        )
        return status, b"".join(chunks)

    payloads: dict[str, bytes] = {}
    for route in ("/", "/api/v1/workspace", "/assets/app.js", "/assets/style.css"):
        status, payload = asyncio.run(request(route))
        if status != 200:
            raise RuntimeError(f"in-process web route returned {status}: {route}")
        payloads[route] = payload
    return {
        "transport": "in-process-asgi-socket-denied",
        "routes": {
            route: {"bytes": len(payload), "sha256": digest(payload)}
            for route, payload in sorted(payloads.items())
        },
        "exit_code": 0,
        "stdout_sha256": digest(b""),
        "stderr_sha256": digest(b""),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the installed Scratchpad front-door canary")
    parser.add_argument("--output", default="canary-artifacts")
    args = parser.parse_args(argv)
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, object]] = []

    with tempfile.TemporaryDirectory(prefix="simple-scratchpad-canary-") as raw:
        base = Path(raw)
        root = base / "demo-scratchpad"
        root.mkdir()
        tools = base / "tools"
        _write_fake_tools(tools)
        environment = os.environ.copy()
        environment["PATH"] = f"{tools}{os.pathsep}{environment.get('PATH', '')}"
        environment["VISUAL"] = "canary-editor"
        environment["EDITOR"] = "canary-editor"
        environment["GIT_CONFIG_COUNT"] = "1"
        environment["GIT_CONFIG_KEY_0"] = "core.autocrlf"
        environment["GIT_CONFIG_VALUE_0"] = "false"
        environment["GIT_AUTHOR_NAME"] = "Scratchpad Canary"
        environment["GIT_AUTHOR_EMAIL"] = "scratchpad-canary@example.invalid"
        environment["GIT_COMMITTER_NAME"] = "Scratchpad Canary"
        environment["GIT_COMMITTER_EMAIL"] = "scratchpad-canary@example.invalid"
        tool_log = base / "canary-tools.jsonl"
        environment["SCRATCHPAD_CANARY_TOOL_LOG"] = str(tool_log)
        resolved_tools = _assert_fake_tool_resolution(tools, environment)
        remote = _prepare_destination(base, environment)
        environment["SCRATCHPAD_CANARY_REMOTE"] = str(remote)

        def run(
            arguments: list[str],
            input_text: str | None = None,
            expected: int = 0,
            stdin: int | None = None,
        ) -> subprocess.CompletedProcess[str]:
            command = [
                sys.executable,
                "-m",
                "simple_scratchpad.cli",
                "--root",
                str(root),
                *arguments,
            ]
            options: dict[str, object] = {
                "text": True,
                "capture_output": True,
                "env": environment,
                "check": False,
            }
            if input_text is not None:
                options["input"] = input_text
            if stdin is not None:
                options["stdin"] = stdin
            result = subprocess.run(command, **options)

            record = _command_receipt(
                arguments,
                result,
                root=root,
                base=base,
            )
            records.append(record)
            if result.returncode != expected:
                recorded_command = record["command"]
                recorded_stderr = record["stderr"]
                assert isinstance(recorded_command, list)
                assert isinstance(recorded_stderr, str)
                raise RuntimeError(
                    f"canary command failed ({result.returncode}): "
                    f"{' '.join(recorded_command[3:])}\n{recorded_stderr}"
                )
            return result

        run(["init", "--title", "Canary Scratchpad"])
        run(["doctor"])
        run(["reindex", "--check"])
        initialized = (root / "README.md").read_text(encoding="utf-8")
        (root / "README.md").write_text(
            f"CANARY-PREFIX  \n\n{initialized}\nCANARY-SUFFIX  \n\n\n",
            encoding="utf-8",
        )
        outside = readme_outside_index((root / "README.md").read_text(encoding="utf-8"))

        def assert_projection_safety() -> None:
            current = (root / "README.md").read_text(encoding="utf-8")
            if readme_outside_index(current) != outside:
                raise AssertionError("README content outside generated markers changed")

        run(["config", "init", "--preset", "legacy"])
        run(["config", "show"])
        run(["config", "get", "appearance.theme"])
        run(["config", "set", "appearance.theme", '"dark"'])
        run(["config", "unset", "appearance.font_scale"])
        run(["config", "backup", "list"])
        backup_name = next((root / ".scratchpad" / "config-backups").glob("scratchpad-*.toml")).name
        run(["config", "backup", "restore", backup_name])
        run(["config", "edit"])
        run(["config", "validate"])
        run(
            [
                "config",
                "destination",
                "add",
                "canary",
                "canary/destination",
                "--directory",
                "docs/notes",
                "--base-branch",
                "main",
            ]
        )
        browsed = run(
            ["config", "destination", "browse"],
            "1\n1\n3\napi-canary\n",
        )
        if "canary/destination/docs/notes" not in browsed.stdout:
            raise AssertionError("API-backed destination browse did not report its chosen folder")
        run(["config", "destination", "add", "remove-me", "canary/remove-me"])
        run(["config", "destination", "list"])
        run(["config", "destination", "remove", "remove-me"])
        run(
            [
                "config",
                "projection",
                "add",
                "task-catalog",
                "docs/task-catalog.md",
                "--kind",
                "task",
            ]
        )
        run(["config", "projection", "list"])

        run(
            [
                "add",
                "--category",
                "classes",
                "--course",
                "CS410",
                "--title",
                "Control Flow",
                "--stdin",
            ],
            "Dominators and loops.\n",
        )
        assert_projection_safety()
        run(
            [
                "add",
                "--kind",
                "research",
                "--category",
                "research",
                "--title",
                "Local First Notes",
                "--destination",
                "knowledge-tools",
                "--question",
                "Which conflicts need review?",
                "--tag",
                "publish",
                "--stdin",
            ],
            "Markdown stays canonical.\n",
        )
        run(
            [
                "add",
                "--kind",
                "task",
                "--format",
                "text",
                "--category",
                "tasks",
                "--title",
                "Ship Release",
                "--priority",
                "high",
                "--due",
                "2026-08-20",
                "--stdin",
            ],
            "Run the release checklist.\n",
        )
        run(
            [
                "add",
                "--kind",
                "snippet",
                "--category",
                "code",
                "--title",
                "Retry Helper",
                "--language",
                "python",
                "--stdin",
            ],
            "def retry():\n    pass\n",
        )
        assert_projection_safety()
        run(["show", "tasks/ship-release.txt", "--json"])
        run(["list", "--kind", "task"])
        run(["search", "canonical", "--kind", "research"])
        run(
            [
                "edit",
                "research/local-first-notes.md",
                "--stdin",
                "--status",
                "active",
                "--tags",
                "publish,local-first",
            ],
            "# Local First Notes\n\n+Edited Markdown stays canonical.\n",
        )
        attachment = base / "synthetic-attachment.txt"
        attachment.write_text("synthetic attachment\n", encoding="utf-8")
        run(["attach", "research/local-first-notes.md", str(attachment)])
        linked_attachment = base / "synthetic-linked-attachment.txt"
        linked_attachment.write_text("synthetic linked attachment\n", encoding="utf-8")
        run(
            [
                "attach",
                "research/local-first-notes.md",
                str(linked_attachment),
                "--link",
            ]
        )
        missing_attachment = base / "missing-attachment.txt"
        run(
            ["attach", "research/local-first-notes.md", str(missing_attachment)],
            expected=1,
        )
        run(["move", "research/local-first-notes.md", "ideas/"])
        assert_projection_safety()
        run(["reindex"])
        run(["reindex", "--check"])
        if "Ship Release" not in (root / "docs" / "task-catalog.md").read_text(encoding="utf-8"):
            raise AssertionError("filtered task catalog did not contain the task control")
        run(["config", "projection", "remove", "task-catalog"])

        prepared = run(
            [
                "promote",
                "prepare",
                "--destination",
                "canary",
                "ideas/local-first-notes.md",
            ]
        )
        promotion_id = prepared.stdout.split()[1].rstrip(".")
        run(["promote", "list"])
        preview = run(["promote", "preview", promotion_id])
        if "+++ b/docs/notes/local-first-notes.md" not in preview.stdout:
            raise AssertionError("promotion preview did not expose the expected target diff")
        submitted = run(["promote", "submit", promotion_id, "--yes"])
        if "https://github.invalid/" not in submitted.stdout:
            raise AssertionError("promotion submission did not return the synthetic draft PR URL")

        # Exercise the public CLI's catalog-enabled path using a separate plan.
        # The destination is still the same disposable bare Git repository.
        from .promotion import PromotionService
        from .application import ScratchpadApplication

        def remote_bytes(ref: str, relative: str) -> bytes:
            return subprocess.check_output(
                ["git", "--git-dir", str(remote), "show", f"{ref}:{relative}"],
                cwd=base, env=environment,
            )

        base_revision = _checked(
            ["git", "--git-dir", str(remote), "rev-parse", "refs/heads/main"],
            cwd=base, environment=environment,
        ).strip()
        base_readme = remote_bytes("main", "README.md")
        source_bytes = (root / "ideas/local-first-notes.md").read_bytes()
        local_readme = (root / "README.md").read_bytes()
        run([
            "config", "destination", "add", "catalog-canary", "canary/destination",
            "--directory", "docs/notes", "--base-branch", "main",
            "--catalog-path", "README.md", "--catalog-marker", "legacy-readme",
        ])
        prepared_catalog = run([
            "promote", "prepare", "--destination", "catalog-canary", "ideas/local-first-notes.md",
        ])
        catalog_id = prepared_catalog.stdout.split()[1].rstrip(".")
        catalog_preview = run(["promote", "preview", catalog_id])
        if (
            "+++ b/README.md" not in catalog_preview.stdout
            or "+++ b/docs/notes/local-first-notes.md" not in catalog_preview.stdout
            or "[Local First Notes](docs/notes/local-first-notes.md)" not in catalog_preview.stdout
        ):
            raise AssertionError("catalog CLI preview did not expose the combined changes")
        plans = PromotionService(ScratchpadApplication(root))
        reviewed = plans.read(catalog_id)
        run(["promote", "submit", catalog_id], expected=1)
        # Refuse only the synthetic PR request, after the actual Git push.
        environment["SCRATCHPAD_CANARY_FAIL_PR_CREATE"] = "1"
        try:
            interrupted = run(["promote", "submit", catalog_id, "--yes"], expected=1)
        finally:
            environment.pop("SCRATCHPAD_CANARY_FAIL_PR_CREATE", None)
        pending = plans.read(catalog_id)
        if (
            "Publication incomplete" not in interrupted.stderr
            or pending.state != "pushed"
            or not pending.branch
            or not pending.publication_commit
        ):
            raise AssertionError("catalog CLI did not record its partial publication")
        remote_head = _checked(
            ["git", "--git-dir", str(remote), "rev-parse", pending.branch],
            cwd=base, environment=environment,
        ).strip()
        if remote_head != pending.publication_commit:
            raise AssertionError("saved publication commit differs from remote branch")
        if run(["promote", "preview", catalog_id]).stdout != catalog_preview.stdout:
            raise AssertionError("recovery preview differs from the originally reviewed diff")
        if pending.branch not in run(["promote", "list"]).stdout:
            raise AssertionError("incomplete publication is not discoverable through CLI")
        # Each run() launches a fresh CLI process with no previous in-memory plan.
        run(["promote", "submit", catalog_id, "--yes"])
        published = plans.read(catalog_id)
        if (
            published.state != "submitted"
            or published.branch != pending.branch
            or published.publication_commit != remote_head
            or _checked(
                ["git", "--git-dir", str(remote), "rev-parse", published.branch],
                cwd=base, environment=environment,
            ).strip() != remote_head
        ):
            raise AssertionError("catalog CLI recovery did not retain the exact publication commit")
        committed_readme = remote_bytes(published.branch, "README.md")
        if readme_outside_index(committed_readme.decode("utf-8")) != readme_outside_index(
            base_readme.decode("utf-8")
        ):
            raise AssertionError("catalog publication changed owner README bytes")
        if (
            b"[Existing destination note](docs/notes/existing.md)" not in committed_readme
            or b"[Local First Notes](docs/notes/local-first-notes.md)" not in committed_readme
            or remote_bytes(published.branch, "docs/notes/local-first-notes.md") != source_bytes
        ):
            raise AssertionError("catalog publication did not preserve and index the exact notes")
        parent_and_tree = _checked(
            ["git", "--git-dir", str(remote), "show", "-s", "--format=%P %T", published.branch],
            cwd=base, environment=environment,
        ).strip().split()
        if parent_and_tree != [base_revision, reviewed.preview_tree]:
            raise AssertionError("published Git tree or parent differs from the reviewed plan")
        if (
            remote_bytes("main", "README.md") != base_readme
            or (root / "README.md").read_bytes() != local_readme
            or (root / "ideas/local-first-notes.md").read_bytes() != source_bytes
        ):
            raise AssertionError("catalog promotion modified the base or local source")

        run(["doctor"])
        trashed = run(["trash", "put", "ideas/local-first-notes.md"])
        assert_projection_safety()
        entry_id = trashed.stdout.strip().rsplit(" ", 1)[-1]
        run(["trash", "list"])
        run(["trash", "restore", entry_id])
        assert_projection_safety()
        second = run(["trash", "put", "ideas/local-first-notes.md"])
        if not second.stdout.strip():
            raise AssertionError("trash put produced no entry identifier")
        refused_empty = run(
            ["trash", "empty"],
            expected=1,
            stdin=subprocess.DEVNULL,
        )
        if "trash empty requires interactive confirmation or --yes" not in refused_empty.stderr:
            raise AssertionError("noninteractive trash empty did not report its confirmation guard")
        if second.stdout.strip().rsplit(" ", 1)[-1] not in run(["trash", "list"]).stdout:
            raise AssertionError("refused trash empty removed a recoverable entry")
        run(["trash", "empty", "--yes"])
        assert_projection_safety()
        run(["doctor"])

        web_result = _probe_web(root, environment)
        screenshot = output / "canary-gui.png"
        gui_environment = environment.copy()
        gui_environment["QT_QPA_PLATFORM"] = "offscreen"
        gui = subprocess.run(
            [
                sys.executable,
                "-m",
                "simple_scratchpad.gui",
                "--root",
                str(root),
                "--screenshot",
                str(screenshot),
            ],
            text=True,
            capture_output=True,
            env=gui_environment,
            check=False,
        )
        if gui.returncode != 0 or not screenshot.is_file() or screenshot.stat().st_size == 0:
            raise RuntimeError(f"GUI canary failed: {gui.stderr}")

        tool_events = [
            json.loads(line)
            for line in tool_log.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        repository_queries = [
            event["arguments"][-1]
            for event in tool_events
            if event.get("tool") == "gh"
            and event.get("arguments", [])[:1] == ["api"]
            and event.get("arguments")
        ]
        if REPOSITORIES_ENDPOINT not in repository_queries:
            raise AssertionError(
                "the fake GitHub client did not receive the repository query as one argument"
            )
        if not any(event.get("tool") == "editor" for event in tool_events):
            raise AssertionError("the fake editor was not invoked")

        command_inventory = _command_inventory()
        invoked: set[tuple[str, ...]] = set()
        for record in records:
            arguments = tuple(record["command"][3:])
            candidates = [
                command
                for command in command_inventory
                if arguments[: len(command)] == command
            ]
            if candidates:
                invoked.add(max(candidates, key=len))
        if invoked != set(command_inventory):
            missing = sorted(set(command_inventory) - invoked)
            raise AssertionError(f"canary missed public CLI command leaves: {missing}")

        try:
            from PySide6 import __version__ as qt_version
        except ImportError:
            qt_version = None
        revision_result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path.cwd(),
            text=True,
            capture_output=True,
            check=False,
        )
        status_result = subprocess.run(
            ["git", "status", "--short"],
            cwd=Path.cwd(),
            text=True,
            capture_output=True,
            check=False,
        )
        report = {
            "schema": 2,
            "timestamp_utc": datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z"),
            "simple_scratchpad": __version__,
            "python": platform.python_version(),
            "qt": qt_version,
            "platform": platform.system(),
            "platform_release": platform.release(),
            "architecture": platform.machine(),
            "source_revision": revision_result.stdout.strip()
            if revision_result.returncode == 0
            else None,
            "source_dirty": bool(status_result.stdout.strip())
            if status_result.returncode == 0
            else None,
            "commands": records,
            "command_inventory": [" ".join(command) for command in command_inventory],
            "fake_tools": {
                "resolved": resolved_tools,
                "events": len(tool_events),
                "sha256": digest(tool_log.read_bytes()),
            },
            "readme_sha256": digest((root / "README.md").read_bytes()),
            "web": web_result,
            "screenshot": {
                "name": screenshot.name,
                "sha256": digest(screenshot.read_bytes()),
            },
        }
        report_path = output / "canary-report.json"
        report_path.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        log_path = output / "canary.log"
        log_path.write_text(
            "\n".join(
                f"$ {' '.join(item['command'])}\n{item['stdout']}{item['stderr']}"
                for item in records
            ),
            encoding="utf-8",
        )
        (output / "SHA256SUMS").write_text(
            f"{digest(report_path.read_bytes())}  {report_path.name}\n"
            f"{digest(log_path.read_bytes())}  {log_path.name}\n"
            f"{digest(screenshot.read_bytes())}  {screenshot.name}\n",
            encoding="utf-8",
            newline="\n",
        )
    print(f"Canary passed; artifacts: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
