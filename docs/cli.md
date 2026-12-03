# CLI reference

The parser is the public command authority. Documentation tests recursively compare this page with
the real `argparse` tree, so nested commands cannot be added without documentation and canary work.

Global options:

```text
nodepad [--root DIR] [--version] COMMAND
```

With no command, NodePad starts interactive `add`.

## Workspace and artifacts

nodepad init

Initialize catalogs and optionally `nodepad.toml`. Options: `--title TITLE`, `--preset
{personal,project,hybrid,legacy,none}`.

nodepad add

Create a note, task, snippet, or research artifact. Common options: `--category`, `--course`,
`--title`, `--destination`, `--kind`, `--format`, repeated `--tag`, `--status`, and one of `--paste`,
`--stdin`, or `--body-file`. Mode fields include task `--priority`/`--due`, snippet
`--language`/`--source-hint`/`--related-path`, and research `--question`/repeated `--source-url`/
`--related-project`.

nodepad show

Print an artifact's complete source, or use `--json` for content plus structured metadata and SHA-256.

nodepad list

List artifacts. Filter with `--category`, `--kind`, repeated `--tag`, or `--status`.

nodepad search

Search path, title, content, and tags. Accepts the same structured filters as `list`.

nodepad edit

Edit complete content with `--stdin`, `--body-file`, or the configured external editor. Optional
`--title`, `--kind`, `--status`, and comma-separated `--tags` update metadata. `--expect-sha256`
refuses a stale write.

nodepad move

Move or rename one artifact without overwriting and refresh every catalog.

nodepad attach

Copy a file into managed attachments and checksum-bind it to an artifact. `--link` stores an external
absolute link instead.

nodepad reindex

Refresh every configured catalog. `--check` writes nothing and exits 1 when stale.

nodepad doctor

Read-only validation of configuration, artifacts, metadata, paths, projections, trash, and recovery.

## Recoverable trash

nodepad trash put

Move an artifact into verified recoverable trash.

nodepad trash list

List entries newest first.

nodepad trash restore

Restore an entry to its original path or `--target` without overwriting.

nodepad trash empty

Permanently remove every verified entry. Requires a terminal confirmation or explicit `--yes`.

## User configuration

nodepad config init

Create `nodepad.toml` from a named preset.

nodepad config show

Print the current TOML exactly.

nodepad config get

Print one dotted setting.

nodepad config set

Set one root or one-table scalar/array setting with validation and backup.

nodepad config unset

Remove one root or one-table setting with validation and backup.

nodepad config edit

Edit the complete configuration through `VISUAL`/`EDITOR`, then validate and atomically save it.

nodepad config validate

Validate without writing.

nodepad config backup list

List configuration backups newest first.

nodepad config backup restore

Restore one named backup through the same validation and backup path.

nodepad config destination add

Add a named `OWNER/REPOSITORY`, optional `--directory`, and optional `--base-branch`.
For destination catalogs, use `--catalog-path`, `--catalog-marker`, `--catalog-format`,
and optional `--catalog-create`. With a catalog configured, `--preserve-categories`
retains source folder paths and groups the index by category. See
[GitHub publishing](github-promotions.md) for examples.

nodepad config destination browse

Choose a destination name, authenticated GitHub repository, base branch, and repository folder from
numbered API-backed lists. Credentials remain owned by GitHub CLI.

nodepad config destination list

List reviewed GitHub destinations.

nodepad config destination remove

Remove a destination by name.

nodepad config projection add

Add a Markdown catalog target. Options: `--style`, `--title`, repeated `--kind`, and repeated `--tag`.

nodepad config projection list

List catalog targets and filters.

nodepad config projection remove

Stop updating a projection while leaving its existing marker block untouched.

## Reviewed GitHub publication

nodepad promote prepare

Prepare a recoverable bundle from one or more paths for `--destination`. The optional
`--directory` can override a notes-only destination; a catalog-enabled destination must
use its configured note directory. Preparation does not publish.

nodepad promote preview

For a new publication, check out the destination base, bind its branch, HEAD, staged Git tree
and diff, then print/store the exact diff. For an incomplete publication, return the saved
review without rebuilding it.

nodepad promote submit

After review, verify the source, destination revision, staged tree and exact diff again.
Save the exact publication commit before pushing a separate branch, then create and verify
the matching draft PR. Requires `--yes`. If submission is incomplete, repeat this command
with the same plan ID to reconcile its saved commit rather than create a different one.

nodepad promote list

List saved plans and states: `prepared`, `previewed`, `publishing`, `pushed`, or
`submitted`. Incomplete confirmed publications include their branch and commit. See
[publication recovery](github-promotions.md#resume-an-incomplete-publication).

Use `nodepad COMMAND --help` at any level for positional argument details and current option
choices.

The repository launcher also provides installation, status, and uninstall commands. These
are not installed `nodepad` commands; see [Installation and launch](installation.md).
