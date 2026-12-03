# Using Scratchpad

The terminal, desktop app, and local web workbench are adapters over the same application service.
An artifact created in one appears in the others after refresh; storage and safety behavior do not
change with the interface.

## Where your files live

The Markdown or plain-text artifact is the source of truth and can be opened in any text editor.
Structured metadata, copied attachments, configuration backups, recoverable trash, and promotion
bundles are stored under `.scratchpad/`. Managed paths stay inside the selected workspace root;
moves and restores never overwrite an existing target. For catalog ownership and recovery rules,
see [Catalogs and projections](catalogs.md) and [Troubleshooting](troubleshooting.md).

## Capture from the terminal

With no arguments, `scratchpad` starts the same interactive capture flow as `scratchpad add`:

```console
$ scratchpad add

What are you adding?
  1. Class note
  2. Architecture/design
  3. Research
  4. Idea
  5. Misc
  6. Custom folder
> 4
Title: Capture latency
Add the text now? [y/N]: y
Paste text below.
Enter a line containing only ::end when finished.

Fast capture keeps ideas alive.
::end
Created ideas/capture-latency.md
```

![Interactive CLI capture into a disposable ideas folder](images/cli-capture.png)

Pipes make capture repeatable:

```console
printf 'Dominators reveal natural loops.\n' | scratchpad add \
  --kind note --category classes --course CS410 \
  --title "Control-flow recovery" --stdin
```

## Use structured modes

Modes add metadata without replacing the portable source file.

| Mode | Added structure |
| --- | --- |
| Notes | Categories, tags, status, course, destination hint |
| Tasks | Priority, due date, status |
| Code snippets | Language, source, related path |
| Research | Question, sources, related project |

```console
scratchpad add --kind task --format text --category tasks \
  --title "Ship release" --priority high --due 2026-08-20 --status open --stdin

scratchpad add --kind snippet --category code --title "Retry helper" \
  --language python --related-path src/client.py --stdin

scratchpad add --kind research --category research --title "Local-first sync" \
  --question "Which conflicts require user review?" \
  --source-url https://example.com/paper --related-project knowledge-tools --stdin
```

Search and list can filter by kind, category, status, or repeated tags:

```console
$ scratchpad list --kind research --tag publish
research/local-first-sync.md - Local-first sync [research status=active tags=publish]

$ scratchpad search canonical --kind note
ideas/source-of-truth.md - Source of truth [note]

$ scratchpad doctor
OK: 4 note(s); catalogs, metadata, and trash are consistent.
```

![CLI list, filtered search, and doctor workflow using synthetic notes](images/cli-workflow.png)

## Edit without leaving Scratchpad

The CLI can replace content from standard input, from a UTF-8 file, or through `VISUAL`/`EDITOR`.
It also changes title, kind, tags, and status. `--expect-sha256` refuses a stale scripted write.

```console
printf '# Source of truth\n\nUpdated in the CLI.\n' | \
  scratchpad edit ideas/source-of-truth.md --stdin --status active --tags canonical,local-first
```

The desktop and browser interfaces expose complete content editing with explicit **Save** and
**Revert** actions. Neither autosaves. Selecting another artifact, switching modes, refreshing, or
closing with a dirty draft requires a decision. Saves carry the SHA-256 loaded with the artifact;
if another program changed the file, Scratchpad preserves the draft and reports a conflict.

## Desktop workbench

Launch the current workspace:

```console
python run.py gui --root /path/to/scratchpad
```

The desktop window provides:

- a compact one-row icon command bar with Search, grouped actions, and tooltips;
- one Library sidebar combining file views, result count, and the file tree;
- rendered Markdown preview and full source editor;
- always-visible editor boundaries plus a hideable Inspector for tags, status, and mode fields;
- capture, move, attach, trash, restore, and empty-trash confirmation;
- guided workspace settings plus advanced TOML editing;
- catalog refresh, diagnostics, Open File, and Open Folder;
- exact GitHub promotion preview and separately confirmed draft-PR submission.

![Desktop workbench with a searchable artifact tree and Markdown preview](images/gui-overview.png)

At the supported 1040px minimum, the 40px command bar remains one row: it keeps **Library**, Search,
and all common actions directly visible without a **More** popup or Qt overflow button. The Library
and Inspector can still be hidden when you want the entire width for writing. If you drag Library
fully closed, choose **Library** in the command bar to restore it; the divider remains wide enough to
grab directly as well.

![Compact-width desktop workbench with one-row toolbar and directly visible actions](images/gui-compact.png)

Paper, Midnight, and system-following themes cover the complete window, including dialogs, menus,
inputs, disabled states, selection, and preview surfaces. You can change the workspace preference in
Settings or with the same validated configuration service used by every interface:

```console
scratchpad config set appearance.theme dark
python run.py gui
```

![Midnight desktop workbench with persistent title and editor boundaries](images/gui-dark.png)

Capture uses a structured form while still allowing a custom category:

![Desktop capture form for a research artifact with portable content](images/gui-capture.png)

GitHub destinations can be added from **Settings → GitHub → Add from GitHub**. The chooser uses the
authenticated GitHub API to list repositories, branches, and folders; local notes are selected by
title and location in the publication view. **Saved name** is only a local label. Folder selection is
required, repository root must be selected explicitly, and existing destinations can be corrected
with **Edit selected**. The publication picker and both review steps show the exact repository,
folder, and target files. The equivalent CLI setup is interactive:

```console
scratchpad config destination browse
python run.py gui
```

![GitHub publication view with repository destination, selected notes, and exact-change preview](images/gui-github.png)

## Local web workbench

Launch the loopback-only web interface:

```console
python run.py web --root /path/to/scratchpad
```

The loopback URL opens a responsive list/editor workbench. The page receives a per-process mutation
token during bootstrap and sends it in a request header for changes. Modes and their field schemas
come from the server/configuration response rather than a second hard-coded JavaScript vocabulary.
Search is debounced, older requests are cancelled, and only the newest result is admitted. User
content is rendered with DOM text nodes rather than inserted as HTML.

Both interfaces use **All files** for notes, tasks, snippets, and research together. **Notes**
shows only ordinary notes; Tasks, Code, and Research filter by artifact kind. The configured
Default view in Workspace settings is used on startup, regardless of the last view visited. The Write surface
uses the full available editor width; browser Preview keeps a narrower reading measure.

The browser interface supports capture, search, mode fields, Markdown preview, explicit save/revert,
trash/restore, configuration, maintenance, and reviewed GitHub promotion. It uses the same optimistic
write and path-validation rules as the other interfaces.

## Recoverable trash

Trash never expires automatically. A verified payload, manifest, checksum, original path, title,
timestamp, and optional structured metadata are secured before the live artifact is removed.

```console
$ scratchpad trash put ideas/capture-latency.md
Trashed ideas/capture-latency.md as 20260815T120000Z-a1b2c3d4e5

$ scratchpad trash list
20260815T120000Z-a1b2c3d4e5 - ideas/capture-latency.md - Capture latency - 2026-08-15T12:00:00Z

$ scratchpad trash restore 20260815T120000Z-a1b2c3d4e5
Restored 20260815T120000Z-a1b2c3d4e5 -> ideas/capture-latency.md
```

![CLI trash, list, and restore workflow in a disposable workspace](images/cli-trash-restore.png)

Restore never overwrites. Emptying all trash is the only permanent-delete operation and requires
interactive confirmation or `--yes`.

## Attach files

By default, an attachment is copied below `.scratchpad/attachments/<artifact-id>/` and checksum-bound
in metadata:

```console
scratchpad attach research/local-first-sync.md ./diagram.png
```

Use `--link` to retain an absolute external link instead. Linked files are not copied or made
portable, which is why copy is the default.

For every option, see the [complete CLI reference](cli.md).
