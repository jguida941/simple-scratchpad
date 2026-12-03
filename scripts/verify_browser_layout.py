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
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
import uvicorn

from nodepad.application import NodePadApplication
from nodepad.models import ArtifactDraft, ArtifactKind, GitHubDestination
from nodepad.web import create_web_app


def chromium_path() -> str:
    for program in ("google-chrome", "chromium", "chromium-browser", "google-chrome-stable"):
        if path := shutil.which(program):
            return path
    raise RuntimeError("Install Chromium or Chrome, or supply --browser.")


def assert_publication_geometry(page) -> None:
    """Long identifiers may wrap or scroll inside a control, not cross pane boundaries."""
    geometry = page.locator(".promotion-layout").evaluate(
        """layout => {
            const setup = Array.from(layout.querySelectorAll('.promotion-setup')).find(
                element => element.getClientRects().length
            );
            const review = layout.querySelector('.promotion-review');
            const bounds = element => {
                const box = element.getBoundingClientRect();
                return {left: box.left, right: box.right, top: box.top, bottom: box.bottom};
            };
            const escaped = [];
            for (const pane of [setup, review]) {
                const parent = bounds(pane);
                for (const element of pane.querySelectorAll(
                    'select, .field-group, .region-heading, #promotionState, ' +
                    '#promotionIdentity, #promotionDestinationDetails, #promotionSavedDetails, ' +
                    '#promotionSavedFiles, textarea, button'
                )) {
                    if (!element.getClientRects().length) continue;
                    const child = bounds(element);
                    if (child.left < parent.left - 2 || child.right > parent.right + 2) {
                        escaped.push(element.id || element.className);
                    }
                }
            }
            return {
                setup: bounds(setup), review: bounds(review), escaped,
                heading: bounds(document.getElementById('promotionReviewTitle')),
                state: bounds(document.getElementById('promotionState')),
                overflow: layout.scrollWidth - layout.clientWidth,
                pageOverflow: document.getElementById('promotionView').scrollWidth -
                    document.getElementById('promotionView').clientWidth
            };
        }"""
    )
    assert not geometry["escaped"], geometry
    assert geometry["heading"]["bottom"] <= geometry["state"]["top"] + 2, geometry
    assert geometry["overflow"] <= 2 and geometry["pageOverflow"] <= 2, geometry
    assert (
        geometry["setup"]["right"] <= geometry["review"]["left"] + 2
        or geometry["setup"]["bottom"] <= geometry["review"]["top"] + 2
    ), geometry


def verify_publication_layout(page, application, note, output: Path) -> None:
    """Use deterministic publication responses, with no GitHub requests or remote writes."""
    destination_name = "layout-" + "long-destination-" * 5
    repository = "example/" + "long-repository-" * 5 + "fixture"
    branch = "release/" + "long-branch-" * 8 + "fixture"
    application.config.add_destination(GitHubDestination(
        destination_name, repository, "docs/notes", branch,
        catalog_path="README.md", catalog_marker="nodepad",
        catalog_preserve_categories=True,
    ))
    identity = "20261203T142250Z-5cc24f2ab0"
    prepared_id = "20261203T142251Z-5cc24f2ab1"
    pending = {
        "id": identity, "destination": destination_name, "repository": repository,
        "state": "pushed", "base_branch": branch, "branch": "nodepad/" + identity,
        "commit": "316ac832903d86c0b6cb7663a2ca497734167c16",
        "recoverable": True, "url": None,
        "directory": "docs/notes", "catalog_path": "README.md",
        "preserve_categories": True,
        "files": [{"source": note.path.as_posix(), "target": f"docs/notes/{note.path.as_posix()}"}],
    }
    diff = "diff --git a/README.md b/README.md\n+" + "x" * 240 + "\n"
    submitted = []
    prepared = []

    def handle(route):
        path = urlsplit(route.request.url).path
        method = route.request.method
        if path == "/api/v1/promotions" and method == "GET":
            route.fulfill(json=[] if submitted else [pending])
        elif path == "/api/v1/promotions" and method == "POST":
            prepared.append(route.request.post_data_json)
            route.fulfill(status=201, json={"id": prepared_id, "state": "prepared"})
        elif path == f"/api/v1/promotions/{prepared_id}/preview" and method == "GET":
            route.fulfill(status=200, content_type="text/plain", body=diff)
        elif path == f"/api/v1/promotions/{identity}/review" and method == "GET":
            route.fulfill(json={**pending, "preview": diff})
        elif path == f"/api/v1/promotions/{identity}/submit" and method == "POST":
            submitted.append(route.request.post_data_json)
            route.fulfill(json={
                **pending, "state": "submitted", "recoverable": False,
                "url": f"https://github.com/{repository}/pull/1",
            })
        else:
            route.fulfill(status=400, json={"error": "Unexpected publication request"})

    page.route("**/api/v1/promotions**", handle)
    for theme, scale in (("light", 1), ("dark", 1.5)):
        application.config.set("appearance.theme", f'"{theme}"')
        application.config.set("appearance.interface_scale", str(scale))
        page.set_viewport_size({"width": 1440, "height": 900})
        page.reload()
        page.locator('#modeNavigation [data-mode="promotions"]').click()
        destination = page.locator("#promotionDestination")
        expect(destination.locator("option")).to_have_count(2)
        destination.select_option(destination_name)
        expect(page.locator("#promotionDestinationDetails")).to_contain_text(repository)
        expect(page.locator("#promotionRecoveryPlan option")).to_have_count(1)
        page.locator("#refreshButton").click()
        expect(page.locator("#toast")).to_contain_text("Workspace refreshed")
        expect(destination).to_have_value(destination_name)
        expect(page.locator("#promotionDestinationDetails")).to_contain_text(repository)
        page.locator(f'[data-promotion-path="{note.path.as_posix()}"]').check()
        page.locator("#preparePromotionButton").click()
        expect(page.locator("#promotionPreview")).to_have_value(diff)
        submit = page.locator("#submitPromotionButton")
        expect(submit).to_be_enabled()
        assert_publication_geometry(page)

        submit.click()
        dialog = page.locator("#confirmDialog")
        confirm = page.locator("#confirmDialogButton")
        cancel = dialog.locator('[value="cancel"]')
        expect(dialog).to_be_visible()
        expect(confirm).to_have_class("button button-primary")
        expect(cancel).to_be_focused()
        assert dialog.bounding_box()["width"] <= 514
        assert confirm.bounding_box()["height"] <= 50
        page.screenshot(path=str(output / f"publication-confirm-{theme}.png"))
        cancel.click()
        expect(dialog).not_to_be_visible()
        assert not submitted

        # Deliberately leave A selected while reopening a previously saved B plan.
        destination.select_option("example-project")
        expect(page.locator("#promotionDestinationDetails")).to_contain_text("example/project")
        expect(page.locator("#promotionPreview")).to_have_value("")
        page.locator("#recoverPromotionButton").click()
        expect(page.locator("#promotionForm")).not_to_be_visible()
        expect(page.locator("#promotionSavedSetup")).to_be_visible()
        expect(page.locator("#promotionSavedName")).to_have_text(destination_name)
        expect(page.locator("#promotionSavedDetails")).to_contain_text(repository)
        expect(page.locator("#promotionSavedDetails")).to_contain_text(branch)
        expect(page.locator("#promotionSavedFiles")).to_contain_text(pending["files"][0]["target"])
        expect(page.locator("#promotionSavedFiles")).to_contain_text("README.md")
        page.locator("#newPromotionButton").click()
        expect(destination).to_be_visible()
        expect(destination).to_have_value("example-project")
        expect(submit).to_be_disabled()
        page.locator("#recoverPromotionButton").click()
        expect(page.locator("#promotionSavedName")).to_have_text(destination_name)
        expect(page.locator("#promotionIdentity")).to_contain_text(pending["commit"])
        expect(page.locator("#promotionPreview")).to_have_value(diff)
        expect(submit).to_have_text("Resume draft PR…")
        for width, height in ((1440, 900), (1040, 680), (680, 800)):
            page.set_viewport_size({"width": width, "height": height})
            # The sidebar collapses automatically only on initial load. Use the
            # same public toggle as the user when entering the compact layout.
            if width <= 900 and page.locator(".workbench").get_attribute(
                "data-library-collapsed"
            ) != "true":
                page.locator("#libraryToggleButton").click()
                expect(page.locator(".workbench")).to_have_attribute(
                    "data-library-collapsed", "true"
                )
            assert_publication_geometry(page)
            page.screenshot(path=str(output / f"publication-recovery-{theme}-{width}.png"))
        page.set_viewport_size({"width": 1440, "height": 900})
        submit.click()
        expect(dialog).to_be_visible()
        expect(confirm).to_have_class("button button-primary")
        expect(page.locator("#confirmDialogMessage")).to_contain_text(pending["commit"])
        expect(page.locator("#confirmDialogMessage")).to_contain_text(repository)
        expect(page.locator("#confirmDialogMessage")).not_to_contain_text("example/project")
        page.keyboard.press("Escape")
        expect(dialog).not_to_be_visible()
        assert not submitted
        assert prepared[-1]["destination"] == destination_name

    submit.click()
    expect(dialog).to_be_visible()
    confirm.click()
    expect(page.locator("#promotionState")).to_have_text("Draft pull request confirmed")
    expect(page.locator("#promotionIdentity a")).to_have_attribute(
        "href", f"https://github.com/{repository}/pull/1"
    )
    assert submitted == [{"confirm": True}]
    expect(page.locator("#promotionRecovery")).not_to_be_visible()
    expect(page.locator("#promotionSavedName")).to_have_text(destination_name)
    expect(submit).to_be_disabled()
    page.locator("#newPromotionButton").click()
    expect(page.locator("#promotionForm")).to_be_visible()
    expect(destination).to_have_value("example-project")
    print("Publication layout: long identifiers, responsive panes, recovery and confirmation verified.")


def run(browser_path: str, output: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="nodepad-browser-") as temporary:
        root = Path(temporary) / ("long-workspace-name-" * 5)
        root.mkdir()
        application = NodePadApplication(root)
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
                    page.keyboard.press("Escape")
                    expect(page.locator("#settingsDialog")).not_to_be_visible()
                    verify_publication_layout(page, application, note, output)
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
