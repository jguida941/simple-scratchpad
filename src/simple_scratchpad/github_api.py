"""Authenticated GitHub discovery without storing credentials in Scratchpad.

GitHub CLI owns authentication and credential storage.  This adapter uses
``gh api`` with argument arrays to project repository, branch, and directory
choices into the CLI, desktop, and web interfaces.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import subprocess
from typing import Any, Callable
from urllib.parse import quote

from .external_process import run_external


API_VERSION = "2022-11-28"
REPOSITORIES_ENDPOINT = (
    "user/repos?per_page=100&sort=updated&affiliation="
    "owner,collaborator,organization_member"
)


class GitHubApiError(RuntimeError):
    """A bounded, user-facing GitHub discovery failure."""


@dataclass(frozen=True)
class GitHubAccount:
    login: str
    name: str | None = None


@dataclass(frozen=True)
class GitHubRepository:
    full_name: str
    default_branch: str
    private: bool
    archived: bool
    can_push: bool


@dataclass(frozen=True)
class GitHubDirectory:
    path: str

    @property
    def label(self) -> str:
        return self.path or "Repository root"


class GitHubApiClient:
    """Read authenticated GitHub choices through the installed ``gh`` client."""

    def __init__(
        self,
        *,
        runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    ) -> None:
        self.runner = runner

    @staticmethod
    def login_command() -> tuple[str, ...]:
        """Return the reviewed browser-login command for a Qt ``QProcess``."""

        return (
            "gh",
            "auth",
            "login",
            "--hostname",
            "github.com",
            "--web",
            "--clipboard",
        )

    def _request(self, endpoint: str, *, paginate: bool = False) -> Any:
        args = [
            "gh",
            "api",
            "-H",
            "Accept: application/vnd.github+json",
            "-H",
            f"X-GitHub-Api-Version: {API_VERSION}",
        ]
        if paginate:
            args.extend(["--paginate", "--slurp"])
        args.append(endpoint)
        try:
            if self.runner is None:
                result = run_external(
                    args,
                    text=True,
                    capture_output=True,
                    check=False,
                )
            else:
                result = self.runner(
                    args,
                    text=True,
                    capture_output=True,
                    check=False,
                )
        except FileNotFoundError as exc:
            raise GitHubApiError(
                "GitHub CLI is not installed. Install 'gh', then choose Connect GitHub."
            ) from exc
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            if "auth" in detail.casefold() or "login" in detail.casefold():
                raise GitHubApiError(
                    "GitHub is not connected. Choose Connect GitHub, then try again."
                )
            raise GitHubApiError(detail or "GitHub API request failed")
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise GitHubApiError("GitHub returned an unreadable API response") from exc

    @staticmethod
    def _flatten_pages(value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            raise GitHubApiError("GitHub returned an unexpected collection response")
        if value and all(isinstance(page, list) for page in value):
            return [item for page in value for item in page if isinstance(item, dict)]
        return [item for item in value if isinstance(item, dict)]

    def account(self) -> GitHubAccount:
        raw = self._request("user")
        if not isinstance(raw, dict) or not raw.get("login"):
            raise GitHubApiError("GitHub did not return the connected account")
        name = str(raw["name"]) if raw.get("name") else None
        return GitHubAccount(str(raw["login"]), name)

    def repositories(self) -> tuple[GitHubRepository, ...]:
        pages = self._request(REPOSITORIES_ENDPOINT, paginate=True)
        repositories = []
        for item in self._flatten_pages(pages):
            full_name = str(item.get("full_name", "")).strip()
            default_branch = str(item.get("default_branch", "")).strip()
            if not full_name or not default_branch:
                continue
            permissions = item.get("permissions")
            can_push = bool(permissions.get("push")) if isinstance(permissions, dict) else False
            repositories.append(
                GitHubRepository(
                    full_name,
                    default_branch,
                    bool(item.get("private")),
                    bool(item.get("archived")),
                    can_push,
                )
            )
        return tuple(sorted(repositories, key=lambda item: item.full_name.casefold()))

    def branches(self, repository: str) -> tuple[str, ...]:
        safe_repository = quote(repository, safe="/")
        pages = self._request(
            f"repos/{safe_repository}/branches?per_page=100",
            paginate=True,
        )
        names = {
            str(item.get("name", "")).strip()
            for item in self._flatten_pages(pages)
            if item.get("name")
        }
        return tuple(sorted(names, key=str.casefold))

    def directories(
        self,
        repository: str,
        branch: str,
    ) -> tuple[GitHubDirectory, ...]:
        safe_repository = quote(repository, safe="/")
        safe_branch = quote(branch, safe="")
        raw = self._request(
            f"repos/{safe_repository}/git/trees/{safe_branch}?recursive=1"
        )
        if not isinstance(raw, dict) or not isinstance(raw.get("tree"), list):
            raise GitHubApiError("GitHub did not return the repository folder tree")
        if raw.get("truncated"):
            raise GitHubApiError(
                "This repository tree is too large to browse completely; choose a smaller branch or use the CLI override."
            )
        paths = {
            str(item.get("path", "")).strip("/")
            for item in raw["tree"]
            if isinstance(item, dict) and item.get("type") == "tree" and item.get("path")
        }
        return (GitHubDirectory(""),) + tuple(
            GitHubDirectory(path) for path in sorted(paths, key=str.casefold)
        )
