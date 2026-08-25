from __future__ import annotations

import json
from pathlib import Path

import pytest

import simple_scratchpad.core as core
from simple_scratchpad import CreateNoteRequest, ScratchpadRepository
from simple_scratchpad.core import INDEX_END, INDEX_START, ProjectionUpdateError, readme_outside_index
from simple_scratchpad.models import ArtifactKind, Projection


@pytest.fixture
def repo(tmp_path: Path) -> ScratchpadRepository:
    repository = ScratchpadRepository(tmp_path)
    repository.initialize("Test Scratchpad")
    return repository


def test_reserved_project_documents_are_not_notes_and_regular_markdown_is_discovered(
    repo: ScratchpadRepository,
):
    (repo.root / "AGENTS.md").write_text("# Reserved instructions\n", encoding="utf-8")
    (repo.root / "security.md").write_text("# Security policy\n", encoding="utf-8")
    (repo.root / "docs").mkdir()
    (repo.root / "docs" / "guide.md").write_text("# Public guide\n", encoding="utf-8")
    (repo.root / "loose-note.md").write_text("# Loose note\n", encoding="utf-8")
    (repo.root / "ideas").mkdir()
    (repo.root / "ideas" / "valid.md").write_text("# Valid note\n", encoding="utf-8")
    paths = [note.path.as_posix() for note in repo.notes()]
    assert paths == ["ideas/valid.md", "loose-note.md"]


@pytest.mark.parametrize("reserved", ["docs", "Docs", "src", ".scratchpad", "scripts", "tests"])
def test_reserved_destination_is_rejected(repo: ScratchpadRepository, reserved: str):
    with pytest.raises(ValueError, match="reserved|hidden"):
        repo.create(CreateNoteRequest(reserved, "Nope"))


@pytest.mark.parametrize("bad", ["../escape.md", "/absolute.md", ".hidden/note.md", "README.md"])
def test_managed_path_cannot_escape_or_claim_control_paths(repo: ScratchpadRepository, bad: str):
    with pytest.raises(ValueError):
        repo.validate_path(bad, require_markdown=True)


def test_unicode_title_gets_a_usable_stable_path(repo: ScratchpadRepository):
    note = repo.create(CreateNoteRequest("ideas", "🧪✨", "Unicode body"))
    assert note.path.name.startswith("note-")
    assert (repo.root / note.path).is_file()


def test_create_search_move_trash_restore_lifecycle_preserves_readme_ownership(repo: ScratchpadRepository):
    readme = repo.readme.read_text(encoding="utf-8")
    repo.readme.write_text("HANDWRITTEN PREFIX\n" + readme + "HANDWRITTEN SUFFIX\n", encoding="utf-8")
    outside = readme_outside_index(repo.readme.read_text(encoding="utf-8"))
    note = repo.create(CreateNoteRequest("classes", "Control Flow", "Dominators are useful.", "CS410", "binary-workbench"))
    assert readme_outside_index(repo.readme.read_text(encoding="utf-8")) == outside
    hit = repo.search("dominators")[0]
    assert hit.note.path == note.path and hit.line_number is not None
    updated = repo.update(note.path, "# Updated Control Flow\n\nPost-dominators too.\n")
    assert updated.title == "Updated Control Flow"
    assert repo.search("post-dominators")[0].note.path == note.path
    assert readme_outside_index(repo.readme.read_text(encoding="utf-8")) == outside
    moved = repo.move(note.path, "research")
    assert moved.path == Path("research/control-flow.md")
    assert readme_outside_index(repo.readme.read_text(encoding="utf-8")) == outside
    entry = repo.trash_put(moved.path)
    assert not (repo.root / moved.path).exists()
    assert readme_outside_index(repo.readme.read_text(encoding="utf-8")) == outside
    restored = repo.trash_restore(entry.id)
    assert restored.path == moved.path
    assert not (repo.trash_root / entry.id).exists()
    assert readme_outside_index(repo.readme.read_text(encoding="utf-8")) == outside
    assert not [item for item in repo.doctor() if item.level == "error"]


def test_trash_backup_is_verified_before_live_note_removal(repo: ScratchpadRepository, monkeypatch):
    note = repo.create(CreateNoteRequest("ideas", "Still Live", "precious"))
    real = core.atomic_write_bytes

    def fail_payload(path: Path, data: bytes):
        if path.name == "note.md":
            raise OSError("injected backup failure")
        return real(path, data)

    monkeypatch.setattr(core, "atomic_write_bytes", fail_payload)
    with pytest.raises(OSError, match="injected"):
        repo.trash_put(note.path)
    assert (repo.root / note.path).read_text(encoding="utf-8").endswith("precious\n")


def test_restore_never_overwrites_existing_target(repo: ScratchpadRepository):
    note = repo.create(CreateNoteRequest("ideas", "Conflict", "trash copy"))
    entry = repo.trash_put(note.path)
    target = repo.root / note.path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("existing bytes", encoding="utf-8")
    with pytest.raises(FileExistsError, match="already exists"):
        repo.trash_restore(entry.id)
    assert target.read_text(encoding="utf-8") == "existing bytes"
    assert (repo.trash_root / entry.id / "note.md").is_file()


def test_interrupted_restore_is_diagnosed_and_retains_both_copies(repo: ScratchpadRepository, monkeypatch):
    note = repo.create(CreateNoteRequest("ideas", "Recover Me", "safe"))
    entry = repo.trash_put(note.path)

    def fail_index(*, check: bool = False):
        raise OSError("injected index failure")

    monkeypatch.setattr(repo, "reindex", fail_index)
    with pytest.raises(ProjectionUpdateError):
        repo.trash_restore(entry.id)
    fresh = ScratchpadRepository(repo.root)
    assert (fresh.root / note.path).is_file()
    assert (fresh.trash_root / entry.id / "note.md").is_file()
    assert any("Incomplete recovery" in item.message for item in fresh.doctor())


def test_update_projection_failure_retains_edited_markdown(repo: ScratchpadRepository, monkeypatch):
    note = repo.create(CreateNoteRequest("ideas", "Editable", "before"))

    def fail_index(*, check: bool = False):
        raise OSError("injected edit index failure")

    monkeypatch.setattr(repo, "reindex", fail_index)
    replacement = "# Edited despite projection failure\n\nafter\n"
    with pytest.raises(ProjectionUpdateError):
        repo.update(note.path, replacement)
    assert (repo.root / note.path).read_text(encoding="utf-8") == replacement


def test_doctor_detects_corrupt_manifest_missing_payload_and_checksum(repo: ScratchpadRepository):
    note = repo.create(CreateNoteRequest("research", "Checksums", "body"))
    entry = repo.trash_put(note.path)
    payload = repo.trash_root / entry.id / "note.md"
    payload.write_text("tampered", encoding="utf-8")
    assert any("checksum" in item.message for item in repo.doctor())
    payload.unlink()
    assert any("missing note.md" in item.message for item in repo.doctor())
    (repo.trash_root / entry.id / "manifest.json").write_text("{", encoding="utf-8")
    assert any("corrupt manifest" in item.message for item in repo.doctor())


def test_trash_manifest_is_versioned_complete_and_utc(repo: ScratchpadRepository):
    note = repo.create(CreateNoteRequest("ideas", "Manifest", "abc"))
    entry = repo.trash_put(note.path)
    manifest = json.loads((repo.trash_root / entry.id / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == 2
    assert manifest["original_path"] == "ideas/manifest.md"
    assert manifest["deleted_at"].endswith("Z")
    assert len(manifest["sha256"]) == 64
    assert manifest["size"] == (repo.trash_root / entry.id / "note.md").stat().st_size
    assert manifest["payload_name"] == "note.md"


def test_empty_trash_validates_every_payload_before_removing_any(repo: ScratchpadRepository):
    first = repo.create(CreateNoteRequest("ideas", "First", "one"))
    second = repo.create(CreateNoteRequest("ideas", "Second", "two"))
    a = repo.trash_put(first.path)
    b = repo.trash_put(second.path)
    (repo.trash_root / b.id / "note.md").write_text("bad", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        repo.trash_empty()
    assert (repo.trash_root / a.id).is_dir()
    assert (repo.trash_root / b.id).is_dir()


def test_reindex_check_is_read_only_and_reports_stale(repo: ScratchpadRepository):
    (repo.root / "ideas").mkdir()
    (repo.root / "ideas" / "manual.md").write_text("# Manual\n", encoding="utf-8")
    before = repo.readme.read_bytes()
    assert repo.reindex(check=True) is True
    assert repo.readme.read_bytes() == before
    assert repo.reindex() is True
    assert repo.reindex(check=True) is False


def test_fresh_empty_workspace_is_immediately_current(tmp_path: Path):
    repository = ScratchpadRepository(tmp_path)

    assert repository.initialize("Empty Scratchpad") is True
    initialized = repository.readme.read_bytes()

    assert repository.reindex(check=True) is False
    assert repository.reindex() is False
    assert repository.readme.read_bytes() == initialized
    assert not [item for item in repository.doctor() if item.level == "error"]


def test_initialize_seeds_catalog_through_projection_renderer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repository = ScratchpadRepository(tmp_path)
    calls: list[tuple[Projection, tuple[object, ...]]] = []

    def render(spec: Projection, items) -> str:
        calls.append((spec, tuple(items)))
        return "_Renderer-owned empty state._"

    monkeypatch.setattr(repository.projection_manager, "render", render)

    assert repository.initialize("Empty Scratchpad") is True
    assert calls == [(Projection("legacy-readme", Path("README.md")), ())]
    assert "_Renderer-owned empty state._" in repository.readme.read_text(encoding="utf-8")


def test_workspace_with_existing_note_is_current_immediately_after_initialize(tmp_path: Path):
    note = tmp_path / "ideas" / "existing.md"
    note.parent.mkdir()
    note.write_text("# Existing Note\n\nKept.\n", encoding="utf-8")
    repository = ScratchpadRepository(tmp_path)

    assert repository.initialize("Imported Scratchpad") is True

    assert "[Existing Note](ideas/existing.md)" in repository.readme.read_text(encoding="utf-8")
    assert repository.reindex(check=True) is False
    assert not [item for item in repository.doctor() if item.level == "error"]


def test_empty_projection_message_distinguishes_unfiltered_and_filtered_catalogs(tmp_path: Path):
    manager = ScratchpadRepository(tmp_path).projection_manager

    assert manager.render(Projection("all-notes", Path("INDEX.md")), ()) == "_No notes captured yet._"
    assert (
        manager.render(
            Projection("tasks", Path("TASKS.md"), kinds=(ArtifactKind.TASK,)),
            (),
        )
        == "_No matching notes._"
    )


def test_already_current_legacy_readme_is_not_rewritten(tmp_path: Path):
    readme = tmp_path / "README.md"
    original = (
        b"# Existing project\n\nOwner bytes.  \n\n"
        b"<!-- SCRATCHPAD_INDEX_START -->\n\n"
        b"_No notes captured yet._\n\n"
        b"<!-- SCRATCHPAD_INDEX_END -->\n"
    )
    readme.write_bytes(original)

    repository = ScratchpadRepository(tmp_path)

    assert repository.initialize() is False
    assert readme.read_bytes() == original
    assert not [item for item in repository.doctor() if item.level == "error"]


def test_marker_validation_and_outside_bytes(repo: ScratchpadRepository):
    malformed = f"before{INDEX_END}middle{INDEX_START}after"
    repo.readme.write_text(malformed, encoding="utf-8")
    with pytest.raises(ValueError, match="before"):
        repo.reindex()


def test_first_marker_insertion_preserves_conventional_readme_control(tmp_path: Path):
    original = "# Existing owner prose\n"
    readme = tmp_path / "README.md"
    readme.write_text(original, encoding="utf-8", newline="")
    ScratchpadRepository(tmp_path).initialize()
    assert readme.read_text(encoding="utf-8").startswith(original)


def test_first_marker_insertion_preserves_all_trailing_owner_bytes(tmp_path: Path):
    """Guard exact ownership where a marker block is first appended."""
    original = "# Existing owner prose  \n\n\n"
    readme = tmp_path / "README.md"
    readme.write_text(original, encoding="utf-8", newline="")
    ScratchpadRepository(tmp_path).initialize()
    updated = readme.read_text(encoding="utf-8")
    assert updated.startswith(original)
    assert INDEX_START in updated[len(original) :]


def test_projection_refresh_preserves_crlf_owner_bytes_when_body_changes(tmp_path: Path):
    start = INDEX_START.encode()
    end = INDEX_END.encode()
    original = (
        b"# Existing owner prose  \r\n\r\n"
        + start
        + b"\r\n\r\n_No notes captured yet._\r\n\r\n"
        + end
        + b"\r\nOwner suffix.  \r\n\r\n"
    )
    readme = tmp_path / "README.md"
    readme.write_bytes(original)
    note = tmp_path / "ideas" / "existing.md"
    note.parent.mkdir()
    note.write_text("# Existing Note\n", encoding="utf-8")

    ScratchpadRepository(tmp_path).reindex()

    updated = readme.read_bytes()
    assert updated[: updated.index(start)] == original[: original.index(start)]
    assert updated[updated.index(end) + len(end) :] == original[original.index(end) + len(end) :]
    assert b"[Existing Note](ideas/existing.md)" in updated


@pytest.mark.skipif(not hasattr(Path, "symlink_to"), reason="symlinks unavailable")
def test_symlink_backed_notes_are_not_managed(repo: ScratchpadRepository, tmp_path: Path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    (outside / "note.md").write_text("# Outside\n", encoding="utf-8")
    link = repo.root / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation unavailable")
    assert repo.notes() == []
    with pytest.raises(ValueError, match="symbolic link"):
        repo.validate_path("linked/new.md", require_markdown=True)
