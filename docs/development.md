# Development and testing

NodePad keeps one application layer and three presentation adapters so filesystem,
catalog, metadata, configuration, trash, and promotion behavior stays consistent in the CLI,
desktop app, and browser workbench.

## Source map

```text
src/nodepad/
├── application.py       shared use cases and optimistic editing
├── core.py              path-safe filesystem repository and recoverable trash
├── configuration.py     validated user customization and backups
├── metadata.py          structured artifact metadata
├── projections.py       narrowly owned Markdown catalogs
├── promotion.py         reviewed Git tree, publication intent, and recovery
├── destination_catalog.py  destination-scoped index rendering
├── external_process.py  cross-platform executable resolution
├── models.py            shared domain records
├── cli.py               argparse adapter
├── gui.py               Qt launcher and root selection
├── qt_dialogs.py        capture and settings dialogs
├── qt_workbench.py      native desktop workbench
├── web.py               loopback HTTP adapter
└── web_assets/          maintained HTML, CSS, and JavaScript modules
```

Comments should explain ownership, safety boundaries, concurrency, or non-obvious behavior. Frontend
assets are maintained source and are never hand-minified.

## Product guarantees

- Markdown and plain-text artifact files are canonical.
- Optional metadata cannot replace or make source files unreadable.
- Managed paths remain inside the selected root and do not traverse symlinks.
- Catalog refresh changes only declared marker blocks.
- A trash backup is written and checksum-verified before live removal.
- Restore never overwrites and retains recovery data until content and catalogs are safe.
- Configuration changes validate, back up, and replace the file atomically.
- GitHub submission requires an exact staged tree, bound base revision, diff, and explicit confirmation.
- The publication intent is persisted before a push; recovery reconciles the same commit and draft PR.
- Local catalogs and destination catalogs are derived from different file scopes.
- CLI, Qt, and web adapters call shared services instead of duplicating publication decisions.
- The recovery UI displays the saved plan, not the mutable destination selector.

## Browser standards

The maintained browser source follows public guidance from
[GitHub Primer](https://primer.style/product/ui-patterns/guidelines/),
[Carbon](https://carbondesignsystem.com/components/UI-shell-left-panel/usage/),
[WAI-ARIA Authoring Practices](https://www.w3.org/WAI/ARIA/apg/), and
[WCAG 2.2](https://www.w3.org/TR/WCAG22/).

Prettier owns formatting and ESLint owns JavaScript lint. Mode names and field schemas come from the
server response; JavaScript does not maintain a second mode-to-kind table.

## Browser layout verification

The optional browser smoke script exercises the real loopback app at 1440px and 1040px
for the editor and at 1440px, 1040px, and 680px for publication. It checks full-width editing,
focus, sidebar, filters, saving, settings, long destination identifiers, panel geometry,
light/dark themes, increased interface scale, and saved-plan recovery across destinations.
The publication UI cases simulate API responses; they do not create real GitHub PRs.
The Linux web qualification job installs Playwright for verification only and uses the runner's
existing Chrome or Chromium executable. It does not add automation dependencies to the app.

To run the check manually, use a separate verification environment with the web extra
and Playwright installed, and an existing Chromium or Chrome binary:

```console
python scripts/verify_browser_layout.py --browser /path/to/chrome
```

## Full local preflight

```console
python run.py test
npm ci
npm run check:web
python run.py canary --output build/canary-artifacts
python run.py install
QT_QPA_PLATFORM=offscreen PYTHONPATH=src python scripts/generate_screenshots.py
git diff --check
```

Run setup a second time and require `dependency installation skipped`. Tests, screenshots,
package inspection, and canaries must use disposable synthetic workspaces. The CLI canary
also exercises a real local Git push followed by a simulated PR creation failure and recovery
from a new process. The boot qualification verifies explicit uninstallation of the disposable
runner environment. Run the browser smoke script separately as described above.

## Branch and release policy

The only long-lived branches are `development` and `main`.

- `development` is the integration workspace. Commit and push coherent changes freely.
  Run relevant local tests while developing. A push does not start the hosted matrix.
- `main` contains released, qualified code. Do not develop directly on it or merge
  an unqualified development revision. Use a reviewed release PR from development.
- Temporary publishing or experiment branches are not release branches. Never merge
  synthetic test notes into main. Retire temporary branches after their evidence and
  any unique work are accounted for.

### Qualify a release batch

When a batch is ready for main, run the applicable local preflight, inspect the
complete release diff, choose the release version, and stop changing development
while it is being qualified. Ensure main is an ancestor of the candidate.

Open a draft release PR from `development` to `main`. Mark it **Ready for review**
to start qualification, or run this command with the release PR number:

```console
gh pr ready <pr-number>
```

This is the single explicitly requested full qualification run. Do not start a
second run just because a job is queued. Retry failed jobs only when the revision is
unchanged and the failure was transient. For a code correction, commit the repair,
convert the PR to a draft, and mark it ready again to qualify the new batch.
No required checks may be skipped.

The workflow binds the PR head to the current development commit and the PR base
to the current main commit. It verifies that GitHub's test merge has the same tree
as the PR head, then runs the matrix against the exact head commit. The Release
gate verifies every required job, the tree, and that neither branch moved. A
cancelled, skipped, failed, or stale run does not qualify a release.

Record the passing run URL, exact candidate commit, tree, main base and version
in the PR. Review the diff and verify
that the PR head and main base still match the qualification. If either changed,
qualify again. Merge without changing the qualified tree, then verify the merged
main tree matches the reviewed tree. Fast-forward development to main before
starting the next batch. Promotion does not repeat the already qualified matrix.

Keep main protected and require the **Release gate** check for the exact candidate
revision, plus an up-to-date PR. Repository branch protection is an owner-managed
setting, independent of this workflow. Never bypass protection or treat the
absence of a workflow run as a passing check.

## Continuous integration

The manually requested release qualification runs:

- core, CLI, web, documentation, and safety tests on Linux, macOS, and Windows with Python 3.10,
  3.12, and 3.14;
- Qt tests offscreen on all three operating-system families;
- Prettier and ESLint after a clean npm install;
- wheel and source-distribution inspection with base and optional dependency checks;
- a repository-boot canary on all three operating-system families;
- one final release gate that requires every matrix and artifact job to succeed.

The canary derives its CLI inventory from the live recursive `argparse` tree, exercises
every public command leaf, tests empty-workspace health and destructive confirmation, verifies
fake-tool containment, and uploads sanitized runtime reports.

## Manual interface checks

Automated source, API, and offscreen Qt tests do not establish visual quality on a real display.
Before a release makes display-specific claims, manually test capture, edit, search, move, trash,
restore, settings, preview, maintenance, file opening, and folder opening on real Linux, macOS, and
Windows systems. Record the revision, environment, result, and screenshots.

## Screenshots and demonstrations

User-facing images in `docs/images/` should show the current release candidate. The
existing generator at `scripts/generate_screenshots.py` produces nine named PNG files from
a synthetic workspace, including terminal examples. It is useful for repeatable reference
images, but offscreen renders are not substitutes for native display acceptance.

Before refreshing media, verify the exact development revision on the target display.
Keep the current image filenames where they still represent the same feature and update
their alt text and nearby explanations to match the actual interface.

| Image | Required content |
| --- | --- |
| `gui-overview.png` | Current icon toolbar, All files view, artifact tree and Markdown preview |
| `gui-compact.png` | Compact desktop layout with legible controls and sidebar |
| `gui-dark.png` | Dark cold start with correct icon contrast and editor styling |
| `gui-capture.png` | Current structured capture dialog |
| `gui-settings.png` | Current settings tabs, including Workspace |
| `gui-github.png` | Destination, selected files and a meaningful exact preview |
| `cli-capture.png`, `cli-workflow.png`, `cli-trash-restore.png` | Current CLI output using synthetic files |

Add browser captures when demonstrating behavior specific to the web workbench, including
the full-width editor, compact publication confirmation, and saved-plan recovery. If
adding or retiring linked images, update the explicit image inventory in
`tests/test_documentation.py` and verify relative links and alt text. Do not insert
handwritten media into the generated README index.

Record a short demonstration with a disposable workspace and disposable GitHub
repositories. Show capture in one workspace, sending notes from two categories, the
combined README and note preview, the resulting draft PR, and the generated links.
Demonstrate a second saved destination and optionally the browser's saved-publication
view. A failed publication should be reproduced through the controlled canary or a
disposable test, not by breaking a real account's authentication. Do not record
credentials, private repositories, personal notes, or unrelated local paths.

Store a video link in the README once a stable, approved URL is available. Keep the
README as an overview, not a transcript. Record the source revision, host, interface,
and verification result for media. Synthetic screenshots and manually verified
screenshots must not be described as equivalent evidence.

## Contribution workflow

For a behavior change, add a regression test that fails on the previous implementation, keep a
nearby valid case passing, make the smallest focused repair, and run the relevant tests locally.
Batch hosted verification at release qualification, not on each development commit. Report any
platform or interface surface that was not executed.
