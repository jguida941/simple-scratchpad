# Simple Scratchpad

[![CI](https://github.com/jguida941/simple-scratchpad/actions/workflows/ci.yml/badge.svg)](https://github.com/jguida941/simple-scratchpad/actions/workflows/ci.yml)

Keep notes, tasks, code snippets, and research for all your projects in one place.
Simple Scratchpad lets you capture and search your work, automatically build linked
Markdown indexes, and publish selected notes to different GitHub repositories through
reviewed draft pull requests.

Use the desktop app, local browser interface, or command line. Your notes are ordinary
Markdown and plain-text files that remain readable without Scratchpad.

![Simple Scratchpad desktop workbench showing a searchable collection and Markdown preview](docs/images/gui-overview.png)

## How it works

Suppose you work on several repositories. Instead of opening each project whenever
you have an idea, capture it in Scratchpad and choose where it belongs.

- **Capture and organize**: keep project notes, tasks, snippets, and research in a
  searchable workspace.
- **Build indexes**: maintain an `INDEX.md`, filtered catalogs, or an index inside
  an existing README without changing its handwritten content.
- **Publish to GitHub**: select a saved repository, branch, and folder, review the
  changes, then create a draft pull request. Your original notes stay in place.

[Catalogs and README indexes](docs/catalogs.md) · [GitHub publishing](docs/github-promotions.md)

Indexes can be generated locally or updated in a destination repository as part of the
reviewed pull request. Destination settings can preserve note categories and group the
generated index by category.

## Install and start

Requires Python 3.10 through 3.14 on macOS, Windows, or Linux.

```sh
git clone https://github.com/jguida941/simple-scratchpad.git
cd simple-scratchpad
python run.py
```

The bootstrap sets up a local virtual environment and opens the desktop app. To inspect or
remove installed dependencies, use `python run.py status` or `python run.py uninstall`
(add `--yes` after reviewing the removal preview). See the installation guide for options.

| Interface | Launch |
| --- | --- |
| Desktop | `python run.py` |
| Local browser | `python run.py web` |
| Terminal | `python run.py cli add` |

[Installation and workspace setup](docs/installation.md) · [Usage guide](docs/usage.md)

## Documentation

- [Usage guide](docs/usage.md): capture, search, edit, organize, attach files, and recover notes.
- [CLI reference](docs/cli.md): commands, scripting, and automation.
- [Configuration](docs/configuration.md): workspace presets, templates, modes, and destinations.
- [Catalogs and indexes](docs/catalogs.md): generated Markdown indexes, filters, and README ownership.
- [GitHub publishing](docs/github-promotions.md): destination setup, exact previews, and draft PRs.
- [Troubleshooting](docs/troubleshooting.md): diagnostics and recovery.
- [Development](docs/development.md): architecture, safety guarantees, tests, and CI.

## Live artifact index

Scratchpad generates the links below from the artifacts in this repository.

<!-- SCRATCHPAD_INDEX_START -->

_No notes captured yet._

<!-- SCRATCHPAD_INDEX_END -->
