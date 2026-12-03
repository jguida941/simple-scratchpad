# Simple Scratchpad

[![CI](https://github.com/jguida941/simple-scratchpad/actions/workflows/ci.yml/badge.svg)](https://github.com/jguida941/simple-scratchpad/actions/workflows/ci.yml)

Simple Scratchpad is a central workspace for notes, tasks, code snippets, and research across
multiple projects and GitHub repositories. Capture everything in one place, organize it into
searchable collections, and send selected material to the repositories where it belongs through
reviewed draft pull requests.

Automatically maintain Markdown indexes for your workspace, including a complete index, filtered
project catalogs, or a live index in an existing README without overwriting its handwritten
content.

Use the native desktop app, local browser interface, or command line. All three work with the same
workspace, and your notes remain ordinary Markdown or plain-text files.

> One workspace. Multiple projects. Your files stay yours.

![Simple Scratchpad desktop workbench showing a searchable collection and Markdown preview](docs/images/gui-overview.png)

## Why it is useful

- **Your files remain useful without the app.** Markdown and plain text are canonical.
- **One hub for multiple repositories.** Save GitHub destinations, select notes from your central
  workspace, and publish them without moving your original files or switching projects.
- **Automatically organize your workspace.** Maintain a complete `INDEX.md`, filtered catalogs,
  and an optional generated section in an existing README at the same time.
- **Editing stays in the interface you chose.** Create, edit, search, move, trash, restore, and
  configure from the CLI, desktop app, or browser workbench.
- **Different work gets different structure.** Notes, tasks, code snippets, and research add useful
  metadata without hiding the readable source file.
- **Publishing is reviewed.** A GitHub promotion prepares an exact diff and requires a separate
  confirmation before it creates a draft pull request; the Scratchpad source stays in place.

## How it works

1. **Capture** notes, tasks, snippets, and research from any interface.
2. **Organize** by folder, mode, tags, and status; search your collection and generate linked Markdown
   catalogs.
3. **Publish** selected files to a saved GitHub repository and folder, review the proposed changes,
   and confirm a draft pull request.

Catalogs describe the selected local workspace. Publishing copies selected files to the destination;
it does not yet regenerate that repository's README or catalog. You can also run Scratchpad inside
a project checkout to maintain its own local index.

## Quick start

Python 3.10 through 3.14 is required. The bootstrap creates and reuses a local `.venv`; it never installs
globally.

```console
git clone https://github.com/jguida941/simple-scratchpad.git
cd simple-scratchpad
python run.py
```

That launches the desktop app. Other front doors use the same workspace:

```console
python run.py web
python run.py cli init --preset personal
python run.py cli add --kind note --category ideas --title "Capture latency" --stdin
```

For a CLI-only environment:

```console
python run.py install --cli-only
```

See [Installation](docs/installation.md) for editable installs, optional dependency boundaries,
root selection, and clean-environment setup.

## Choose an interface

| Interface | Launch | Best for |
|---|---|---|
| Desktop | `python run.py` | Native browsing, Markdown preview, structured forms, and file actions |
| Local web | `python run.py web` | A responsive workbench in a browser on this device |
| CLI | `python run.py cli …` | Fast capture, pipes, scripts, and repeatable maintenance |

The local web server binds to loopback and uses a per-process mutation token. It is not a hosted
service. Existing files can also be edited directly in any text editor; external changes are
detected before an in-app save can overwrite them.

## What you can keep

| Mode | Portable source | Added structure |
|---|---|---|
| Notes | Markdown or plain text | Categories, tags, status, course, destination hint |
| Tasks | Markdown or plain text | Priority, due date, status |
| Code | Markdown or plain text | Language, source, related path |
| Research | Markdown or plain text | Question, sources, related project |

Modes, categories, templates, appearance, shortcuts, saved views, catalog projections, and GitHub
destinations belong in one user-owned [`scratchpad.toml`](docs/configuration.md). The desktop app
provides guided settings plus an advanced TOML editor; the CLI provides validated `config` commands;
the web workbench validates and backs up configuration changes.

## Documentation

- [Install and launch](docs/installation.md)
- [Use the desktop, web, and CLI interfaces](docs/usage.md)
- [Complete CLI reference](docs/cli.md)
- [Customize `scratchpad.toml`](docs/configuration.md)
- [Build one or many Markdown catalogs](docs/catalogs.md)
- [Prepare reviewed GitHub draft pull requests](docs/github-promotions.md)
- [Troubleshoot and recover](docs/troubleshooting.md)
- [Architecture, tests, CI, and release evidence](docs/development.md)

## Data and safety model

Source artifacts live in ordinary workspace directories. Structured metadata, attachments,
configuration backups, recoverable trash, and promotion bundles live under `.scratchpad/`.
Scratchpad never follows a managed path outside the selected root, never overwrites a move or
restore target, and never expires trash automatically.

Catalog files have narrowly owned marker blocks. Every byte outside a block belongs to you and is
preserved during create, edit, move, trash, restore, and reindex. Read [Catalogs and projections](docs/catalogs.md)
before placing a catalog in an existing README.

## Development

The normal local gates are:

```console
python run.py test
npm ci
npm run check:web
python run.py canary --output build/canary-artifacts
git diff --check
```

CI configuration alone does not show that every platform passed. Release results identify the exact
revision and environments that were executed; see [Development and testing](docs/development.md).

## Live artifact index

The links below are generated from the artifacts in this repository. Everything outside the two
markers, including this guide, remains handwritten.

<!-- SCRATCHPAD_INDEX_START -->

_No notes captured yet._

<!-- SCRATCHPAD_INDEX_END -->
