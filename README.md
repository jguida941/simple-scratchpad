# Simple Scratchpad

[![CI](https://github.com/jguida941/simple-scratchpad/actions/workflows/ci.yml/badge.svg)](https://github.com/jguida941/simple-scratchpad/actions/workflows/ci.yml)

Simple Scratchpad is a local workspace for managing notes, tasks, code snippets, and
research across multiple projects. Capture and search everything in one place, generate
Markdown indexes, and publish selected files to different GitHub repositories.

Each saved destination can maintain its own README or catalog, with separate sections
for your note categories. Review the combined changes in a draft pull request before
they reach the destination branch.

Use the desktop app, local browser interface, or command line. Your notes are ordinary
Markdown and plain-text files that remain readable without Scratchpad.

![Simple Scratchpad desktop workbench showing a searchable collection and Markdown preview](docs/images/gui-overview.png)

## How it works

Suppose you work on several repositories. Instead of opening each project whenever
you have an idea, capture it in Scratchpad and choose where it belongs.

- **Capture and organize**: keep project notes, tasks, snippets, and research in a
  searchable workspace.
- **Build indexes**: maintain a local `INDEX.md`, filtered catalogs, or a generated
  section inside an existing README.
- **Publish to GitHub**: select a saved destination, optionally update its index,
  and create a reviewed draft PR. Your original notes stay in place.

[Catalogs and README indexes](docs/catalogs.md) · [GitHub publishing and recovery](docs/github-promotions.md)

## Install and start

Requires Python 3.10 through 3.14 on macOS, Windows, or Linux.

```sh
git clone https://github.com/jguida941/simple-scratchpad.git
cd simple-scratchpad
python run.py
```

The bootstrap creates or reuses a checkout-local virtual environment. Use
`python run.py status` to inspect it and `python run.py uninstall` to preview dependency
removal. See [installation and cleanup](docs/installation.md#inspect-and-reclaim-dependency-storage).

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
- [GitHub publishing](docs/github-promotions.md): destination setup, category indexes, and recovery.
- [Troubleshooting](docs/troubleshooting.md): diagnostics and recovery.
- [Development](docs/development.md): architecture, safety guarantees, tests, and CI.

## Live artifact index

Scratchpad generates the links below from the artifacts in this repository.

<!-- SCRATCHPAD_INDEX_START -->

_No notes captured yet._

<!-- SCRATCHPAD_INDEX_END -->
