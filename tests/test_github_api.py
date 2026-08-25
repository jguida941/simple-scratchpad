from __future__ import annotations

import json
import subprocess

import pytest

from simple_scratchpad.github_api import (
    REPOSITORIES_ENDPOINT,
    GitHubApiClient,
    GitHubApiError,
)


def _completed(args, payload, *, returncode: int = 0, stderr: str = ""):
    return subprocess.CompletedProcess(
        args,
        returncode,
        stdout=json.dumps(payload) if not isinstance(payload, str) else payload,
        stderr=stderr,
    )


def test_github_api_discovers_account_repositories_branches_and_folders() -> None:
    calls: list[list[str]] = []

    def runner(args, **_kwargs):
        calls.append(args)
        endpoint = args[-1]
        if endpoint == "user":
            return _completed(args, {"login": "octocat", "name": "The Octocat"})
        if endpoint.startswith("user/repos"):
            return _completed(
                args,
                [[
                    {
                        "full_name": "octocat/notes",
                        "default_branch": "main",
                        "private": True,
                        "archived": False,
                        "permissions": {"push": True},
                    },
                    {
                        "full_name": "acme/docs",
                        "default_branch": "develop",
                        "private": False,
                        "archived": False,
                        "permissions": {"push": True},
                    },
                ]],
            )
        if endpoint.startswith("repos/octocat/notes/branches"):
            return _completed(args, [[{"name": "main"}, {"name": "release"}]])
        if endpoint.startswith("repos/octocat/notes/git/trees/main"):
            return _completed(
                args,
                {
                    "truncated": False,
                    "tree": [
                        {"path": "docs", "type": "tree"},
                        {"path": "docs/notes", "type": "tree"},
                        {"path": "README.md", "type": "blob"},
                    ],
                },
            )
        raise AssertionError(endpoint)

    client = GitHubApiClient(runner=runner)
    assert client.account().login == "octocat"
    assert [item.full_name for item in client.repositories()] == [
        "acme/docs",
        "octocat/notes",
    ]
    assert client.branches("octocat/notes") == ("main", "release")
    assert [item.path for item in client.directories("octocat/notes", "main")] == [
        "",
        "docs",
        "docs/notes",
    ]
    assert all(call[:2] == ["gh", "api"] for call in calls)
    assert all("X-GitHub-Api-Version: 2022-11-28" in call for call in calls)
    assert REPOSITORIES_ENDPOINT in [call[-1] for call in calls]
    assert "&" in REPOSITORIES_ENDPOINT and "%" not in REPOSITORIES_ENDPOINT
    assert GitHubApiClient.login_command() == (
        "gh",
        "auth",
        "login",
        "--hostname",
        "github.com",
        "--web",
        "--clipboard",
    )


def test_github_api_reports_auth_and_truncated_tree_without_guessing() -> None:
    def unauthenticated(args, **_kwargs):
        return _completed(args, "", returncode=1, stderr="To get started, run: gh auth login")

    with pytest.raises(GitHubApiError, match="not connected"):
        GitHubApiClient(runner=unauthenticated).repositories()

    def truncated(args, **_kwargs):
        return _completed(args, {"truncated": True, "tree": []})

    with pytest.raises(GitHubApiError, match="too large"):
        GitHubApiClient(runner=truncated).directories("owner/repo", "main")
