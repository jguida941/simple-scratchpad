# GitHub promotions

A publication (called a promotion in the CLI) copies selected files into another repository
through a reviewed draft pull request. Your source files stay in your local workspace.

Set up each project once as a saved destination. You can then send notes from the same
workspace to different repositories without switching workspaces or manually editing
their README indexes.

## Requirements

- Git is installed.
- [GitHub CLI](https://cli.github.com/) is installed and authenticated.
- The configured account can clone, push a branch, and create a draft PR in the destination repository.
- A named destination exists in `scratchpad.toml`.

```console
gh auth status
scratchpad config destination browse
```

The interactive setup loads repositories you can push to, their branches, and their repository
folders through authenticated GitHub API requests. In the desktop app, use **Settings → GitHub → Add
from GitHub** for the same selector-based flow. You do not need to remember an owner/repository,
branch, remote folder, or local note path. Manual `config destination add` is retained for scripts and
advanced/offline setup.

In the desktop chooser, **Saved name** is only a local label such as `course-notes`; it does not
derive or change the selected repository. Choose the repository, branch, and folder independently.
No folder is preselected. To target the top level, deliberately choose **Repository root (explicit)**.
Settings also lets you edit an existing saved destination. The publication view shows a saved
name and the actual repository, base branch, and folder separately. In the browser, enter the
same destination details directly under Settings → GitHub.

## Publish from the app

1. Open **Send to GitHub** and choose the saved destination.
2. Select one or more files and click **Prepare exact changes**.
3. Inspect the destination and the complete diff, including any generated index.
4. Create the draft PR and confirm. Open the resulting PR on GitHub to review it.

The publication branch and draft PR are not a merge into the destination branch. Review
and merge the PR separately if the changes belong there.

![GitHub publication view with a saved repository, selected workspace notes, and exact-diff area](images/gui-github.png)

## Destination README and catalog indexes

Leave the catalog file empty to publish notes without updating a remote index. To maintain
a remote index, edit the saved destination in Settings → GitHub.

| Setting | Example | Purpose |
| --- | --- | --- |
| Destination folder | `docs/notes` | Where the selected files go |
| Catalog file | `README.md` | Markdown document that holds the generated links |
| Marker ID | `scratchpad` | Which section of that document Scratchpad manages |
| Include files | Markdown and text | Which file formats enter the index |
| Allow creating a new managed index block | Enabled for a new block | Permission to append the marker block when absent |
| Preserve note categories | Enabled | Retain source folder paths and group links by category |

The marker ID is not a category. You can use one ID for a block that contains Ideas,
Research, and Tasks together. For the ID `scratchpad`, the generated links go between:

```markdown
<!-- SCRATCHPAD_PROJECTION_START:scratchpad -->

<!-- SCRATCHPAD_PROJECTION_END:scratchpad -->
```

Handwritten text stays outside those markers. Leave creation disabled when the correct
block already exists. Enable it only if you intend to create a new block.

For the CLI, configure the same options when adding a destination:

```console
scratchpad config destination add work owner/project --directory docs/notes \
  --base-branch main --catalog-path README.md --catalog-marker project-notes \
  --catalog-format both --catalog-create --preserve-categories
```

The index scans the configured destination note directory after applying the selected
files. It includes eligible existing and newly published notes, excludes hidden paths,
generated indexes, and standard project control documents, and creates links relative
to the destination catalog. The local workspace and its own indexes stay independent.
The marker ID selects the section that Scratchpad may update, not a note category.
For a README that already uses Scratchpad's original index markers, use the desktop
**Use existing Scratchpad README index** button or set the marker ID to
`legacy-readme` with `README.md`.

### Preserve note categories

Enable **Preserve note categories and group the index by category** in the destination
settings, or add `--preserve-categories` to the CLI destination command. A catalog file
must be configured. Existing destinations retain the flat layout unless you enable this
option.

For example, with destination folder `docs/notes`, the local files
`ideas/new-note.md` and `research/new-note.md` become
`docs/notes/ideas/new-note.md` and `docs/notes/research/new-note.md`. Both can be
published in one draft pull request, even though their filenames match. The index shows
separate Ideas and Research sections instead of a single Docs section. Nested source
folders are preserved; headings use the first folder below the destination note root.

Existing destination files remain at their original paths. Notes directly in the
destination note root appear under Uncategorized. Enabling this option does not move
or remove previously published flat files. Review the exact preview before publishing.

```console
scratchpad config destination add work owner/project --directory docs/notes \
  --base-branch main --catalog-path README.md --catalog-marker legacy-readme \
  --preserve-categories
```

Preview shows the actual Git staged diff for both notes and the catalog. Submission
rebuilds and checks the same staged tree against the reviewed branch and revision.
If the destination settings, branch, source bytes, or staged tree changed, prepare or
preview again. Nothing is pushed when the combined changes are empty.

## Reviewed workflow

Prepare a recoverable bundle:

```console
scratchpad promote prepare --destination work \
  research/control-flow.md ideas/debugging-checklist.md
```

Scratchpad copies the exact source bytes into `.scratchpad/promotions/<id>/`, records source and
target paths plus SHA-256 hashes, and prints the plan ID.

Clone the destination and print the exact diff:

```console
scratchpad promote preview 20260815T120000Z-a1b2c3d4e5
```

The preview checks out the configured destination base branch and binds its name, HEAD,
staged Git tree, and diff hash. When no base branch is configured, the preview resolves the repository's default
branch and pins that branch for submission. The desktop prepared state and final Cancel-default
confirmation repeat the exact repository, branch, folder, and target filenames.
Review the complete output. Preparing a plan alone cannot submit it.

Create a draft pull request only after review:

```console
scratchpad promote submit 20260815T120000Z-a1b2c3d4e5 --yes
```

Before writing, Scratchpad verifies that:

- every source artifact still matches its prepared checksum;
- every promotion payload still matches;
- the checked-out branch is the previewed destination base and its HEAD still equals the
  previewed revision;
- the newly calculated staged Git tree and diff exactly match the reviewed values;
- no two selected artifacts resolve to the same target filename;
- the destination actually has content changes.

If a check fails before publication, no destination branch is written. Older previews without
an exact staged Git tree must be previewed again before submission. Successful submission creates
a new `scratchpad/<plan-id>` branch and a draft pull request. It never pushes directly to the base branch.

### Resume an incomplete publication

GitHub may accept a branch push and then reject or fail to acknowledge draft pull request creation.
Scratchpad saves the exact reviewed commit in a local Git bundle before attempting the first push.
The plan states are:

| State | Meaning |
| --- | --- |
| `prepared` | Local source bytes have been captured. |
| `previewed` | The destination branch, diff and staged tree have been reviewed. |
| `publishing` | The confirmed commit is saved; the push outcome may be unknown. |
| `pushed` | The remote branch matches the saved commit; the draft PR is not yet confirmed. |
| `submitted` | The exact draft PR has been verified and its URL recorded. |

If publication is incomplete, **resume the same plan rather than preparing another one**.
In the desktop Send to GitHub view choose **Resume incomplete publication**. In the browser,
select the incomplete publication and click **Resume saved publication**. Inspect the saved
preview and confirm. Both interfaces display the saved destination and reviewed files
instead of the editable destination picker, even if the current destination settings differ.
Use **Back to new publication** to leave recovery without changing the saved plan. In the CLI:

```console
scratchpad promote list
scratchpad promote preview 20260815T120000Z-a1b2c3d4e5
scratchpad promote submit 20260815T120000Z-a1b2c3d4e5 --yes
```

A recovery preview displays the original saved diff instead of generating a new one. If no
branch was created, Scratchpad checks the source and destination and pushes the exact saved
commit. If the branch already exists at that commit, it does not push again. It locates a
matching open draft PR before requesting creation and verifies the resulting PR before recording
success. A changed base, divergent branch, missing previously confirmed branch, or incompatible
PR is refused. Once the branch exists, recovery finishes the already reviewed commit, not newer
local edits. Local and remote state are not a distributed transaction; a concurrent remote
change can still require owner intervention. The plan is retained instead of silently
overwriting the branch. An orphan branch from an older version without a saved intent is
not adopted automatically; inspect and resolve it before preparing a new publication.

For failure diagnosis and older orphan branches, see [Troubleshooting](troubleshooting.md#github-publication-failed-or-was-interrupted).

GitHub credentials remain in the GitHub CLI credential store, not `scratchpad.toml` or promotion
manifests. CI can run Scratchpad checks and canaries, but publishing to someone else's repository
should use a separately reviewed workflow with narrowly scoped credentials and protected environments.
