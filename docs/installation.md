# Installation and launch

NodePad supports Python 3.10 through 3.14 on macOS, Windows, and Linux. The base CLI has
no third-party runtime dependency. Qt and local-web dependencies are optional extras.

## Repository bootstrap

Use `python3` instead of `python` below if that is the command for your installed Python.
From a checkout:

```console
python run.py
```

`run.py` creates `.venv/`, installs only the desktop dependencies needed by this launch, and opens
the desktop interface. It never installs globally and never evaluates a shell command string.

Choose a different front door with the first argument:

```console
python run.py gui --root /path/to/nodepad
python run.py web --root /path/to/nodepad --port 8765
python run.py cli --root /path/to/nodepad list
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) after starting the web server (adjust the
port if you supplied a different one). Stop the server with Ctrl+C in its terminal.
The web workbench is intended only for use on the same device. It binds to loopback
and rejects non-loopback clients; it is not a hosted or multi-user service.

## Install without launching

Choose one command for the interfaces you need. Installation does not launch the application.

| Command | Requested dependencies |
| --- | --- |
| `python run.py install` | CLI, desktop, and local web |
| `python run.py install --cli-only` | CLI only |
| `python run.py install --gui-only` | CLI and desktop |
| `python run.py install --web-only` | CLI and local web |

All front doors reuse the same checkout-local environment. GUI launch requests Qt, web launch
requests the web dependencies, and CLI launch requests no runtime extras. Previously requested optional dependencies are retained. Switching to an interface whose dependencies
are already installed does not repeat the installation while the environment fingerprint is current.
Use `--refresh` to reconcile dependencies when needed. Successful installs check package
dependencies and record the requested extras, checkout, Python identity, and project metadata.
The bootstrap verifies the interpreter belongs to its local environment and does not inherit
system site-packages. It disables pip's persistent download cache and ignores external pip
configuration, including install-target overrides.

If an environment is unusable or was moved from another checkout, the bootstrap retains it as
a timestamped `.venv.quarantine-*` directory rather than deleting it automatically.

## Inspect and reclaim dependency storage

Close the desktop app and stop any browser server. From the checkout, use a Python
interpreter outside its virtual environment.

```console
python run.py status
python run.py uninstall
```

These commands report recognized environment directories and logical file sizes. Uninstall
without `--yes` is a preview only. After reviewing the list, choose the appropriate removal:

| Command | What it removes |
| --- | --- |
| `python run.py uninstall --yes` | Current `.venv` and recognized quarantined environments |
| `python run.py uninstall --quarantines-only --yes` | Recognized quarantined environments only |

Deletion is permanent and does not move dependencies to the operating system's Trash.
The earlier `clean` command remains an alias. Run `python run.py status` again to check
what remains.

Linked or unidentified environment paths are refused. If your shell has activated the
environment, deactivate it before uninstalling. The command does not remove notes, workspace
configuration, or files outside these environment directories. Do not keep personal files
inside a virtual environment.

After uninstalling, launch only the interface you need or install a selected profile.
Installing a smaller profile into an existing environment does not remove optional packages.
A fresh minimal installation requires uninstalling first.

Every separate checkout has its own environment. Other checkouts, files already in the
operating system's Trash, and previously downloaded packages in shared pip caches are not deleted.
Logical file sizes are not a measurement of actual disk space reclaimed. For an environment previously moved to macOS
Trash, open Trash and use Command-Shift-Period to show hidden files. Remove only the identified
NodePad environment. To inspect the shared cache separately, use `python -m pip cache info`.

## Start fresh after the rename

The canonical package, commands, configuration file, managed state directory, and
catalog markers now use the NodePad name. Previous development workspaces are not
migrated automatically. Keep them intact if they contain notes, metadata, or saved
publication plans, and initialize a new workspace for testing this release.

If reusing an earlier application checkout, close the running interfaces, deactivate
its virtual environment, run `python run.py uninstall` to inspect the removal plan,
and confirm with `python run.py uninstall --yes` before launching the renamed app.
This removes the old local dependency environment, not workspace files.

## Install with pip in your own environment

The project also follows standard Python extras:

```console
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m pip install -e ".[gui]"
python -m pip install -e ".[web]"
python -m pip install -e ".[gui,web]"
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`. Installed commands are
`nodepad`, `nodepad-gui`, and `nodepad-web`.

## Initialize a workspace

Choose an existing folder for your notes, separate from the application checkout if you want
one central workspace for several repositories. Create the folder first. For example, on macOS
or Linux:

```sh
mkdir -p "$HOME/nodepad-notes"
python run.py cli --root "$HOME/nodepad-notes" init --preset personal
```

The `personal` preset maintains one complete `INDEX.md`. To open the same workspace in Qt
or in the browser, pass its path to either launcher:

```console
python run.py gui --root /path/to/nodepad-notes
python run.py web --root /path/to/nodepad-notes
```

The other guides use the installed `nodepad` command. If you have not activated an
environment containing it, use `python run.py cli` in its place, with the intended workspace root.

Other presets are:

- `project`: write the catalog to `docs/nodepad-index.md`;
- `hybrid`: maintain `INDEX.md` plus a short README projection;
- `legacy`: maintain the historical README index block;
- `none`: start with no catalog projection.

Initialization does not turn arbitrary project Markdown into NodePad artifacts. Reserved control
documents and application directories remain excluded.

## Workspace root selection

The installed CLI uses this precedence:

1. explicit `--root`;
2. `NODEPAD_ROOT`;
3. current directory.

The compatibility wrapper at `scripts/capture.py` uses its repository root as the final fallback.
The desktop app tries explicit `--root`, then `NODEPAD_ROOT`, then a remembered initialized
root, an already initialized current directory, and finally a native chooser. A directory
containing only an ordinary markerless README is not treated as initialized by automatic discovery.
The browser launcher uses explicit `--root` or its current directory; it does not currently use
`NODEPAD_ROOT` or the desktop's remembered root. Pass the same explicit path to each interface
when you want to share a workspace. The repository bootstrap runs commands from its checkout,
so an omitted root may refer to the checkout itself.

```console
export NODEPAD_ROOT="$HOME/notes"
nodepad list
```

Continue with [Using NodePad](usage.md) or [Configuration](configuration.md).
