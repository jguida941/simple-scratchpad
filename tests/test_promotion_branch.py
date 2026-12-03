"""Exercise promotion branch binding with real local Git and a fake GitHub boundary."""

from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from simple_scratchpad.application import ScratchpadApplication
from simple_scratchpad.models import ArtifactDraft, GitHubDestination
from simple_scratchpad.promotion import PromotionError, PromotionService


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


def prepared_promotion(tmp_path: Path, branch: str | None):
    remote = LocalGitHub(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    application = ScratchpadApplication(workspace)
    application.initialize("Branch regression", preset="personal")
    application.config.add_destination(GitHubDestination("docs", "owner/repo", "docs", branch))
    artifact = application.create(ArtifactDraft("ideas", "Publish", "new note"))
    service = PromotionService(application, runner=remote)
    plan = service.prepare([artifact.path], "docs")
    return remote, service, plan


def test_preview_and_submission_use_the_configured_non_default_branch(tmp_path: Path) -> None:
    remote, service, plan = prepared_promotion(tmp_path, "release/notes")
    preview = service.preview(plan.id)
    assert "-release-only\n" in preview
    assert "-default-only\n" not in preview
    reviewed = service.read(plan.id)
    assert reviewed.preview_base_branch == "release/notes"
    assert reviewed.base_revision == remote.release_revision

    submitted = service.submit(plan.id, confirmed=True)
    assert submitted.branch is not None
    assert remote.git("rev-parse", f"{submitted.branch}^") == remote.release_revision
    assert remote.git("show", f"{submitted.branch}:docs/publish.md") == (
        service.application.root / plan.files[0].source_path
    ).read_text(encoding="utf-8").strip()
    pr = next(command for command in remote.commands if command[:3] == ["gh", "pr", "create"])
    assert pr[pr.index("--base") + 1] == "release/notes"
    assert remote.git("rev-parse", "main") == remote.main_revision
    assert remote.git("rev-parse", "release/notes") == remote.release_revision


def test_non_default_branch_drift_refuses_before_publication(tmp_path: Path) -> None:
    remote, service, plan = prepared_promotion(tmp_path, "release/notes")
    service.preview(plan.id)
    remote.git("checkout", "release/notes")
    (remote.remote / "docs" / "publish.md").write_bytes(b"release-advanced\n")
    remote.git("commit", "-am", "advance release only")
    remote.git("checkout", "main")
    assert remote.git("rev-parse", "main") == remote.main_revision
    with pytest.raises(PromotionError, match="changed after preview"):
        service.submit(plan.id, confirmed=True)
    remote.assert_no_publication()


def test_implicit_default_is_resolved_and_pinned_at_preview(tmp_path: Path) -> None:
    remote, service, plan = prepared_promotion(tmp_path, None)
    assert "-default-only\n" in service.preview(plan.id)
    assert service.read(plan.id).preview_base_branch == "main"
    # A server-side default switch must not silently retarget an already reviewed plan.
    remote.git("checkout", "release/notes")
    submitted = service.submit(plan.id, confirmed=True)
    assert submitted.branch is not None
    assert remote.git("rev-parse", f"{submitted.branch}^") == remote.main_revision
    pr = next(command for command in remote.commands if command[:3] == ["gh", "pr", "create"])
    assert pr[pr.index("--base") + 1] == "main"


def test_legacy_unbound_preview_requires_review_again(tmp_path: Path) -> None:
    remote, service, plan = prepared_promotion(tmp_path, "release/notes")
    service.preview(plan.id)
    service._write_manifest(replace(service.read(plan.id), preview_base_branch=None))
    with pytest.raises(PromotionError, match="preview the exact destination"):
        service.submit(plan.id, confirmed=True)
    remote.assert_no_publication()
    service.preview(plan.id)
    assert service.read(plan.id).preview_base_branch == "release/notes"


def test_missing_configured_branch_does_not_fall_back_to_default(tmp_path: Path) -> None:
    remote, service, plan = prepared_promotion(tmp_path, "missing/branch")
    with pytest.raises(PromotionError, match="command failed"):
        service.preview(plan.id)
    assert service.read(plan.id).state == "prepared"
    remote.assert_no_publication()
