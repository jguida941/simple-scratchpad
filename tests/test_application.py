from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess

import pytest

from simple_scratchpad.application import ContentConflict, MetadataUpdateError, ScratchpadApplication
from simple_scratchpad.configuration import ConfigStore, ConfigurationError
from simple_scratchpad.models import ArtifactDraft, ArtifactKind, GitHubDestination, Projection
from simple_scratchpad.promotion import PromotionError, PromotionService
from simple_scratchpad.toml_codec import dumps, loads


def initialized_application(tmp_path: Path, preset: str = "personal") -> ScratchpadApplication:
    application = ScratchpadApplication(tmp_path)
    application.initialize("Test Scratchpad", preset=preset)
    return application


def test_stdlib_toml_codec_round_trips_supported_nested_shapes() -> None:
    document = {
        "schema": 1,
        "workspace": {
            "enabled_modes": ["notes", "tasks"],
            "categories": ["ideas", "research"],
        },
        "files": [
            {"path": "ideas/one.md", "tags": ["one", "two"]},
            {"path": "ideas/two.md", "tags": []},
        ],
    }
    assert loads(dumps(document)) == document
    multiline = 'schema = 1\n[workspace]\nenabled_modes = [\n  "notes", # owner comment\n  "tasks",\n]\n'
    assert loads(multiline)["workspace"]["enabled_modes"] == ["notes", "tasks"]


def test_config_presets_and_scalar_edits_preserve_unrelated_owner_comments(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path)
    assert store.initialize("hybrid") is True
    original = store.raw().replace("[appearance]", "# Keep this owner comment\n[appearance]")
    store.save_raw(original)
    store.set("appearance.theme", '"dark"')
    assert "# Keep this owner comment" in store.raw()
    assert store.load().appearance["theme"] == "dark"
    assert len(store.load().projections) == 2
    assert tuple(store.backups())


def test_config_destination_and_projection_lifecycle(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path)
    store.initialize("none")
    destination = GitHubDestination("course", "owner/course-repo", "docs/notes", "main")
    store.add_destination(destination)
    assert store.load().destination("COURSE") == destination
    with pytest.raises(ConfigurationError, match="already exists"):
        store.add_destination(destination)
    store.add_projection(
        Projection(
            "research",
            Path("docs/research-index.md"),
            kinds=(ArtifactKind.RESEARCH,),
            tags=("publish",),
        )
    )
    assert store.load().projections[0].kinds == (ArtifactKind.RESEARCH,)
    store.remove_destination("course")
    store.remove_projection("research")
    assert store.load().destinations == ()
    assert store.load().projections == ()


@pytest.mark.parametrize(
    "key,value,message",
    [
        ("appearance.theme", '"neon"', "theme"),
        ("appearance.font_scale", "4.0", "font_scale"),
        ("workspace.default_mode", '"missing"', "default_mode"),
    ],
)
def test_config_invalid_edits_are_rejected_without_changing_bytes(
    tmp_path: Path,
    key: str,
    value: str,
    message: str,
) -> None:
    store = ConfigStore(tmp_path)
    store.initialize("personal")
    before = store.path.read_bytes()
    with pytest.raises(ConfigurationError, match=message):
        store.set(key, value)
    assert store.path.read_bytes() == before


def test_modes_plain_text_metadata_and_filtered_catalogs_share_one_application(tmp_path: Path) -> None:
    application = initialized_application(tmp_path, "none")
    application.config.add_projection(
        Projection("tasks", Path("TASKS.md"), kinds=(ArtifactKind.TASK,))
    )
    task = application.create(
        ArtifactDraft(
            "ideas",
            "Ship release",
            "Confirm the checklist.",
            ArtifactKind.TASK,
            "text",
            tags=("release",),
            status="open",
            fields={"priority": "high", "due": "2026-08-20"},
        )
    )
    note = application.create(ArtifactDraft("ideas", "Control note", "# Control note\n"))
    assert task.path.suffix == ".txt"
    assert task.kind is ArtifactKind.TASK
    assert task.fields["priority"] == "high"
    assert application.artifacts(kind="task") == [task]
    assert application.search("checklist", kind="task") == [task]
    catalog = (tmp_path / "TASKS.md").read_text(encoding="utf-8")
    assert task.title in catalog
    assert note.title not in catalog


def test_optional_mode_fields_are_omitted_while_populated_controls_round_trip(tmp_path: Path) -> None:
    application = initialized_application(tmp_path)
    research = application.create(
        ArtifactDraft(
            "research",
            "Open question",
            "Evidence still needed.",
            ArtifactKind.RESEARCH,
            fields={
                "question": "What is still unknown?",
                "sources": ["https://example.invalid/source", None],
                "related_project": None,
            },
        )
    )
    snippet = application.create(
        ArtifactDraft(
            "code",
            "Complete control",
            "print('ok')",
            ArtifactKind.SNIPPET,
            fields={"language": "python", "source": "manual", "related_path": "src/app.py"},
        )
    )

    assert research.fields == {
        "question": "What is still unknown?",
        "sources": ["https://example.invalid/source"],
    }
    assert application.artifact(research.path).fields == research.fields
    assert snippet.fields == {
        "language": "python",
        "source": "manual",
        "related_path": "src/app.py",
    }


def test_optimistic_edit_title_and_metadata_round_trip(tmp_path: Path) -> None:
    application = initialized_application(tmp_path)
    artifact = application.create(ArtifactDraft("ideas", "Before", "Body"))
    updated = application.update(
        artifact.path,
        artifact.content.replace("Body", "After"),
        title="Renamed",
        expected_sha256=artifact.sha256,
    )
    updated = application.update_metadata(
        updated.path,
        title="Renamed",
        tags=("one", "two"),
        status="active",
        fields={"source": "manual"},
    )
    assert updated.title == "Renamed"
    assert "# Renamed" in updated.content
    assert updated.tags == ("one", "two")
    assert updated.status == "active"
    with pytest.raises(ContentConflict):
        application.update(updated.path, "stale", expected_sha256=artifact.sha256)


def test_trash_carries_metadata_and_retains_recovery_on_metadata_restore_failure(
    tmp_path: Path,
    monkeypatch,
) -> None:
    application = initialized_application(tmp_path)
    artifact = application.create(
        ArtifactDraft("ideas", "Structured", "Body", ArtifactKind.RESEARCH, tags=("source",))
    )
    entry = application.trash_put(artifact.path)
    directory = application.repository.trash_root / entry.id
    assert (directory / "metadata.toml").is_file()
    assert application.metadata.read(artifact.path) is None

    real_write = application.metadata.write

    def fail_write(**_kwargs):
        raise OSError("injected metadata restore failure")

    monkeypatch.setattr(application.metadata, "write", fail_write)
    with pytest.raises(MetadataUpdateError, match="metadata needs repair"):
        application.trash_restore(entry.id)
    assert (tmp_path / artifact.path).is_file()
    assert directory.is_dir()
    assert any("Incomplete recovery" in item.message for item in application.diagnostics())

    monkeypatch.setattr(application.metadata, "write", real_write)
    # The live note is already safe; the retained sidecar remains sufficient for manual repair.
    raw = loads((directory / "metadata.toml").read_text(encoding="utf-8"))
    application.metadata.write(
        path=artifact.path,
        title=str(raw["title"]),
        kind=ArtifactKind.parse(str(raw["kind"])),
        format=str(raw["format"]),
        tags=tuple(raw["tags"]),
        status=str(raw["status"]),
        fields=dict(raw.get("fields", {})),
        identity=str(raw["id"]),
    )
    application.reindex()
    application.repository.finalize_restore(entry.id)
    assert application.artifact(artifact.path).kind is ArtifactKind.RESEARCH


def test_attachment_copy_is_checksum_bound_and_duplicate_safe(tmp_path: Path) -> None:
    application = initialized_application(tmp_path)
    artifact = application.create(ArtifactDraft("ideas", "Attachment", "Body"))
    source = tmp_path / "outside-source.txt"
    source.write_text("attachment bytes", encoding="utf-8")
    updated = application.attach(artifact.path, source)
    attachment = updated.fields["attachments"][0]
    assert attachment["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert (tmp_path / attachment["path"]).read_bytes() == source.read_bytes()
    with pytest.raises(FileExistsError):
        application.attach(artifact.path, source)


class _PromotionRunner:
    def __init__(self) -> None:
        self.revision = "a" * 40
        self.commands: list[tuple[list[str], Path | None]] = []

    def __call__(self, args, *, cwd=None, text=True, capture_output=True, check=False):
        self.commands.append((list(args), cwd))
        if args[:3] == ["gh", "repo", "clone"]:
            Path(args[4]).mkdir(parents=True)
        stdout = ""
        if args[:3] == ["git", "rev-parse", "HEAD"]:
            stdout = self.revision + "\n"
        elif args[:3] == ["git", "branch", "--show-current"]:
            stdout = "main\n"
        elif args[:3] == ["git", "status", "--porcelain"]:
            stdout = "A  docs/note.md\n"
        elif args[:3] == ["gh", "pr", "create"]:
            stdout = "https://github.com/owner/repo/pull/7\n"
        return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")


def test_promotion_requires_exact_preview_and_refuses_remote_drift(tmp_path: Path) -> None:
    application = initialized_application(tmp_path)
    application.config.add_destination(GitHubDestination("docs", "owner/repo", "docs", None))
    artifact = application.create(ArtifactDraft("ideas", "Promote me", "Body"))
    runner = _PromotionRunner()
    service = PromotionService(application, runner=runner)
    plan = service.prepare([artifact.path], "docs")
    with pytest.raises(PromotionError, match="preview"):
        service.submit(plan.id, confirmed=True)
    preview = service.preview(plan.id)
    assert "+++ b/docs/promote-me.md" in preview
    runner.revision = "b" * 40
    with pytest.raises(PromotionError, match="changed after preview"):
        service.submit(plan.id, confirmed=True)
    runner.revision = "a" * 40
    submitted = service.submit(plan.id, confirmed=True)
    assert submitted.state == "submitted"
    assert submitted.pull_request_url == "https://github.com/owner/repo/pull/7"
    assert (service.root / plan.id / "preview.diff").read_text(encoding="utf-8") == preview


def test_promotion_directory_is_bound_to_the_selected_destination_with_root_control(
    tmp_path: Path,
) -> None:
    application = initialized_application(tmp_path)
    application.config.add_destination(
        GitHubDestination("repository-root", "owner/android", "", "main")
    )
    application.config.add_destination(
        GitHubDestination("android-docs", "owner/android", "docs", "main")
    )
    artifact = application.create(ArtifactDraft("ideas", "Exact target", "Body"))
    service = PromotionService(application)

    root_plan = service.prepare([artifact.path], "repository-root")
    docs_plan = service.prepare([artifact.path], "android-docs")

    assert root_plan.destination.directory == ""
    assert root_plan.files[0].target_path == Path("exact-target.md")
    assert docs_plan.destination.directory == "docs"
    assert docs_plan.files[0].target_path == Path("docs/exact-target.md")
    assert (service.root / docs_plan.id / "files" / "docs" / "exact-target.md").is_file()


def test_promotion_rejects_target_filename_collisions(tmp_path: Path) -> None:
    application = initialized_application(tmp_path)
    application.config.add_destination(GitHubDestination("docs", "owner/repo", "docs"))
    first = application.create(ArtifactDraft("ideas", "Same", "one"))
    second_path = tmp_path / "research" / first.path.name
    second_path.parent.mkdir()
    second_path.write_text("# Other\n", encoding="utf-8")
    with pytest.raises(PromotionError, match="overwrite"):
        PromotionService(application).prepare([first.path, second_path.relative_to(tmp_path)], "docs")
