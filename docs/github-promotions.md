# GitHub promotions

A promotion copies reviewed Scratchpad material into another repository through a draft pull
request. It does not move or delete the source artifact.

## Requirements

- Git is installed.
- [GitHub CLI](https://cli.github.com/) is installed and authenticated.
- The configured account can clone and push to the destination repository.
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
Settings also lets you edit an existing saved destination, and the GitHub view displays every choice
as `saved name` followed by `OWNER/REPO/folder` so similarly named targets cannot be confused.

![GitHub publication view with a saved repository, selected workspace notes, and exact-diff area](images/gui-github.png)

## Destination README and catalog indexes

Leave the catalog file empty to keep the original notes-only behavior. To maintain an index
in the destination repository, edit its saved destination in desktop Settings or local web
Settings. Select a Markdown file such as `README.md` or `docs/INDEX.md`, choose a marker
ID, and choose whether to include Markdown, plain text, or both. Turn on **Allow creating
a new managed index block** only when you want Scratchpad to append its own block to a
file that does not already have the selected markers.

For the CLI, configure the same options when adding a destination:

```console
scratchpad config destination add work owner/project --directory docs/notes \
  --base-branch develop --catalog-path README.md --catalog-marker project-notes \
  --catalog-format both --catalog-create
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
  --base-branch develop --catalog-path README.md --catalog-marker legacy-readme \
  --preserve-categories
```

Preview shows the actual Git staged diff for both notes and the catalog. Submission
rebuilds and checks the same staged tree against the reviewed branch and revision.
If the destination settings, branch, source bytes, or staged tree changed, prepare or
preview again. Nothing is pushed when the combined changes are empty.

## Reviewed workflow

Prepare a recoverable bundle:

```console
scratchpad promote prepare --destination course \
  research/control-flow.md ideas/debugging-checklist.md
```

Scratchpad copies the exact source bytes into `.scratchpad/promotions/<id>/`, records source and
target paths plus SHA-256 hashes, and prints the plan ID.

Clone the destination and print the exact diff:

```console
scratchpad promote preview 20260815T120000Z-a1b2c3d4e5
```

The preview checks out the configured destination base branch and binds its name, HEAD, and
the diff hash. When no base branch is configured, the preview resolves the repository's default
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
- the newly calculated diff exactly matches the preview hash;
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
In the desktop Send to GitHub view choose **Resume incomplete publication**, inspect the saved
preview, and confirm. The browser workbench offers the same recovery choice. Both interfaces
display the saved destination and reviewed files instead of the editable destination picker.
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

List recoverable plans and their states with:

```console
scratchpad promote list
```

GitHub credentials remain in the GitHub CLI credential store, not `scratchpad.toml` or promotion
manifests. CI can run Scratchpad checks and canaries, but publishing to someone else's repository
should use a separately reviewed workflow with narrowly scoped credentials and protected environments.
