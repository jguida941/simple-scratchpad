# NodePad

[![Release qualification](https://github.com/jguida941/NodePad/actions/workflows/ci.yml/badge.svg?branch=development&event=pull_request)](https://github.com/jguida941/NodePad/actions/workflows/ci.yml?query=branch%3Adevelopment+event%3Apull_request)

NodePad is a local-first document hub for organizing and publishing documents across multiple GitHub repositories.
Keep notes, tasks, code snippets, and research in one workspace, then send selected
documents to a saved repository without opening or switching between project checkouts.

Choose a repository, branch, and folder once. NodePad can publish your files, preserve
their categories, and update the destination README or a separate Markdown index in the
same draft pull request. Review the exact changes before publishing; your original files
stay local and the destination branch is not changed by publication.

Use the desktop app, local browser interface, or command line. Your notes are ordinary
Markdown and plain-text files that remain readable without NodePad.

![NodePad demo showing a note capture, the reviewed README and note changes, and the resulting GitHub draft pull request](docs/images/nodepad-demo.gif)

[See the demo pull request on GitHub](https://github.com/jguida941/nodepad-demo-documents/pull/1)

## How it works

Suppose you work on several repositories. Instead of opening each project whenever
you have an idea, capture it in NodePad and choose where it belongs.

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
git clone https://github.com/jguida941/NodePad.git
cd NodePad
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

NodePad generates the links below from the artifacts in this repository.

<!-- NODEPAD_INDEX_START -->

_No notes captured yet._

<!-- NODEPAD_INDEX_END -->
