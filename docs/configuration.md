# Configuration

`scratchpad.toml` is the portable customization front door shared by the CLI, desktop, and web
interfaces. It stores user choices only:

- templates and categories;
- enabled modes and default mode;
- appearance and shortcuts;
- saved views;
- Markdown catalog projections;
- named GitHub destinations.

It never stores credentials, access tokens, repository clones, live CI state, or release evidence.

## Start from a preset

```console
scratchpad config init --preset personal
scratchpad config validate
scratchpad config show
```

`personal`, `project`, `hybrid`, `legacy`, and `none` differ only in their initial catalog
projections. You can add, remove, or filter projections afterward.

## Example

```toml
schema = 1

[workspace]
default_mode = "notes"
enabled_modes = ["notes", "tasks", "code", "research", "promotions"]
categories = ["ideas", "research", "architecture", "classes", "misc"]

[appearance]
theme = "system"
interface_scale = 1.0
font_scale = 1.0

[shortcuts]

[templates]

[saved_views]

[[projections]]
id = "catalog"
target = "INDEX.md"
style = "full"
title = "Artifact Index"

[[projections]]
id = "project-research"
target = "docs/research-index.md"
style = "full"
title = "Research"
kinds = ["research"]
tags = ["project-a"]

[[github.destinations]]
name = "project-a"
repository = "owner/project-a"
directory = "docs/notes"
base_branch = "main"
catalog_path = "README.md"
catalog_marker = "scratchpad"
catalog_format = "both"
catalog_create = false
catalog_preserve_categories = true
```

This example assumes the destination README already contains the matching `scratchpad`
marker pair. For initial creation, review the instructions in
[GitHub publishing](github-promotions.md#destination-readme-and-catalog-indexes).

## Safer updates from the app

Desktop and browser Settings expose the shared workspace configuration in separate sections:

| Section | Controls |
| --- | --- |
| Appearance | Theme, editor text size, interface scale |
| Workspace | Enabled views, default view, folder categories |
| Shortcuts | Command shortcut overrides |
| GitHub | Named destinations, note folders, catalog policy |
| Catalogs | Local Markdown projections and filters |
| Advanced TOML | Complete validated configuration |

The Default view must name an enabled mode. It determines the initial navigation view;
the previous Qt window layout does not override it.

![Guided desktop Settings with separate Appearance, Workspace, Shortcuts, GitHub, and Catalogs pages](images/gui-settings.png)

Editor text size changes note, code, and preview content. Interface scale changes application chrome
such as navigation, toolbar icons, and dialog controls. Keeping them independent lets a note use large reading text
without turning every command and dialog into an oversized control.

The CLI handles targeted updates without opening a text editor:

```console
scratchpad config get appearance.theme
scratchpad config set appearance.theme '"dark"'
scratchpad config set appearance.font_scale 1.1
scratchpad config set appearance.interface_scale 1.0
scratchpad config unset shortcuts.quick_capture
```

Use `scratchpad config edit` for the complete file. Scratchpad opens a temporary copy in `VISUAL`,
then `EDITOR`, validates the result, writes a backup, and atomically replaces the live configuration
only when the edited document is valid.

The browser workbench also provides guided settings and a validated TOML editor. In either
interface, invalid content does not replace the current file.

## GitHub destinations

```console
scratchpad config destination browse
scratchpad config destination add project-a owner/project-a \
  --directory docs/notes --base-branch main
scratchpad config destination list
scratchpad config destination remove project-a
```

`destination browse` is the normal CLI setup path. It uses the authenticated GitHub API to present
repositories, branches, and folders as numbered choices. The desktop equivalent is **Settings →
GitHub → Add from GitHub**. Manual `destination add` remains an advanced/offline escape hatch.

A destination stores a reviewed `OWNER/REPOSITORY` plus an optional repository-relative directory
and base branch. Its name is only a unique local label; changing the name does not change the
repository or folder. The desktop chooser requires an explicit folder selection, including an
explicit **Repository root** choice, and can edit existing destinations with the same API-backed
controls. Authentication remains owned by the GitHub CLI; secrets never enter this file.
Browser Settings supports entering the same fields directly. Changes to a saved destination
do not rewrite the destination already captured in an incomplete publication.

### Optional destination catalogs

In a GitHub destination table, set `catalog_path` to a repository-relative Markdown file,
`catalog_marker` to the owned marker ID (default `scratchpad`), `catalog_format` to `both`,
`markdown`, or `text`, and `catalog_create = true` only to allow creating a new owned block.
Omit `catalog_path` to disable remote index updates. The destination's configured note directory
is the scan scope. Set `catalog_preserve_categories = true` to preserve source folder paths
within that root and group the destination catalog by category. This option requires a
catalog file and defaults to false for existing settings.
See [Destination README and catalog indexes](github-promotions.md) for examples.

## Catalog projections

```console
scratchpad config projection add research docs/research-index.md \
  --title Research --kind research --tag publish
scratchpad config projection list
scratchpad config projection remove research
```

Removing a projection stops future updates but deliberately leaves its existing marker block in
place. That avoids silently deleting content from a user-owned document. See [Catalogs and projections](catalogs.md).

## Backups and recovery

Every changed configuration is backed up under `.scratchpad/config-backups/` before replacement.

```console
scratchpad config backup list
scratchpad config backup restore scratchpad-20260815T120000.000000Z.toml
```

Restore is also validated and backed up, so it remains recoverable. Backups are local workspace
state and are never treated as artifacts or package content.
