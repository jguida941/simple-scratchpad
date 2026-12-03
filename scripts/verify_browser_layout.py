#!/usr/bin/env python3
"""Exercise the real loopback workbench with an already installed Chromium browser.

Playwright is a verification-only dependency. This script does not install
a browser, access GitHub, or read a user's workspace.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import socket
import tempfile
from threading import Thread
import time

from playwright.sync_api import expect, sync_playwright
import uvicorn

from simple_scratchpad.application import ScratchpadApplication
from simple_scratchpad.models import ArtifactDraft, ArtifactKind, GitHubDestination
from simple_scratchpad.web import create_web_app


def chromium_path() -> str:
    for program in ("google-chrome", "chromium", "chromium-browser", "google-chrome-stable"):
        if path := shutil.which(program):
            return path
    raise RuntimeError("Install Chromium or Chrome, or supply --browser.")


def run(browser_path: str, output: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="scratchpad-browser-") as temporary:
        root = Path(temporary) / ("long-workspace-name-" * 5)
        root.mkdir()
        application = ScratchpadApplication(root)
        application.initialize("Browser verification", preset="personal")
        note = application.create(ArtifactDraft("ideas", "Browser note", "Editable content"))
        application.create(ArtifactDraft("tasks", "Browser task", "Task", kind=ArtifactKind.TASK))
        application.create(ArtifactDraft("code", "Browser snippet", "Code", kind=ArtifactKind.SNIPPET))
        application.create(ArtifactDraft("research", "Browser research", "Research", kind=ArtifactKind.RESEARCH))
        application.config.add_destination(GitHubDestination(
            "example-project", "example/project", "docs/notes", "main",
            catalog_path="README.md", catalog_marker="legacy-readme",
            catalog_preserve_categories=True,
        ))
        application.config.set("appearance.theme", '"dark"')

        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            create_web_app(root), host="127.0.0.1", port=port, log_level="warning",
        ))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("The synthetic loopback server did not start")

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=browser_path, headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.set_default_timeout(10_000)
                    errors: list[str] = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(f"http://127.0.0.1:{port}")
                    all_files = page.locator('#modeNavigation [data-mode="all"]')
                    expect(all_files).to_have_text("All files")
                    expect(all_files).to_have_attribute("title", "Show notes, tasks, code snippets, and research together.")
                    all_files.click()
                    expect(page.locator("#artifactList .artifact-item")).to_have_count(4)
                    expect(page.locator("#resultSummary")).to_have_text("4 files")
                    page.locator('#modeNavigation [data-mode="notes"]').click()
                    expect(page.locator("#artifactList .artifact-item")).to_have_count(1)
                    page.locator(f'#artifactList [data-path="{note.path.as_posix()}"]').click()

                    editor = page.locator("#contentEditor")
                    expect(editor).to_be_enabled()
                    for width, height in ((1440, 900), (1040, 680)):
                        page.set_viewport_size({"width": width, "height": height})
                        library = page.locator("#libraryPane").bounding_box()
                        status = page.locator("#connectionStatus").bounding_box()
                        name = page.locator("#workspaceName")
                        expect(name).to_have_attribute("title", root.name)
                        assert library is not None and status is not None
                        assert status["x"] + status["width"] <= library["x"] + library["width"] + 1
                        assert name.evaluate("(node) => node.scrollWidth > node.clientWidth")
                        panel = page.locator("#writePanel").bounding_box()
                        box = editor.bounding_box()
                        assert panel is not None and box is not None
                        assert abs(panel["width"] - box["width"]) <= 2, (panel, box)
                        assert abs(panel["x"] - box["x"]) <= 2, (panel, box)
                        for x in (box["x"] + 12, box["x"] + box["width"] - 24):
                            page.mouse.click(x, box["y"] + 30)
                            expect(editor).to_be_focused()
                        assert editor.evaluate("(node) => getComputedStyle(node).outlineStyle") == "none"
                        assert page.locator(".editor-stage").evaluate(
                            "(node) => getComputedStyle(node).borderColor === "
                            "getComputedStyle(node).getPropertyValue('--focus').trim()"
                        ) or page.locator(".editor-stage").evaluate(
                            "(node) => getComputedStyle(node).boxShadow !== 'none'"
                        )
                    before = application.artifact(note.path).content
                    editor.fill(before + "\nBrowser verification line.\n")
                    page.locator("#saveButton").click()
                    expect(page.locator("#saveState")).to_have_text("Saved")
                    assert "Browser verification line." in application.artifact(note.path).content
                    page.screenshot(path=str(output / "editor.png"))

                    page.locator("#settingsButton").click()
                    page.locator("#workspaceSettingsTab").click()
                    expect(page.locator("#settingsDefaultMode")).to_be_visible()
                    expect(page.locator("#settingsDefaultMode")).to_have_value("notes")
                    page.locator("#githubSettingsTab").click()
                    row = page.locator("#settingsDestinations .destination-row")
                    expect(row).to_have_count(1)
                    assert row.evaluate("(node) => node.scrollWidth <= node.clientWidth + 1")
                    expect(row.locator('[data-setting-field="catalog_preserve_categories"]')).to_have_value("yes")
                    page.screenshot(path=str(output / "settings.png"))
                    assert not errors, errors
                    print(f"Browser {browser.version}: editor width, keyboard focus, sidebar, filters, save and settings verified.")
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            listener.close()
            if thread.is_alive():
                raise RuntimeError("The synthetic loopback server did not stop")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", help="Path to an installed Chromium or Chrome executable")
    parser.add_argument("--output", default="build/browser-smoke")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    run(args.browser or chromium_path(), output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
