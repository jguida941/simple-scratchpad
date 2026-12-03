"""Destination catalog integration with real Git, without a live GitHub account."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import subprocess

import pytest

from promotion_support import LocalGitHub
from simple_scratchpad.application import ScratchpadApplication
from simple_scratchpad.models import ArtifactDraft, GitHubDestination
from simple_scratchpad.promotion import PromotionError, PromotionService


START = b"<!-- SCRATCHPAD_PROJECTION_START:notes -->"
END = b"<!-- SCRATCHPAD_PROJECTION_END:notes -->"
OWNER_BEFORE = b"# Project\r\nOwner intro  \r\n\r\n"
OWNER_AFTER = b"\r\n\r\nOwner footer  \r\n"
README = OWNER_BEFORE + START + b"\r\n\r\nOld links\r\n\r\n" + END + OWNER_AFTER


def seed_catalog(remote: LocalGitHub, *, readme: bytes = README) -> None:
    remote.git("checkout", "release/notes")
    (remote.remote / "README.md").write_bytes(readme)
    (remote.remote / "docs" / "existing.md").write_bytes(b"# Existing note\n")
    (remote.remote / "docs" / "plain.txt").write_bytes(b"Plain note\n")
    (remote.remote / "docs" / "AGENTS.md").write_bytes(b"# Not a note\n")
    remote.git("add", "README.md", "docs")
    remote.git("commit", "-m", "destination content")
    remote.release_revision = remote.git("rev-parse", "HEAD")
    remote.git("checkout", "main")


def create_workspace(root: Path) -> ScratchpadApplication:
    root.mkdir()
    application = ScratchpadApplication(root)
    application.initialize("Central hub", preset="personal")
    return application


def catalog_destination(**overrides) -> GitHubDestination:
    fields = dict(
        name="work", repository="owner/project", directory="docs", base_branch="release/notes",
        catalog_path="README.md", catalog_marker="notes",
    )
    fields.update(overrides)
    return GitHubDestination(**fields)


def setup(tmp_path: Path, *, readme: bytes = README, **overrides):
    remote = LocalGitHub(tmp_path)
    seed_catalog(remote, readme=readme)
    application = create_workspace(tmp_path / "workspace")
    destination = catalog_destination(**overrides)
    application.config.add_destination(destination)
    assert application.config.load().destination(destination.name) == destination
    artifact = application.create(ArtifactDraft("ideas", "New note", "New content"))
    service = PromotionService(application, runner=remote)
    return remote, application, service, artifact


def test_readme_and_notes_are_reviewed_and_committed_together(tmp_path: Path) -> None:
    remote, application, service, artifact = setup(tmp_path)
    local_index = (application.root / "INDEX.md").read_bytes()
    local_note = (application.root / artifact.path).read_bytes()
    plan = service.prepare([artifact.path], "work")
    preview = service.preview(plan.id)
    assert "+++ b/README.md" in preview
    assert "+++ b/docs/new-note.md" in preview
    assert "[Existing note](docs/existing.md)" in preview
    assert "[New note](docs/new-note.md)" in preview
    assert "AGENTS.md" not in preview
    reviewed = service.read(plan.id)
    assert reviewed.preview_tree
    assert reviewed.preview_base_branch == "release/notes"
    assert reviewed.base_revision == remote.release_revision
    submitted = service.submit(plan.id, confirmed=True)
    assert submitted.branch is not None
    assert remote.git("rev-parse", f"{submitted.branch}^") == remote.release_revision
    assert remote.git("rev-parse", f"{submitted.branch}^{{tree}}") == reviewed.preview_tree
    raw = subprocess.check_output(
        ["git", "show", f"{submitted.branch}:README.md"], cwd=remote.remote, env=remote.env
    )
    assert b"[New note](docs/new-note.md)" in raw
    assert raw.split(START)[0] == OWNER_BEFORE
    assert raw.split(END)[1] == OWNER_AFTER
    assert (application.root / "INDEX.md").read_bytes() == local_index
    assert (application.root / artifact.path).read_bytes() == local_note
    assert remote.git("rev-parse", "release/notes") == remote.release_revision
    assert remote.git("rev-parse", "main") == remote.main_revision
    remote.git("checkout", "release/notes")
    remote.git("merge", "--ff-only", submitted.branch)
    remote.git("checkout", "main")
    repeated = service.prepare([artifact.path], "work")
    assert service.preview(repeated.id) == "No content changes.\n"
    with pytest.raises(PromotionError, match="no pull request is needed"):
        service.submit(repeated.id, confirmed=True)


def test_separate_catalog_and_filter_use_destination_relative_links(tmp_path: Path) -> None:
    remote, application, service, artifact = setup(
        tmp_path, catalog_path="docs/catalogs/INDEX.md", catalog_create=True,
        catalog_format="markdown",
    )
    plan = service.prepare([artifact.path], "work")
    preview = service.preview(plan.id)
    assert "docs/catalogs/INDEX.md" in preview
    assert "[Existing note](../existing.md)" in preview
    assert "[New note](../new-note.md)" in preview
    assert "plain.txt" not in preview
    assert "+++ b/README.md" not in preview
    submitted = service.submit(plan.id, confirmed=True)
    assert remote.git("show", f"{submitted.branch}:README.md") == remote.git(
        "show", "release/notes:README.md"
    )


def test_missing_markers_need_explicit_creation_permission(tmp_path: Path) -> None:
    remote, application, service, artifact = setup(tmp_path, readme=b"# Existing README\n")
    plan = service.prepare([artifact.path], "work")
    with pytest.raises(PromotionError, match="explicitly allow"):
        service.preview(plan.id)
    remote.assert_no_publication()
    destination = application.config.load().destination("work")
    application.config.remove_destination("work")
    application.config.add_destination(replace(destination, catalog_create=True))
    allowed = service.prepare([artifact.path], "work")
    assert "SCRATCHPAD_PROJECTION_START:notes" in service.preview(allowed.id)


def test_malformed_marker_refuses_even_with_creation_permission(tmp_path: Path) -> None:
    remote, _, service, artifact = setup(
        tmp_path, readme=OWNER_BEFORE + START + b"\n", catalog_create=True
    )
    plan = service.prepare([artifact.path], "work")
    with pytest.raises(PromotionError, match="markers"):
        service.preview(plan.id)
    remote.assert_no_publication()


def test_changed_branch_and_staged_tree_refuse_before_publication(tmp_path: Path) -> None:
    remote, _, service, artifact = setup(tmp_path)
    plan = service.prepare([artifact.path], "work")
    service.preview(plan.id)
    reviewed = service.read(plan.id)
    service._write_manifest(replace(reviewed, preview_tree="0" * 40))
    with pytest.raises(PromotionError, match="staged tree changed"):
        service.submit(plan.id, confirmed=True)
    service._write_manifest(reviewed)
    remote.git("checkout", "release/notes")
    (remote.remote / "docs" / "existing.md").write_bytes(b"# Changed after preview\n")
    remote.git("commit", "-am", "advance destination")
    remote.git("checkout", "main")
    with pytest.raises(PromotionError, match="changed after preview"):
        service.submit(plan.id, confirmed=True)
    remote.assert_no_publication()


def test_disabled_catalog_leaves_readme_alone(tmp_path: Path) -> None:
    remote, _, service, artifact = setup(
        tmp_path, catalog_path=None, catalog_marker="scratchpad"
    )
    plan = service.prepare([artifact.path], "work")
    assert "README.md" not in service.preview(plan.id)
    submitted = service.submit(plan.id, confirmed=True)
    assert remote.git("show", f"{submitted.branch}:README.md") == remote.git(
        "show", "release/notes:README.md"
    )


def test_catalog_target_collision_refuses(tmp_path: Path) -> None:
    remote, _, service, artifact = setup(tmp_path, catalog_path="docs/new-note.md")
    with pytest.raises(PromotionError, match="collides"):
        service.prepare([artifact.path], "work")
    remote.assert_no_publication()


def test_two_destinations_do_not_mix_catalog_entries(tmp_path: Path) -> None:
    remote, application, service, artifact = setup(tmp_path)
    other_path = tmp_path / "other"
    other_path.mkdir()
    other = LocalGitHub(other_path)
    seed_catalog(other)
    other.git("checkout", "release/notes")
    (other.remote / "docs" / "existing.md").write_bytes(b"# Other project only\n")
    other.git("commit", "-am", "other project content")
    other.git("checkout", "main")
    application.config.add_destination(catalog_destination(name="other", repository="owner/other"))
    second = PromotionService(application, runner=other)
    first_plan = service.prepare([artifact.path], "work")
    second_plan = second.prepare([artifact.path], "other")
    first_diff = service.preview(first_plan.id)
    second_diff = second.preview(second_plan.id)
    assert "Existing note" in first_diff
    assert "Other project only" not in first_diff
    assert "Other project only" in second_diff
    assert "Existing note" not in second_diff


def test_category_preserving_publication_groups_relative_to_note_root(tmp_path: Path) -> None:
    remote, application, service, idea = setup(tmp_path, catalog_preserve_categories=True)
    research = application.create(ArtifactDraft("research", "New note", "Research content"))
    task = application.create(ArtifactDraft("tasks", "Release checklist", "Task content"))
    nested = application.create(ArtifactDraft("classes", "Nested note", "Nested content", course="CS410"))
    remote.git("checkout", "release/notes")
    (remote.remote / "docs" / "research").mkdir()
    (remote.remote / "docs" / "research" / "older.md").write_bytes(b"# Older research\n")
    remote.git("add", "docs")
    remote.git("commit", "-m", "existing category note")
    remote.release_revision = remote.git("rev-parse", "HEAD")
    remote.git("checkout", "main")
    artifacts = (idea, research, task, nested)
    local_index = (application.root / "INDEX.md").read_bytes()
    plan = service.prepare([item.path for item in artifacts], "work")
    assert service.read(plan.id).destination.catalog_preserve_categories
    assert {item.target_path.as_posix() for item in plan.files} == {
        "docs/ideas/new-note.md", "docs/research/new-note.md",
        "docs/tasks/release-checklist.md", "docs/classes/CS410/nested-note.md",
    }
    preview = service.preview(plan.id)
    for heading in ("Ideas", "Research", "Tasks", "Classes", "Uncategorized"):
        assert f"+### {heading}" in preview
    assert "+### Docs" not in preview
    assert "[Older research](docs/research/older.md)" in preview
    assert "[Existing note](docs/existing.md)" in preview
    reviewed = service.read(plan.id)
    submitted = service.submit(plan.id, confirmed=True)
    assert remote.git("rev-parse", f"{submitted.branch}^{{tree}}") == reviewed.preview_tree
    raw = subprocess.check_output(
        ["git", "show", f"{submitted.branch}:README.md"], cwd=remote.remote, env=remote.env
    )
    assert raw.split(START)[0] == OWNER_BEFORE
    assert raw.split(END)[1] == OWNER_AFTER
    generated = raw.split(START)[1].split(END)[0].decode("utf-8")
    sections = {}
    for section in generated.split("### ")[1:]:
        heading, _, body = section.partition("\n")
        sections[heading.strip()] = body
    assert "[New note](docs/ideas/new-note.md)" in sections["Ideas"]
    assert "[New note](docs/research/new-note.md)" in sections["Research"]
    assert "[Older research](docs/research/older.md)" in sections["Research"]
    assert "[Release checklist](docs/tasks/release-checklist.md)" in sections["Tasks"]
    assert "[Nested note](docs/classes/CS410/nested-note.md)" in sections["Classes"]
    assert "[Existing note](docs/existing.md)" in sections["Uncategorized"]
    for item in plan.files:
        assert subprocess.check_output(
            ["git", "show", f"{submitted.branch}:{item.target_path.as_posix()}"],
            cwd=remote.remote, env=remote.env,
        ) == (application.root / item.source_path).read_bytes()
    assert (application.root / "INDEX.md").read_bytes() == local_index
    assert remote.git("rev-parse", "release/notes") == remote.release_revision
    remote.git("checkout", "release/notes")
    remote.git("merge", "--ff-only", submitted.branch)
    remote.git("checkout", "main")
    repeated = service.prepare([item.path for item in artifacts], "work")
    assert service.preview(repeated.id) == "No content changes.\n"


def test_categories_work_with_separate_catalog_and_preserve_existing_flat_files(tmp_path: Path) -> None:
    remote, application, service, idea = setup(
        tmp_path, catalog_path="docs/catalogs/INDEX.md", catalog_create=True,
        catalog_preserve_categories=True,
    )
    research = application.create(ArtifactDraft("research", "New research", "Body"))
    plan = service.prepare([idea.path, research.path], "work")
    preview = service.preview(plan.id)
    assert "+### Ideas" in preview
    assert "[New note](../ideas/new-note.md)" in preview
    assert "+### Research" in preview
    assert "[New research](../research/new-research.md)" in preview
    assert "+### Uncategorized" in preview
    assert "[Existing note](../existing.md)" in preview
    assert "+++ b/README.md" not in preview


def test_flat_mode_still_rejects_equal_filenames_from_different_categories(tmp_path: Path) -> None:
    remote, application, service, idea = setup(tmp_path)
    research = application.create(ArtifactDraft("research", "New note", "Other content"))
    with pytest.raises(PromotionError, match="multiple artifacts"):
        service.prepare([idea.path, research.path], "work")
    remote.assert_no_publication()


def test_category_policy_change_requires_new_plan(tmp_path: Path) -> None:
    remote, application, service, idea = setup(tmp_path, catalog_preserve_categories=True)
    plan = service.prepare([idea.path], "work")
    service.preview(plan.id)
    destination = application.config.load().destination("work")
    application.config.remove_destination("work")
    application.config.add_destination(replace(destination, catalog_preserve_categories=False))
    with pytest.raises(PromotionError, match="destination settings changed"):
        service.submit(plan.id, confirmed=True)
    remote.assert_no_publication()


def test_category_preservation_requires_a_catalog() -> None:
    with pytest.raises(ValueError, match="requires a catalog_path"):
        GitHubDestination("work", "owner/project", catalog_preserve_categories=True)
