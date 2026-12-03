"""Reviewed artifact-to-GitHub draft pull-request promotion."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from typing import Callable, Iterable, Iterator
from urllib.parse import urlencode, urlsplit

from .application import ScratchpadApplication
from .destination_catalog import CatalogError, catalog_bytes, checkout_path
from .external_process import run_external
from .io_utils import atomic_write_bytes, atomic_write_text
from .models import GitHubDestination, PromotionFile, PromotionPlan, PromotionState
from .toml_codec import dumps, loads


PROMOTION_SCHEMA = 1


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class PromotionError(RuntimeError):
    pass


class PromotionService:
    """Prepare recoverable bundles, then publish only after explicit review."""

    def __init__(
        self,
        application: ScratchpadApplication,
        *,
        runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    ) -> None:
        self.application = application
        self.root = application.root / ".scratchpad" / "promotions"
        self.runner = runner

    def _directory(self, identity: str) -> Path:
        if not identity or Path(identity).name != identity:
            raise PromotionError("promotion id contains invalid characters")
        return self.root / identity

    def _write_manifest(self, plan: PromotionPlan) -> None:
        destination = {
            "name": plan.destination.name,
            "repository": plan.destination.repository,
            "directory": plan.destination.directory,
        }
        if plan.destination.base_branch:
            destination["base_branch"] = plan.destination.base_branch
        destination.update(plan.destination.catalog_fields())
        document = {
            "schema": PROMOTION_SCHEMA,
            "id": plan.id,
            "created_at": plan.created_at,
            "state": plan.state,
            "source_revision": plan.source_revision,
            "destination": destination,
        }
        if plan.branch:
            document["branch"] = plan.branch
        if plan.pull_request_url:
            document["pull_request_url"] = plan.pull_request_url
        if plan.base_revision:
            document["base_revision"] = plan.base_revision
        if plan.preview_sha256:
            document["preview_sha256"] = plan.preview_sha256
        if plan.preview_base_branch:
            document["preview_base_branch"] = plan.preview_base_branch
        if plan.preview_tree:
            document["preview_tree"] = plan.preview_tree
        if plan.publication_commit:
            document["publication_commit"] = plan.publication_commit
        if plan.bundle_sha256:
            document["bundle_sha256"] = plan.bundle_sha256
        files: list[dict[str, str]] = []
        for item in plan.files:
            files.append(
                {
                    "source_path": item.source_path.as_posix(),
                    "target_path": item.target_path.as_posix(),
                    "sha256": item.sha256,
                }
            )
        document["files"] = files
        atomic_write_text(self._directory(plan.id) / "manifest.toml", dumps(document))

    def prepare(
        self,
        paths: Iterable[str | Path],
        destination_name: str,
        *,
        directory: str | None = None,
    ) -> PromotionPlan:
        destination = self.application.config.load().destination(destination_name)
        target_directory = destination.directory if directory is None else directory.strip("/")
        pure_directory = PurePosixPath(target_directory)
        if (
            pure_directory.is_absolute()
            or any(part.startswith(".") for part in pure_directory.parts)
            or any(char in target_directory for char in ("\\", ":", "\r", "\n", "\x00"))
        ):
            raise PromotionError("promotion directory must stay inside the destination repository")
        if destination.catalog_path is not None and target_directory != destination.directory:
            raise PromotionError("catalog-enabled destinations must use their configured note directory")
        artifacts = [self.application.artifact(path) for path in paths]
        if not artifacts:
            raise PromotionError("at least one artifact is required")
        identity = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:10]}"
        bundle = self._directory(identity)
        bundle.mkdir(parents=True, exist_ok=False)
        files: list[PromotionFile] = []
        target_paths: set[Path] = set()
        try:
            for artifact in artifacts:
                relative = (
                    artifact.path
                    if destination.catalog_preserve_categories
                    else Path(artifact.path.name)
                )
                target = Path(*pure_directory.parts, *relative.parts)
                if any(item.as_posix().casefold() == target.as_posix().casefold() for item in target_paths):
                    raise PromotionError(f"multiple artifacts would overwrite {target.as_posix()} in the destination")
                if (
                    destination.catalog_path is not None
                    and target.as_posix().casefold() == destination.catalog_path.casefold()
                ):
                    raise PromotionError("a promoted note collides with the destination catalog")
                target_paths.add(target)
                data = (self.application.root / artifact.path).read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                if digest != artifact.sha256:
                    raise PromotionError(f"artifact changed while preparing: {artifact.path.as_posix()}")
                if destination.catalog_preserve_categories:
                    try:
                        payload = checkout_path(bundle / "files", target)
                    except CatalogError as exc:
                        raise PromotionError(f"invalid category-preserving target: {exc}") from exc
                else:
                    payload = bundle / "files" / target
                atomic_write_bytes(payload, data)
                files.append(PromotionFile(artifact.path, target, digest))
            source_revision = hashlib.sha256(
                "\n".join(f"{item.source_path}:{item.sha256}" for item in files).encode("utf-8")
            ).hexdigest()
            plan = PromotionPlan(identity, destination, source_revision, tuple(files), _utc_now())
            self._write_manifest(plan)
            return plan
        except Exception:
            shutil.rmtree(bundle, ignore_errors=True)
            raise

    def read(self, identity: str) -> PromotionPlan:
        manifest = self._directory(identity) / "manifest.toml"
        if not manifest.is_file():
            raise FileNotFoundError(f"promotion plan does not exist: {identity}")
        try:
            raw = loads(manifest.read_text(encoding="utf-8"))
            if raw.get("schema") != PROMOTION_SCHEMA or raw.get("id") != identity:
                raise PromotionError("unsupported or mismatched promotion manifest")
            destination = raw["destination"]
            return PromotionPlan(
                identity,
                GitHubDestination.from_mapping(destination),
                str(raw["source_revision"]),
                tuple(
                    PromotionFile(Path(item["source_path"]), Path(item["target_path"]), str(item["sha256"]))
                    for item in raw["files"]
                ),
                str(raw["created_at"]),
                PromotionState(raw.get("state", "prepared")),
                str(raw["base_revision"]) if raw.get("base_revision") else None,
                str(raw["preview_sha256"]) if raw.get("preview_sha256") else None,
                str(raw["branch"]) if raw.get("branch") else None,
                str(raw["pull_request_url"]) if raw.get("pull_request_url") else None,
                preview_base_branch=(
                    str(raw["preview_base_branch"]) if raw.get("preview_base_branch") else None
                ),
                preview_tree=str(raw["preview_tree"]) if raw.get("preview_tree") else None,
                publication_commit=str(raw["publication_commit"]) if raw.get("publication_commit") else None,
                bundle_sha256=str(raw["bundle_sha256"]) if raw.get("bundle_sha256") else None,
            )
        except PromotionError:
            raise
        except Exception as exc:
            raise PromotionError(f"promotion manifest is corrupt: {identity}: {exc}") from exc

    def plans(self) -> tuple[PromotionPlan, ...]:
        if not self.root.exists():
            return ()
        return tuple(self.read(item.name) for item in sorted(self.root.iterdir(), reverse=True) if item.is_dir())

    def _verify_sources(self, plan: PromotionPlan) -> None:
        for item in plan.files:
            source = self.application.root / item.source_path
            if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != item.sha256:
                raise PromotionError(f"source changed after plan preparation: {item.source_path.as_posix()}")
            payload = self._directory(plan.id) / "files" / item.target_path
            if not payload.is_file() or hashlib.sha256(payload.read_bytes()).hexdigest() != item.sha256:
                raise PromotionError(f"promotion bundle is incomplete or corrupt: {item.target_path.as_posix()}")

    def _run(self, args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        if self.runner is None:
            result = run_external(args, cwd=cwd, text=True, capture_output=True, check=False)
        else:
            result = self.runner(args, cwd=cwd, text=True, capture_output=True, check=False)
        if result.returncode != 0:
            raise PromotionError(f"command failed ({' '.join(args)}): {result.stderr.strip() or result.stdout.strip()}")
        return result

    def _clone_base(
        self,
        repository: str,
        checkout: Path,
        branch: str | None,
        *,
        shallow: bool = False,
    ) -> str:
        options: list[str] = ["--config", "core.autocrlf=false"]
        if branch is not None:
            options.extend(["--branch", branch])
        if shallow:
            options.extend(["--depth", "1"])
        command = ["gh", "repo", "clone", repository, str(checkout)]
        if options:
            command.extend(["--", *options])
        self._run(command)
        actual = self._run(["git", "branch", "--show-current"], cwd=checkout).stdout.strip()
        if not actual or (branch is not None and actual != branch):
            raise PromotionError("could not check out the intended destination base branch")
        return actual

    def _verify_destination(self, plan: PromotionPlan) -> None:
        if self.application.config.load().destination(plan.destination.name) != plan.destination:
            raise PromotionError("destination settings changed; prepare a new promotion")

    def _stage_promotion(self, plan: PromotionPlan, checkout: Path) -> tuple[str, str]:
        """Review the actual staged Git tree for both notes-only and catalog plans."""
        self._verify_sources(plan)
        self._verify_destination(plan)

        def blob_hash(path: Path) -> str:
            return self._run(
                ["git", "hash-object", "--no-filters", "--", path.as_posix()], cwd=checkout
            ).stdout.strip()

        def verify_base_file(relative: Path) -> None:
            entry = self._run(
                ["git", "--literal-pathspecs", "ls-tree", "HEAD", "--", relative.as_posix()],
                cwd=checkout,
            ).stdout
            if not entry.startswith(("100644 blob ", "100755 blob ")):
                raise PromotionError(f"destination path is not a tracked regular file: {relative.as_posix()}")
            expected = self._run(
                ["git", "rev-parse", f"HEAD:{relative.as_posix()}"], cwd=checkout
            ).stdout.strip()
            if blob_hash(relative) != expected:
                raise PromotionError(f"checkout bytes differ from the base blob: {relative.as_posix()}")

        try:
            catalog = Path(plan.destination.catalog_path) if plan.destination.catalog_path else None
            targets = [item.target_path for item in plan.files]
            paths = targets + ([catalog] if catalog is not None else [])
            if len({path.as_posix().casefold() for path in paths}) != len(paths):
                raise CatalogError("a promoted note collides with the destination catalog")
            for path in paths:
                target = checkout_path(checkout, path)
                if target.exists():
                    verify_base_file(path)
            for item in plan.files:
                target = checkout_path(checkout, item.target_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self._directory(plan.id) / "files" / item.target_path, target)
            if catalog is not None:
                body = catalog_bytes(
                    checkout, plan.destination,
                    promoted=set(targets), verify_existing=verify_base_file,
                )
                target = checkout_path(checkout, catalog)
                target.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_bytes(target, body)
        except (CatalogError, UnicodeError, OSError, ValueError) as exc:
            raise PromotionError(f"destination files or catalog refused: {exc}") from exc

        self._run(
            ["git", "--literal-pathspecs", "add", "--", *[path.as_posix() for path in paths]],
            cwd=checkout,
        )
        for path in paths:
            staged = self._run(
                ["git", "rev-parse", f":{path.as_posix()}"], cwd=checkout
            ).stdout.strip()
            if blob_hash(path) != staged:
                raise PromotionError(f"Git filters changed the staged bytes: {path.as_posix()}")
        tree = self._run(["git", "write-tree"], cwd=checkout).stdout.strip()
        diff = self._run(
            [
                "git", "diff", "--cached", "--binary", "--full-index",
                "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", "HEAD",
            ],
            cwd=checkout,
        ).stdout
        return diff or "No content changes.\n", tree

    @contextmanager
    def _operation(self, identity: str) -> Iterator[None]:
        """Serialize a plan across CLI, desktop, and browser processes.

        The OS releases the advisory lock on process exit, including a crash.
        The lock file is not a publication receipt and may remain on disk.
        """
        directory = self._directory(identity)
        if not (directory / "manifest.toml").is_file():
            raise FileNotFoundError(f"promotion plan does not exist: {identity}")
        with (directory / "operation.lock").open("a+b") as handle:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                def acquire() -> None:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)

                def release() -> None:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                def acquire() -> None:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

                def release() -> None:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            try:
                acquire()
            except OSError as exc:
                raise PromotionError("this promotion is already being operated on") from exc
            try:
                yield
            finally:
                release()

    def reviewed_preview(self, identity: str) -> str:
        plan = self.read(identity)
        data = (self._directory(identity) / "preview.diff").read_bytes()
        if not plan.preview_sha256 or hashlib.sha256(data).hexdigest() != plan.preview_sha256:
            raise PromotionError("saved reviewed preview is missing or corrupt")
        return data.decode("utf-8")

    def preview(self, identity: str) -> str:
        with self._operation(identity):
            plan = self.read(identity)
            if plan.state.recoverable:
                # Never rewrite an already confirmed publication intent.
                return self.reviewed_preview(identity)
            if plan.state == PromotionState.SUBMITTED:
                raise PromotionError("a submitted promotion cannot be previewed again")
            with tempfile.TemporaryDirectory(prefix="scratchpad-promotion-preview-") as raw:
                checkout = Path(raw) / "target"
                base_branch = self._clone_base(
                    plan.destination.repository, checkout, plan.destination.base_branch, shallow=True
                )
                base_revision = self._run(["git", "rev-parse", "HEAD"], cwd=checkout).stdout.strip()
                diff, tree = self._stage_promotion(plan, checkout)
            digest = hashlib.sha256(diff.encode("utf-8")).hexdigest()
            atomic_write_text(self._directory(plan.id) / "preview.diff", diff)
            self._write_manifest(replace(
                plan,
                state=PromotionState.PREVIEWED,
                base_revision=base_revision,
                preview_sha256=digest,
                preview_base_branch=base_branch,
                preview_tree=tree,
            ))
            return diff

    def _remote_revision(self, checkout: Path, branch: str) -> str | None:
        ref = f"refs/heads/{branch}"
        lines = self._run(["git", "ls-remote", "--heads", "origin", ref], cwd=checkout).stdout.splitlines()
        if not lines:
            return None
        fields = lines[0].split()
        if len(lines) != 1 or len(fields) != 2 or fields[1] != ref:
            raise PromotionError(f"ambiguous remote branch: {branch}")
        return fields[0]

    def _require_current_base(self, plan: PromotionPlan, checkout: Path) -> None:
        if not plan.preview_base_branch or self._remote_revision(
            checkout, plan.preview_base_branch
        ) != plan.base_revision:
            raise PromotionError("the destination changed after preview; prepare a new exact preview")

    def _validate_review(self, plan: PromotionPlan) -> None:
        if not (
            plan.base_revision and plan.preview_sha256 and plan.preview_base_branch and plan.preview_tree
        ):
            raise PromotionError("preview the exact destination diff and base branch before submitting")
        if plan.destination.base_branch and plan.destination.base_branch != plan.preview_base_branch:
            raise PromotionError("the previewed base branch does not match the destination")
        self.reviewed_preview(plan.id)

    def _verify_publication_commit(self, plan: PromotionPlan, checkout: Path) -> None:
        commit = plan.publication_commit
        if not commit or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
            raise PromotionError("publication intent is missing its exact commit")
        ancestry = self._run(["git", "rev-list", "--parents", "-n", "1", commit], cwd=checkout).stdout.split()
        tree = self._run(["git", "rev-parse", f"{commit}^{{tree}}"], cwd=checkout).stdout.strip()
        if ancestry != [commit, plan.base_revision] or tree != plan.preview_tree:
            raise PromotionError("publication commit differs from the reviewed parent or tree")

    def _record_intent(self, plan: PromotionPlan, checkout: Path) -> PromotionPlan:
        branch = f"scratchpad/{plan.id}"
        if branch == plan.preview_base_branch or self._remote_revision(checkout, branch) is not None:
            raise PromotionError("publication branch already exists without a matching saved intent; refusing to overwrite it")
        self._run(["git", "checkout", "-b", branch], cwd=checkout)
        self._run(["git", "commit", "-m", f"docs: promote Scratchpad material ({plan.id})"], cwd=checkout)
        commit = self._run(["git", "rev-parse", "HEAD"], cwd=checkout).stdout.strip()
        intent = replace(plan, state=PromotionState.PUBLISHING, branch=branch, publication_commit=commit)
        self._verify_publication_commit(intent, checkout)
        # Save the exact commit object and its reviewed parent prerequisite before
        # any network write. A restarted process can push that same object.
        with tempfile.TemporaryDirectory(prefix="scratchpad-publication-bundle-") as raw:
            bundle = Path(raw) / "publication.bundle"
            self._run(
                ["git", "bundle", "create", str(bundle), f"refs/heads/{branch}", f"^{plan.base_revision}"],
                cwd=checkout,
            )
            data = bundle.read_bytes()
        atomic_write_bytes(self._directory(plan.id) / "publication.bundle", data)
        intent = replace(intent, bundle_sha256=hashlib.sha256(data).hexdigest())
        self._write_manifest(intent)
        return intent

    def _matching_pull_request(self, plan: PromotionPlan, checkout: Path) -> str | None:
        repository = plan.destination.repository
        owner = repository.split("/", 1)[0]
        query = urlencode({"state": "all", "head": f"{owner}:{plan.branch}", "per_page": 100})
        result = self._run(
            ["gh", "api", "--paginate", "--slurp", f"repos/{repository}/pulls?{query}"],
            cwd=checkout,
        )
        try:
            pages = json.loads(result.stdout)
            if not isinstance(pages, list) or not all(isinstance(page, list) for page in pages):
                raise ValueError("expected paginated pull request records")
            matches = [item for page in pages for item in page]
            if not matches:
                return None
            if len(matches) != 1:
                raise ValueError("multiple pull requests for the publication branch")
            pr = matches[0]
            head, base = pr["head"], pr["base"]
            if (
                pr["state"] != "open" or pr["draft"] is not True
                or head["repo"]["full_name"].casefold() != repository.casefold()
                or base["repo"]["full_name"].casefold() != repository.casefold()
                or head["ref"] != plan.branch or head["sha"] != plan.publication_commit
                or base["ref"] != plan.preview_base_branch or base["sha"] != plan.base_revision
            ):
                raise ValueError("pull request does not match the reviewed draft, repository, head and base")
            url = pr["html_url"]
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.netloc or not re.fullmatch(
                rf"/{re.escape(repository)}/pull/[1-9][0-9]*", parsed.path, flags=re.IGNORECASE
            ):
                raise ValueError("invalid pull request URL")
            return url
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            raise PromotionError(f"cannot reconcile publication pull request: {exc}") from exc

    def _resume_intent(self, plan: PromotionPlan, checkout: Path) -> PromotionPlan:
        if (
            not plan.state.recoverable or plan.branch != f"scratchpad/{plan.id}"
            or plan.branch == plan.preview_base_branch or not plan.publication_commit
            or not plan.bundle_sha256
        ):
            raise PromotionError("invalid saved publication intent")
        self._require_current_base(plan, checkout)
        remote = self._remote_revision(checkout, plan.branch)
        if remote is not None and remote != plan.publication_commit:
            raise PromotionError("publication branch differs from the saved commit; refusing to overwrite it")
        if remote is None:
            if plan.state == PromotionState.PUSHED:
                raise PromotionError("previously pushed publication branch is missing; refusing to recreate it")
            # A PR associated with a missing ref is ambiguous. Do not recreate it.
            if self._matching_pull_request(plan, checkout) is not None:
                raise PromotionError("publication pull request already exists but its branch is missing")
            self._verify_sources(plan)
            self._verify_destination(plan)
            bundle = self._directory(plan.id) / "publication.bundle"
            try:
                data = bundle.read_bytes()
            except OSError as exc:
                raise PromotionError("saved publication bundle is missing") from exc
            if hashlib.sha256(data).hexdigest() != plan.bundle_sha256:
                raise PromotionError("saved publication bundle is corrupt")
            # Fetch the persisted object, not a newly generated commit.
            self._run(
                ["git", "fetch", "--no-tags", str(bundle), f"refs/heads/{plan.branch}"],
                cwd=checkout,
            )
            self._verify_publication_commit(plan, checkout)
            self._require_current_base(plan, checkout)
            ref = f"refs/heads/{plan.branch}"
            self._run(
                ["git", "push", f"--force-with-lease={ref}:", "origin", f"{plan.publication_commit}:{ref}"],
                cwd=checkout,
            )
        else:
            self._run(["git", "fetch", "--no-tags", "origin", f"refs/heads/{plan.branch}"], cwd=checkout)
            self._verify_publication_commit(plan, checkout)
        if self._remote_revision(checkout, plan.branch) != plan.publication_commit:
            raise PromotionError("remote publication branch did not retain the saved commit")
        pushed = replace(plan, state=PromotionState.PUSHED)
        self._write_manifest(pushed)
        self._require_current_base(pushed, checkout)
        url = self._matching_pull_request(pushed, checkout)
        if url is None:
            self._run([
                "gh", "pr", "create", "--draft", "--repo", pushed.destination.repository,
                "--base", pushed.preview_base_branch, "--head", pushed.branch,
                "--title", f"Promote Scratchpad material ({pushed.id})",
                "--body", "Prepared and reviewed through Simple Scratchpad.",
            ], cwd=checkout)
            url = self._matching_pull_request(pushed, checkout)
            if url is None:
                raise PromotionError("pull request creation is not yet confirmed; retry to reconcile it")
        self._require_current_base(pushed, checkout)
        if self._remote_revision(checkout, pushed.branch) != pushed.publication_commit:
            raise PromotionError("publication branch changed during pull request reconciliation")
        submitted = replace(pushed, state=PromotionState.SUBMITTED, pull_request_url=url)
        self._write_manifest(submitted)
        return submitted

    def submit(self, identity: str, *, confirmed: bool = False) -> PromotionPlan:
        if not confirmed:
            raise PromotionError("promotion submission requires explicit confirmation")
        with self._operation(identity):
            plan = self.read(identity)
            if plan.state == PromotionState.SUBMITTED:
                raise PromotionError(f"promotion was already submitted: {plan.pull_request_url}")
            if plan.state != PromotionState.PREVIEWED and not plan.state.recoverable:
                raise PromotionError("preview the exact destination diff and base branch before submitting")
            self._validate_review(plan)
            with tempfile.TemporaryDirectory(prefix="scratchpad-promotion-submit-") as raw:
                checkout = Path(raw) / "target"
                try:
                    self._run(["gh", "auth", "status"])
                    self._clone_base(plan.destination.repository, checkout, plan.preview_base_branch)
                    current = self._run(["git", "rev-parse", "HEAD"], cwd=checkout).stdout.strip()
                    if current != plan.base_revision:
                        raise PromotionError("the destination changed after preview; prepare a new exact preview")
                    if plan.state == PromotionState.PREVIEWED:
                        diff, tree = self._stage_promotion(plan, checkout)
                        if tree != plan.preview_tree:
                            raise PromotionError("the exact staged tree changed after preview")
                        if hashlib.sha256(diff.encode("utf-8")).hexdigest() != plan.preview_sha256:
                            raise PromotionError("the exact destination diff changed after preview")
                        if diff == "No content changes.\n":
                            raise PromotionError("destination already contains the planned bytes; no pull request is needed")
                        self._require_current_base(plan, checkout)
                        plan = self._record_intent(plan, checkout)
                    return self._resume_intent(plan, checkout)
                except (PromotionError, OSError) as exc:
                    current_plan = self.read(identity)
                    if current_plan.state.recoverable:
                        raise PromotionError(
                            f"Publication incomplete ({current_plan.state}): {current_plan.branch} "
                            f"at {current_plan.publication_commit}. Retry the same plan {identity}; "
                            f"do not prepare another publication. {exc}"
                        ) from exc
                    raise
