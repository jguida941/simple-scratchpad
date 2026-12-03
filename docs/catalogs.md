# Catalogs and projections

A catalog is a generated Markdown list of links to files. The source artifact is authoritative;
the catalog can be regenerated. Scratchpad has two separate kinds of catalog:

| Local workspace catalogs | Destination repository catalogs |
| --- | --- |
| Generated from files in your selected workspace | Generated from files in the destination note folder |
| Can filter by artifact kind and tags | Can filter by Markdown or plain-text format and preserve folder categories |
| Updated as you capture or organize files | Updated with selected notes in a reviewed draft PR |
| Configured under local projections | Configured per saved GitHub destination |

Local catalogs do not get copied into another repository as part of catalog generation.
For remote indexes, see [GitHub publishing](github-promotions.md#destination-readme-and-catalog-indexes).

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

A marker is an invisible Markdown comment that identifies the region Scratchpad may manage.
The marker ID names the region, not an artifact category. For example, the ID `research`
identifies this block:

```markdown
<!-- SCRATCHPAD_PROJECTION_START:research -->

generated links only

<!-- SCRATCHPAD_PROJECTION_END:research -->
```

The special `legacy-readme` ID for `README.md` uses the original marker pair
`SCRATCHPAD_INDEX_START` and `SCRATCHPAD_INDEX_END`. When replacing an existing valid
block, Scratchpad preserves the bytes before and after it, including trailing spaces and
final newlines. A configured local projection can append a new block when both markers
are absent. Remote catalogs require explicit permission to create a missing block.
An incomplete, duplicated, or reversed pair is refused instead of guessed.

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
