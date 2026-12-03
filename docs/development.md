# Development and testing

Simple Scratchpad keeps one application layer and three presentation adapters so filesystem,
catalog, metadata, configuration, trash, and promotion behavior stays consistent in the CLI,
desktop app, and browser workbench.

## Source map

```text
src/simple_scratchpad/
├── application.py       shared use cases and optimistic editing
├── core.py              path-safe filesystem repository and recoverable trash
├── configuration.py     validated user customization and backups
├── metadata.py          structured artifact metadata
├── projections.py       narrowly owned Markdown catalogs
├── promotion.py         exact-diff GitHub draft-PR workflow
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
- GitHub submission requires an exact preview and explicit confirmation.
- CLI, Qt, and web adapters call the shared application instead of duplicating these decisions.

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
using a disposable workspace. It verifies the full-width editor, focus, workspace name,
local status, file filters, save, and destination settings. The Linux web CI job installs
Playwright for verification only and uses the runner's existing Chrome or Chromium executable.
It does not add browser automation dependencies to the Scratchpad application environment.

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
package inspection, and canaries must use disposable synthetic workspaces.

## Continuous integration

GitHub Actions runs:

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

## Contribution workflow

For a behavior change, add a regression test that fails on the previous implementation, keep a
nearby valid case passing, make the smallest focused repair, and run the relevant tests plus the full
preflight before release. Report any platform or interface surface that was not executed.
