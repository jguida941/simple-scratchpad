"""Disposable real Git repository with a simulated GitHub API boundary."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

import pytest


class LocalGitHub:
    def __init__(self, root: Path) -> None:
        if shutil.which("git") is None:
            pytest.skip("Git is required for the local promotion regression")
        self.remote = root / "destination"
        self.remote.mkdir()
        config = root / "gitconfig"
        config.write_text("", encoding="utf-8")
        self.env = {
            **os.environ,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": str(config),
            "GIT_AUTHOR_NAME": "Scratchpad Regression",
            "GIT_AUTHOR_EMAIL": "scratchpad@example.invalid",
            "GIT_COMMITTER_NAME": "Scratchpad Regression",
            "GIT_COMMITTER_EMAIL": "scratchpad@example.invalid",
        }
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
            self.env.pop(name, None)
        self.commands: list[list[str]] = []
        self.git("init", "--initial-branch=main")
        self.git("config", "core.autocrlf", "false")
        note = self.remote / "docs" / "publish.md"
        note.parent.mkdir()
        note.write_bytes(b"default-only\n")
        self.git("add", "docs/publish.md")
        self.git("commit", "-m", "default note")
        self.main_revision = self.git("rev-parse", "HEAD")
        self.git("checkout", "-b", "release/notes")
        note.write_bytes(b"release-only\n")
        self.git("commit", "-am", "release note")
        self.release_revision = self.git("rev-parse", "HEAD")
        self.git("checkout", "main")

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.remote, env=self.env, check=True,
            text=True, capture_output=True,
        ).stdout.strip()

    def __call__(self, args, *, cwd=None, text=True, capture_output=True, check=False):
        self.commands.append(list(args))
        if args[:3] == ["gh", "auth", "status"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[:3] == ["gh", "repo", "clone"]:
            options = args[args.index("--") + 1:] if "--" in args else []
            args = ["git", "clone", self.remote.as_uri(), args[4], *options]
        elif args[:3] == ["gh", "pr", "create"]:
            return subprocess.CompletedProcess(
                args, 0, "https://github.invalid/owner/repo/pull/1\n", ""
            )
        elif args[0] != "git":
            raise AssertionError(f"unexpected external command: {args}")
        return subprocess.run(
            args, cwd=cwd, env=self.env, text=text,
            capture_output=capture_output, check=check,
        )

    def assert_no_publication(self) -> None:
        assert not any(
            command[:2] == ["git", "push"] or command[:3] == ["gh", "pr", "create"]
            for command in self.commands
        )
        assert not self.git("branch", "--list", "scratchpad/*")
