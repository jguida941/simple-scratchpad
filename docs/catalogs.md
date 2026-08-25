# Catalogs and projections

Artifacts can live in one Scratchpad workspace while appearing in several useful Markdown indexes.
The source file is authoritative; every catalog is a rebuildable projection.

## Common layouts

### One personal index

```text
scratchpad/
├── INDEX.md
├── scratchpad.toml
├── ideas/
├── research/
├── tasks/
└── code/
```

The `personal` preset maintains a complete root `INDEX.md`.

### Scratchpad inside a project

```text
project/
├── README.md
├── scratchpad.toml
├── docs/
│   └── scratchpad-index.md
└── notes/
```

The `project` preset keeps the generated catalog under `docs/`, away from the public README.

### Complete index plus targeted project views

One configuration can maintain all of these simultaneously:

- `INDEX.md`: every artifact;
- `docs/research-index.md`: research only;
- `docs/release-notes.md`: artifacts tagged `release`;
- `README.md`: a short summary when explicitly configured.

```console
scratchpad config projection add all INDEX.md --title "Artifact Index"
scratchpad config projection add research docs/research-index.md --kind research
scratchpad config projection add release docs/release-notes.md --tag release
scratchpad reindex
```

Filters are conjunctive: when a projection specifies both kinds and tags, an artifact must satisfy
both. `summary` style limits a view to its first eight matching artifacts; `full` includes them all.

## Marker ownership

Each projection owns only its marker block:

```markdown
<!-- SCRATCHPAD_PROJECTION_START:research -->

generated links only

<!-- SCRATCHPAD_PROJECTION_END:research -->
```

The legacy README projection uses `SCRATCHPAD_INDEX_START` and `SCRATCHPAD_INDEX_END`. Scratchpad
preserves every byte before and after either marker pair—including trailing spaces and multiple final
newlines. It refuses missing, duplicate, reversed, or malformed marker ownership instead of guessing.

Create, edit, move, trash, restore, and reindex refresh every configured projection. If an artifact
mutation succeeds but a projection update fails, the CLI reports both facts and leaves the canonical
source safe for a later `scratchpad reindex`.

## Discovery boundary

Markdown (`.md`) and plain-text (`.txt`) artifact files are discovered recursively except for:

- reserved root project files such as README, contribution guides, and agent instruction files;
- hidden paths and `.scratchpad/` state;
- application, documentation, build, CI, test, and dependency directories;
- every active projection target.

This lets a workspace live inside a repository without treating its documentation or source tree as
personal notes. A loose root artifact remains valid when it is not a reserved project document or
projection target.

Run `scratchpad doctor` to detect stale catalogs, missing targets, broken links, invalid markers,
metadata problems, symlinks, corrupt trash, and incomplete recovery.
