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

If markers are missing or malformed, restore exactly one matching start/end pair. Do not move
handwritten prose inside the managed block. Scratchpad refuses to guess which duplicate block it
owns.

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
python run.py install --refresh
```

For headless automation, set `QT_QPA_PLATFORM=offscreen`. A successful offscreen launch is not
evidence that the app looks correct on a real display.

## Web workbench does not start

```console
python run.py install --refresh
python run.py web
```

The server intentionally accepts only loopback clients and token-bearing mutations. Do not expose it
through a public bind address or reverse proxy.

## Unusable local environment

Rerun `python run.py`. The bootstrap quarantines an unusable `.venv` rather than deleting it. Once
the replacement works and you no longer need diagnostic evidence, you can remove the specifically
named quarantine directory yourself.
