from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from nodepad import cli
from nodepad import canary

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
CLI_REFERENCE = ROOT / "docs" / "cli.md"
PUBLIC_GUIDES = (README, *sorted((ROOT / "docs").rglob("*.md")))


def parser_commands(parser=None, prefix=()):
    parser = parser or cli.build_parser()
    found: dict[tuple[str, ...], object] = {}
    for action in parser._actions:
        choices = getattr(action, "choices", None)
        if not isinstance(choices, dict):
            continue
        for name, child in choices.items():
            command = (*prefix, name)
            if callable(child.get_default("func")):
                found[command] = child
            found.update(parser_commands(child, command))
    return found


COMMANDS = parser_commands()


def test_parser_has_recursive_reachable_inventory():
    assert len(COMMANDS) >= 5
    assert all(callable(parser.get_default("func")) for parser in COMMANDS.values())


def documented_commands() -> set[str]:
    text = "\n".join(path.read_text(encoding="utf-8") for path in (README, CLI_REFERENCE))
    return {
        line.removeprefix("nodepad ")
        for line in text.splitlines()
        if re.fullmatch(r"nodepad(?:[ \t]+[a-z]+)+", line)
    }


@pytest.mark.parametrize("command", sorted(COMMANDS), ids=lambda parts: "-".join(parts))
def test_public_docs_project_every_parser_command(command):
    assert " ".join(command) in documented_commands()


def test_public_docs_do_not_advertise_nonexistent_commands():
    assert documented_commands() == {" ".join(command) for command in COMMANDS}


def test_canary_exercises_every_parser_command_without_a_test_owned_command_list():
    tree = ast.parse(Path(canary.__file__).read_text(encoding="utf-8"))
    invoked = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != "run" or not node.args:
            continue
        argument = node.args[0]
        if not isinstance(argument, ast.List):
            continue
        tokens = [item.value for item in argument.elts if isinstance(item, ast.Constant) and isinstance(item.value, str)]
        if not tokens:
            continue
        candidates = [command for command in COMMANDS if tokens[: len(command)] == list(command)]
        if candidates:
            invoked.add(max(candidates, key=len))
    assert invoked == set(COMMANDS)


def test_public_document_links_and_images_are_relative_existing_and_have_alt_text():
    images: set[Path] = set()
    for document in PUBLIC_GUIDES:
        text = document.read_text(encoding="utf-8")
        links = re.findall(r"(!?)\[([^\]]*)\]\(([^)]+)\)", text)
        for bang, label, target in links:
            if target.startswith(("https://", "http://", "mailto:")) or target.startswith("#"):
                continue
            clean = target.split("#", 1)[0]
            assert not Path(clean).is_absolute(), f"{document}: {target}"
            resolved = (document.parent / clean).resolve()
            assert resolved.exists(), f"{document.relative_to(ROOT)}: {target}"
            if bang:
                assert label.strip(), f"missing alt text for {target}"
                images.add(resolved)
    assert {path.name for path in images} == {
        "cli-capture.png",
        "cli-trash-restore.png",
        "cli-workflow.png",
        "gui-capture.png",
        "gui-compact.png",
        "gui-dark.png",
        "gui-github.png",
        "gui-overview.png",
        "gui-settings.png",
        "nodepad-demo.gif",
    }


def test_handwritten_docs_and_images_are_outside_generated_index():
    text = README.read_text(encoding="utf-8")
    start, end = text.index("<!-- NODEPAD_INDEX_START -->"), text.index("<!-- NODEPAD_INDEX_END -->")
    generated = text[start:end]
    assert "docs/images" not in generated
    assert "nodepad " not in generated


def test_ci_declared_gates_bootstrap_their_tools():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    web_job = workflow.split("  web-source:", 1)[1].split("  package:", 1)[0]
    package_job = workflow.split("  package:", 1)[1].split("  repository-boot-canary:", 1)[0]

    assert "actions/setup-node@v7" in web_job
    assert "npm ci" in web_job
    assert "npm run check:web" in web_job
    assert 'python -m pip install -e ".[test]"' in package_job


def test_ci_github_actions_use_node_24_generations():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    pins = re.findall(
        r"uses: actions/(checkout|setup-python|setup-node|upload-artifact)@v(\d+)",
        workflow,
    )

    assert {name for name, _major in pins} == {
        "checkout",
        "setup-python",
        "setup-node",
        "upload-artifact",
    }
    assert all(int(major) >= 7 for _name, major in pins)


def test_ci_runs_native_cli_and_canary_gates_on_all_supported_host_families():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    gui_job = workflow.split("  gui:", 1)[1].split("  web-source:", 1)[0]
    canary_job = workflow.split("  repository-boot-canary:", 1)[1].split("  release-gate:", 1)[0]

    for operating_system in ("ubuntu-latest", "macos-latest", "windows-latest"):
        assert operating_system in workflow
    assert 'python: ["3.10", "3.12", "3.14"]' in workflow
    assert 'python -m pytest -m "not gui and not packaging"' in workflow
    assert 'python -m pip install -e ".[web,test]"' in workflow
    assert "python -m pytest -m gui" in workflow
    assert 'python -m pip install -e ".[gui,gui-test,web,test]"' in workflow
    assert "python -m pytest -m packaging" in workflow
    assert "python -m pytest tests/test_packaging.py" not in workflow
    assert "python -m pytest tests/test_gui.py -m gui" not in workflow
    assert "python scripts/generate_screenshots.py" in workflow
    assert "python run.py canary --output canary-artifacts" in workflow
    assert "python scripts/verify_install_idempotence.py" in workflow
    for job in (gui_job, canary_job):
        assert "if: runner.os == 'Linux'" in job
        for package in ("libegl1", "libgl1", "libxkbcommon-x11-0"):
            assert package in job
        assert "if: runner.os == 'Windows'" in job
        assert "QT_QPA_FONTDIR=C:/Windows/Fonts" in job
    assert "permissions:\n  contents: read" in workflow
    assert "needs: [candidate, core-cli, gui, web-source, package, repository-boot-canary]" in workflow


def test_gui_dependent_test_modules_are_partitioned_with_their_dependencies():
    for relative in ("tests/test_canary.py", "tests/test_desktop_layout.py"):
        source = (ROOT / relative).read_text(encoding="utf-8")
        assert "pytestmark = pytest.mark.gui" in source


def test_hosted_ci_is_explicit_and_preserves_release_admission():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    triggers = workflow.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
    assert triggers.strip().splitlines() == [
        "pull_request:",
        "    branches: [main]",
        "    types: [ready_for_review]",
    ]
    assert "group: nodepad-release-qualification" in workflow
    assert "cancel-in-progress: false" in workflow
    candidate = workflow.split("  candidate:\n", 1)[1].split("  core-cli:\n", 1)[0]
    for contract in (
        'test "$GITHUB_EVENT_NAME" = pull_request',
        'test "$PR_ACTION" = ready_for_review',
        'test "$HEAD_REPOSITORY" = "$GITHUB_REPOSITORY"',
        'test "$GITHUB_HEAD_REF" = development',
        'test "$GITHUB_BASE_REF" = main',
        'REVISION: ${{ github.event.pull_request.head.sha }}',
        'BASE: ${{ github.event.pull_request.base.sha }}',
        'test "$(git rev-parse HEAD)" = "$GITHUB_SHA"',
        """test "$(git rev-parse 'HEAD^{tree}')" = "$tree" """.rstrip(),
        'git merge-base --is-ancestor "$BASE" "$REVISION"',
    ):
        assert contract in candidate
    for job in ("core-cli", "gui", "web-source", "package", "repository-boot-canary"):
        job_body = re.split(r"\n  [\w-]+:\n", workflow.split(f"  {job}:\n", 1)[1], 1)[0]
        assert "needs: candidate" in job_body
        assert "ref: ${{ needs.candidate.outputs.revision }}" in job_body
    gate = workflow.split("  release-gate:\n", 1)[1]
    for required in ("CANDIDATE", "CORE_CLI", "GUI", "WEB_SOURCE", "PACKAGE", "CANARY"):
        assert 'test "$' + required + '" = success' in gate
    for contract in (
        'test "$(git rev-parse HEAD)" = "$REVISION"',
        """test "$(git rev-parse 'HEAD^{tree}')" = "$TREE" """.rstrip(),
        'test "$(git ls-remote --heads origin refs/heads/development | cut -f1)" = "$REVISION"',
        'test "$(git ls-remote --heads origin refs/heads/main | cut -f1)" = "$BASE"',
    ):
        assert contract in gate
