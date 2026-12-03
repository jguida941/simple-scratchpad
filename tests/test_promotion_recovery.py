"""Recovery after real Git writes, with failures injected only at the external boundary."""

import pytest

from simple_scratchpad.models import PromotionState
from simple_scratchpad.promotion import PromotionError, PromotionService

from test_destination_catalog import setup
from test_promotion_branch import prepared_promotion


def push_count(remote):
    return sum(command[:2] == ["git", "push"] for command in remote.commands)


def pr_count(remote):
    return sum(command[:3] == ["gh", "pr", "create"] for command in remote.commands)


@pytest.mark.parametrize("catalog", [False, True])
@pytest.mark.parametrize(
    "fault, state, remote_exists, retry_pushes, retry_creates",
    [
        ("fail_push_before", PromotionState.PUBLISHING, False, 1, 1),
        ("fail_push_after", PromotionState.PUBLISHING, True, 0, 1),
        ("fail_pr_before", PromotionState.PUSHED, True, 0, 1),
        ("fail_pr_after", PromotionState.PUSHED, True, 0, 0),
    ],
)
def test_retry_recovers_exact_commit_after_external_failure(
    tmp_path, catalog, fault, state, remote_exists, retry_pushes, retry_creates
):
    if catalog:
        remote, app, service, artifact = setup(tmp_path)
        plan = service.prepare([artifact.path], "work")
    else:
        remote, service, plan = prepared_promotion(tmp_path, "release/notes")
        app = service.application
    preview = service.preview(plan.id)
    reviewed = service.read(plan.id)
    setattr(remote, fault, True)
    with pytest.raises(PromotionError, match="Publication incomplete"):
        service.submit(plan.id, confirmed=True)
    saved = service.read(plan.id)
    assert saved.state == state
    assert saved.branch == f"scratchpad/{plan.id}"
    assert saved.publication_commit
    assert saved.preview_tree == reviewed.preview_tree
    assert saved.bundle_sha256
    assert (service.root / plan.id / "publication.bundle").is_file()
    assert bool(remote.git("branch", "--list", saved.branch)) is remote_exists
    if remote_exists:
        assert remote.git("rev-parse", saved.branch) == saved.publication_commit

    # Reopen from disk; neither prepare nor commit is allowed again.
    reopened = PromotionService(app, runner=remote)
    assert reopened.preview(plan.id) == preview
    assert reopened.read(plan.id) == saved
    pushes, creates = push_count(remote), pr_count(remote)
    with pytest.raises(PromotionError, match="explicit confirmation"):
        reopened.submit(plan.id)
    submitted = reopened.submit(plan.id, confirmed=True)
    assert submitted.state == PromotionState.SUBMITTED
    assert submitted.publication_commit == saved.publication_commit
    assert submitted.branch == saved.branch
    assert push_count(remote) == pushes + retry_pushes
    assert pr_count(remote) == creates + retry_creates
    assert len(remote.pull_requests) == 1
    assert remote.git("rev-parse", submitted.branch) == saved.publication_commit
    assert remote.git("rev-parse", f"{submitted.branch}^") == reviewed.base_revision
    assert remote.git("rev-parse", f"{submitted.branch}^{{tree}}") == reviewed.preview_tree
    assert remote.git("rev-parse", "release/notes") == reviewed.base_revision
    assert remote.git("rev-parse", "main") == remote.main_revision
    assert sum(command[:2] == ["git", "commit"] for command in remote.commands) == 1
    with pytest.raises(PromotionError, match="already submitted"):
        reopened.submit(plan.id, confirmed=True)
    assert len(remote.pull_requests) == 1


def pushed_plan(tmp_path):
    remote, service, plan = prepared_promotion(tmp_path, "release/notes")
    service.preview(plan.id)
    remote.fail_pr_before = True
    with pytest.raises(PromotionError, match="Publication incomplete"):
        service.submit(plan.id, confirmed=True)
    return remote, service, service.read(plan.id)


@pytest.mark.parametrize("change", ["head", "base", "deleted", "foreign_pr"])
def test_retry_refuses_incompatible_remote_state(tmp_path, change):
    remote, service, plan = pushed_plan(tmp_path)
    if change == "head":
        remote.git("branch", "-f", plan.branch, "main")
    elif change == "base":
        remote.git("checkout", "release/notes")
        remote.git("commit", "--allow-empty", "-m", "advance base")
        remote.git("checkout", "main")
    elif change == "deleted":
        remote.git("branch", "-D", plan.branch)
    else:
        repository = plan.destination.repository
        remote.pull_requests.append({
            "state": "open", "draft": False,
            "head": {"ref": plan.branch, "sha": plan.publication_commit,
                     "repo": {"full_name": repository}},
            "base": {"ref": plan.preview_base_branch, "sha": plan.base_revision,
                     "repo": {"full_name": repository}},
            "html_url": f"https://github.invalid/{repository}/pull/99",
        })
    pushes, creates = push_count(remote), pr_count(remote)
    with pytest.raises(PromotionError, match="Publication incomplete"):
        PromotionService(service.application, runner=remote).submit(plan.id, confirmed=True)
    assert push_count(remote) == pushes
    assert pr_count(remote) == creates
    assert service.read(plan.id).state == PromotionState.PUSHED


def test_pending_intent_cannot_publish_changed_source_or_corrupt_bundle(tmp_path):
    remote, service, plan = prepared_promotion(tmp_path, "release/notes")
    service.preview(plan.id)
    remote.fail_push_before = True
    with pytest.raises(PromotionError, match="Publication incomplete"):
        service.submit(plan.id, confirmed=True)
    saved = service.read(plan.id)
    source = service.application.root / saved.files[0].source_path
    before = source.read_bytes()
    source.write_bytes(before + b"\nchanged\n")
    pushes = push_count(remote)
    with pytest.raises(PromotionError, match="source changed"):
        service.submit(plan.id, confirmed=True)
    source.write_bytes(before)
    bundle = service.root / plan.id / "publication.bundle"
    bundle.write_bytes(bundle.read_bytes() + b"corrupt")
    with pytest.raises(PromotionError, match="bundle is corrupt"):
        service.submit(plan.id, confirmed=True)
    assert push_count(remote) == pushes
    assert not remote.git("branch", "--list", saved.branch)


def test_legacy_orphan_branch_is_not_overwritten(tmp_path):
    remote, service, plan = prepared_promotion(tmp_path, "release/notes")
    service.preview(plan.id)
    remote.git("branch", f"scratchpad/{plan.id}", remote.release_revision)
    with pytest.raises(PromotionError, match="already exists without a matching saved intent"):
        service.submit(plan.id, confirmed=True)
    assert push_count(remote) == 0
    assert pr_count(remote) == 0
    assert service.read(plan.id).state == PromotionState.PREVIEWED


def test_pending_operation_lock_refuses_concurrent_submit(tmp_path):
    remote, service, plan = prepared_promotion(tmp_path, "release/notes")
    service.preview(plan.id)
    with service._operation(plan.id):
        with pytest.raises(PromotionError, match="already being operated on"):
            PromotionService(service.application, runner=remote).submit(plan.id, confirmed=True)
    remote.assert_no_publication()
