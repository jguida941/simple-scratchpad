# Installation and launch

Simple Scratchpad supports Python 3.10 through 3.14 on macOS, Windows, and Linux. The base CLI has
no third-party runtime dependency. Qt and local-web dependencies are optional extras.

## Repository bootstrap

From a checkout:

```console
python run.py
```

`run.py` creates `.venv/`, installs the desktop and web extras into that environment, and launches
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

Install only the dependency-free CLI:

```console
python run.py install --cli-only
```

Use `--refresh` with any `run.py` command to force dependency reconciliation. Otherwise, setup is
skipped when the Python executable, Python version, platform, selected extras, and `pyproject.toml`
hash match the environment fingerprint.

If `.venv` exists but is unusable, the bootstrap renames it to a timestamped
`.venv.quarantine-*` directory before creating a replacement. It does not silently delete evidence
that may help diagnose the failure.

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
