# Troubleshooting and recovery

## Start with diagnostics

```console
scratchpad doctor
```

`doctor` is read-only. It checks configuration, discovery paths, metadata, catalog ownership and
freshness, broken catalog links, trash payloads and checksums, and incomplete restore state.

## Catalog is stale

```console
scratchpad reindex --check
scratchpad reindex
scratchpad doctor
```

`--check` writes nothing and exits with status 1 when any configured projection differs from its
expected bytes.

If an existing marker pair is incomplete or malformed, restore exactly one matching start/end
pair. Do not move handwritten prose inside the managed block. A configured local projection can
create a new block when both markers are absent. A destination README needs explicit creation
permission. See [marker ownership](catalogs.md#marker-ownership).

## Target already exists

Move and restore never overwrite. Choose another repository-relative target:

```console
scratchpad trash restore ENTRY_ID --target recovered/note.md
```

The extension must match the artifact format.

## Corrupt trash or incomplete recovery

Do not empty trash. Preserve `.scratchpad/trash/` and inspect the entry named by `doctor`. A checksum
mismatch means the manifest and payload disagree. An incomplete recovery may intentionally retain
both a safe live artifact and its trash sidecar until metadata and catalog updates can be finished.

## Configuration rejected

```console
scratchpad config validate
scratchpad config backup list
scratchpad config backup restore BACKUP_NAME
```

Invalid TOML or an invalid setting never replaces the current file. Review the constraints in
[Configuration](configuration.md).

## Desktop app does not start

Reconcile optional dependencies:

```console
python run.py install --gui-only --refresh
```

For headless automation, set `QT_QPA_PLATFORM=offscreen`. A successful offscreen launch is not
evidence that the app looks correct on a real display.

## Web workbench does not start

```console
python run.py install --web-only --refresh
python run.py web --root /path/to/scratchpad
```

The server intentionally accepts only loopback clients and token-bearing mutations. Do not expose it
through a public bind address or reverse proxy.

## Unusable local environment

Rerun the intended launcher. The bootstrap quarantines an unusable `.venv` rather than deleting it.
Use `python run.py status` to inspect the current environment and any quarantines. Once the
replacement works and no diagnostic evidence is needed, close the app and use
`python run.py uninstall --quarantines-only` to preview old environment removal, followed by
`--yes` to confirm.

## Dependency storage still looks large

Check the current checkout first with `python run.py status`. Each checkout can have its own
environment, and switching to a smaller dependency profile does not remove existing extras.
The uninstaller removes recognized local environments directly, not notes, other checkouts,
shared pip caches, or folders already moved to Trash. See
[Inspect and reclaim dependency storage](installation.md#inspect-and-reclaim-dependency-storage).

## GitHub publication failed or was interrupted

First check `gh auth status` and list the saved publication plans:

```console
scratchpad promote list
```

If the plan is `publishing` or `pushed`, do not create a new plan just because the PR is
missing. In Qt, use **Resume incomplete publication**. In the browser, select the incomplete
publication and use **Resume saved publication**. Review the saved target and diff, then
confirm. From the CLI:

```console
scratchpad promote preview PLAN_ID
scratchpad promote submit PLAN_ID --yes
```

A successful push is not the same as successful PR creation. Recovery uses the saved branch
and commit, even if the current destination picker or local settings have changed. If the
branch, base or existing PR no longer matches, stop and inspect the remote state. Do not force
push, delete the saved plan, or automatically adopt an older orphan branch without knowing
what was published. Keep `.scratchpad/promotions/` intact while resolving the failure.

If the plan is only prepared or previewed and the source or destination has changed, prepare
a fresh plan and review it again. If a publication has no content changes, there is no PR to
create. See [GitHub publishing and recovery](github-promotions.md).

## Desktop and browser show different files or views

Check that both were launched with the same explicit `--root`. Save or discard the current
draft before refreshing. The configured Default view in Workspace settings is a startup
preference, whereas window geometry and pane sizes are local layout state. All files and
Notes intentionally show different sets when tasks, snippets, or research exist.
