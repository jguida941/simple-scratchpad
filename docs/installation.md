# Installation and launch

Simple Scratchpad supports Python 3.10 through 3.14 on macOS, Windows, and Linux. The base CLI has
no third-party runtime dependency. Qt and local-web dependencies are optional extras.

## Repository bootstrap

From a checkout:

```console
python run.py
```

`run.py` creates `.venv/`, installs only the desktop dependencies needed by this launch, and opens
the desktop interface. It never installs globally and never evaluates a shell command string.

Choose a different front door with the first argument:

```console
python run.py gui --root /path/to/scratchpad
python run.py web --root /path/to/scratchpad --port 8765
python run.py cli --root /path/to/scratchpad list
```

The web server binds to loopback and embeds a process-specific mutation token in the page it
serves. Keep the local session private; the server is intended only for the same device and rejects
non-loopback clients.

## Install without launching

Install all interactive interfaces:

```console
python run.py install
```

Install a single interface into a fresh environment:

```console
python run.py install --cli-only
python run.py install --gui-only
python run.py install --web-only
```

These commands install dependencies without launching the application.

All front doors reuse the same checkout-local environment. GUI launch requests Qt, web launch
requests the web dependencies, and CLI launch requests no runtime extras. Previously installed
optional dependencies are retained, so changing interfaces does not repeatedly reinstall them.
Use `--refresh` to reconcile dependencies when needed. Successful installs check package
dependencies and record the requested extras, checkout, Python identity, and project metadata.
The bootstrap verifies the interpreter belongs to its local environment and does not inherit
system site-packages. It disables pip's persistent download cache and ignores external pip
configuration, including install-target overrides.

If an environment is unusable or was moved from another checkout, the bootstrap retains it as
a timestamped `.venv.quarantine-*` directory rather than deleting it automatically.

## Inspect and reclaim dependency storage

Close desktop and browser-server instances, then run these commands from the checkout
using a Python interpreter outside its virtual environment:

```console
python run.py status
python run.py uninstall
python run.py uninstall --quarantines-only --yes
python run.py uninstall --yes
```

`status` lists recognized environment directories and their logical file sizes. `uninstall`
previews the selection without installing or deleting anything. With `--yes`, it permanently
deletes the current `.venv` and recognized quarantined environments directly, without moving
them to the operating system's Trash. Use `--quarantines-only` to keep the current environment.
The previous `clean` command remains an alias.

Linked or unidentified environment paths are refused. If your shell has activated the
environment, deactivate it before uninstalling. The command does not remove notes, workspace
configuration, or files outside these environment directories. Do not keep personal files
inside a virtual environment.

After cleaning, start only the interface you need, or use `install --cli-only` to recreate a
minimal CLI environment. That install command does not uninstall extras from an existing
environment.

Other checkouts, files already in the operating system's Trash, and previously downloaded
packages in shared pip caches are not deleted. For an environment previously moved to macOS
Trash, open Trash and use Command-Shift-Period to show hidden files. Remove only the identified
Scratchpad environment. To inspect the shared cache separately, use `python -m pip cache info`.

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
`scratchpad`, `scratchpad-gui`, and `scratchpad-web`.

## Initialize a workspace

Initialize a personal workspace with one complete `INDEX.md`:

```console
scratchpad init --preset personal
```

Other presets are:

- `project`: write the catalog to `docs/scratchpad-index.md`;
- `hybrid`: maintain `INDEX.md` plus a short README projection;
- `legacy`: maintain the historical README index block;
- `none`: start with no catalog projection.

Initialization does not turn arbitrary project Markdown into Scratchpad artifacts. Reserved control
documents and application directories remain excluded.

## Workspace root selection

The installed CLI uses this precedence:

1. explicit `--root`;
2. `SCRATCHPAD_ROOT`;
3. current directory.

The compatibility wrapper at `scripts/capture.py` uses its repository root as the final fallback.
The desktop app uses explicit `--root`, the environment variable, a remembered valid root, an
already initialized current directory, then a native chooser. A directory containing only an
ordinary markerless README is not treated as initialized.

```console
export SCRATCHPAD_ROOT="$HOME/notes"
scratchpad list
```

Continue with [Using Scratchpad](usage.md) or [Configuration](configuration.md).
