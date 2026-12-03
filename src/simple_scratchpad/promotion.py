"""Reviewed artifact-to-GitHub draft pull-request promotion."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
import difflib
import hashlib
import shutil
import subprocess
import tempfile
import uuid
from typing import Callable, Iterable

from .application import ScratchpadApplication
from .destination_catalog import CatalogError, catalog_bytes, checkout_path
from .external_process import run_external
from .io_utils import atomic_write_bytes, atomic_write_text
from .models import GitHubDestination, PromotionFile, PromotionPlan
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
                str(raw.get("state", "prepared")),
                str(raw["base_revision"]) if raw.get("base_revision") else None,
                str(raw["preview_sha256"]) if raw.get("preview_sha256") else None,
                str(raw["branch"]) if raw.get("branch") else None,
                str(raw["pull_request_url"]) if raw.get("pull_request_url") else None,
                preview_base_branch=(
                    str(raw["preview_base_branch"]) if raw.get("preview_base_branch") else None
                ),
                preview_tree=str(raw["preview_tree"]) if raw.get("preview_tree") else None,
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

    def render_diff(self, plan: PromotionPlan, checkout: Path) -> str:
        self._verify_sources(plan)
        chunks: list[str] = []
        for item in plan.files:
            source = self._directory(plan.id) / "files" / item.target_path
            target = checkout / item.target_path
            before = target.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if target.exists() else []
            after = source.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            chunks.extend(difflib.unified_diff(before, after, fromfile=f"a/{item.target_path.as_posix()}", tofile=f"b/{item.target_path.as_posix()}"))
        return "".join(chunks) or "No content changes.\n"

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

    def _stage_catalog_promotion(self, plan: PromotionPlan, checkout: Path) -> tuple[str, str]:
        """Review the actual staged Git tree, not a text-only approximation of it."""
        self._verify_sources(plan)
        if plan.destination.catalog_path is None:
            raise PromotionError("destination catalog is not enabled")
        if self.application.config.load().destination(plan.destination.name) != plan.destination:
            raise PromotionError("destination settings changed; prepare a new promotion")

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
            catalog = Path(plan.destination.catalog_path)
            targets = [item.target_path for item in plan.files]
            paths = [*targets, catalog]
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
            body = catalog_bytes(
                checkout, plan.destination,
                promoted=set(targets), verify_existing=verify_base_file,
            )
            target = checkout_path(checkout, catalog)
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(target, body)
        except (CatalogError, UnicodeError, OSError, ValueError) as exc:
            raise PromotionError(f"destination catalog refused: {exc}") from exc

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

    def preview(self, identity: str) -> str:
        plan = self.read(identity)
        if plan.state == "submitted":
            raise PromotionError("a submitted promotion cannot be previewed again")
        tree = None
        with tempfile.TemporaryDirectory(prefix="scratchpad-promotion-preview-") as raw:
            checkout = Path(raw) / "target"
            base_branch = self._clone_base(
                plan.destination.repository, checkout, plan.destination.base_branch, shallow=True
            )
            base_revision = self._run(["git", "rev-parse", "HEAD"], cwd=checkout).stdout.strip()
            if plan.destination.catalog_path is not None:
                diff, tree = self._stage_catalog_promotion(plan, checkout)
            else:
                diff = self.render_diff(plan, checkout)
        digest = hashlib.sha256(diff.encode("utf-8")).hexdigest()
        atomic_write_text(self._directory(plan.id) / "preview.diff", diff)
        previewed = replace(
            plan,
            state="previewed",
            base_revision=base_revision,
            preview_sha256=digest,
            preview_base_branch=base_branch,
            preview_tree=tree,
        )
        self._write_manifest(previewed)
        return diff

    def submit(self, identity: str, *, confirmed: bool = False) -> PromotionPlan:
        if not confirmed:
            raise PromotionError("promotion submission requires explicit confirmation")
        plan = self.read(identity)
        if plan.state == "submitted":
            raise PromotionError(f"promotion was already submitted: {plan.pull_request_url}")
        if (
            plan.state != "previewed"
            or not plan.base_revision
            or not plan.preview_sha256
            or not plan.preview_base_branch
        ):
            raise PromotionError("preview the exact destination diff and base branch before submitting")
        if plan.destination.base_branch and plan.destination.base_branch != plan.preview_base_branch:
            raise PromotionError("the previewed base branch does not match the destination")
        self._verify_sources(plan)
        with tempfile.TemporaryDirectory(prefix="scratchpad-promotion-submit-") as raw:
            checkout = Path(raw) / "target"
            self._run(["gh", "auth", "status"])
            base_branch = self._clone_base(
                plan.destination.repository, checkout, plan.preview_base_branch
            )
            current_revision = self._run(["git", "rev-parse", "HEAD"], cwd=checkout).stdout.strip()
            if current_revision != plan.base_revision:
                raise PromotionError("the destination changed after preview; prepare a new exact preview")
            catalog_enabled = plan.destination.catalog_path is not None
            if catalog_enabled:
                if not plan.preview_tree:
                    raise PromotionError("preview the destination catalog and staged tree before submitting")
                current_diff, current_tree = self._stage_catalog_promotion(plan, checkout)
                if current_tree != plan.preview_tree:
                    raise PromotionError("the exact staged tree changed after preview")
            else:
                current_diff = self.render_diff(plan, checkout)
            if hashlib.sha256(current_diff.encode("utf-8")).hexdigest() != plan.preview_sha256:
                raise PromotionError("the exact destination diff changed after preview")
            branch = f"scratchpad/{plan.id}"
            self._run(["git", "checkout", "-b", branch], cwd=checkout)
            if not catalog_enabled:
                for item in plan.files:
                    target = checkout / item.target_path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(self._directory(plan.id) / "files" / item.target_path, target)
                self._run(["git", "add", *[item.target_path.as_posix() for item in plan.files]], cwd=checkout)
            status = self._run(["git", "status", "--porcelain"], cwd=checkout).stdout
            if not status.strip():
                raise PromotionError("destination already contains the planned bytes; no pull request is needed")
            self._run(["git", "commit", "-m", f"docs: promote Scratchpad material ({plan.id})"], cwd=checkout)
            if catalog_enabled:
                committed = self._run(["git", "rev-parse", "HEAD^{tree}"], cwd=checkout).stdout.strip()
                if committed != plan.preview_tree:
                    raise PromotionError("the committed tree differs from the reviewed staged tree")
                remote = self._run(
                    ["git", "ls-remote", "--heads", "origin", f"refs/heads/{base_branch}"],
                    cwd=checkout,
                ).stdout.split()
                if not remote or remote[0] != plan.base_revision:
                    raise PromotionError("the destination changed after preview; prepare a new exact preview")
            self._run(["git", "push", "-u", "origin", branch], cwd=checkout)
            result = self._run([
                "gh", "pr", "create", "--draft", "--repo", plan.destination.repository,
                "--base", base_branch, "--head", branch,
                "--title", f"Promote Scratchpad material ({plan.id})",
                "--body", "Prepared and reviewed through Simple Scratchpad.",
            ], cwd=checkout)
            url = result.stdout.strip().splitlines()[-1]
        submitted = replace(plan, state="submitted", branch=branch, pull_request_url=url)
        self._write_manifest(submitted)
        return submitted
