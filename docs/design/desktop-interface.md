# Native desktop interface design contract

Status: normative for the optional PySide6 interface in `src/simple_scratchpad/qt_*.py` and
`src/simple_scratchpad/gui.py`.

This contract governs the complete Simple Scratchpad desktop experience. Its machine-readable check
inventory is `contracts/desktop-design.json`, and automated checks live in
`tests/test_desktop_design_contract.py`. Visual quality and native-platform behavior also require
manual testing on real displays.

## 1. Public references

The implementation follows public platform and accessibility guidance:

- [Qt `QMainWindow`](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QMainWindow.html),
  [`QAction`](https://doc.qt.io/qtforpython-6/PySide6/QtGui/QAction.html),
  [`QToolBar`](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QToolBar.html), and
  [`QSplitter`](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QSplitter.html) define the native
  window, command, toolbar, and resizable-pane behavior.
- [Qt accessibility interfaces](https://doc.qt.io/qtforpython-6/PySide6/QtGui/QAccessibleInterface.html)
  and [Joplin desktop accessibility](https://joplinapp.org/help/apps/screen_reader_accessibility/)
  inform named controls, focus movement, and the Library/list/editor regions.
- [Apple sidebar guidance](https://developer.apple.com/design/human-interface-guidelines/sidebars)
  and [toolbar guidance](https://developer.apple.com/design/human-interface-guidelines/toolbars)
  inform recoverable navigation and compact frequent actions.
- [GitHub CLI authenticated API requests](https://cli.github.com/manual/gh_api) and GitHub's REST
  endpoints for [repositories](https://docs.github.com/en/rest/repos/repos#list-repositories-for-the-authenticated-user),
  [branches](https://docs.github.com/en/rest/branches/branches#list-branches), and
  [repository contents](https://docs.github.com/en/rest/repos/contents#get-repository-content) support
  selectable publication destinations without storing credentials in Scratchpad configuration.

Numeric values are Simple Scratchpad product choices unless a public platform or accessibility
standard requires them.

## 2. Archetype and task order

The desktop is a **local writing workbench**, not a settings form, file manager, dashboard, or row of
maintenance commands. Its dominant sequence is:

1. orient to the current workspace and local-file status;
2. choose a mode and find or create an artifact;
3. write or read the artifact in the dominant center;
4. inspect or change secondary metadata when needed;
5. save, move, attach, trash, restore, project, or promote with explicit feedback;
6. use maintenance/help only when needed.

Visual order, keyboard order, menus, and initial focus follow that sequence. The editor is never
subordinate to metadata or maintenance controls.

## 3. Window regions and navigation

The `QMainWindow` has four named regions:

- one hideable **Library** pane on the left containing workspace orientation, mode navigation,
  result count, and the sole note tree;
- a dominant central stack containing the document editor/preview, recoverable Trash, GitHub
  promotion flow, and Help/Getting Started;
- a hideable **Inspector** pane on the right containing kind, status, tags, path/format facts, and
  mode-specific fields;
- native menu, compact toolbar, and status bar chrome around those regions.

There is no second top-level Artifacts/Trash/GitHub tab strip competing with mode navigation. Mode
navigation is the only section switcher. The artifact tree is the only artifact selector.

One horizontal `QSplitter` owns Library, the document stack, and Inspector in that order. Navigation
and note selection share one region; a separate peer "Notes" pane is forbidden because it duplicates
the Notes mode and consumes writing width. The library starts at a chosen 320px and the inspector at
264px. Library starts visible; Inspector starts hidden. The document receives all remaining width and
at least 70% of the default window. View-menu actions can hide each supporting pane. The editor retains
a chosen 560px width and 400px height floor whenever the window can satisfy it. The window minimum is a
chosen 1040x680 and the default is 1440x900. Geometry,
splitter sizes, pane visibility, and central-view state persist through versioned `QSettings` keys;
state from an older layout version is not restored into the new shell.

Collapsing a support pane must never strand its navigation. The workspace splitter uses a visible 6px
interaction gutter, and its actual sizes update the shared Library/Inspector action states. A
permanently visible **Library** toolbar action restores a hidden or zero-width Library to at least its
usable minimum. Help may also reveal Library for orientation, but it is not the only recovery route.

## 4. Layout and spacing

All programmatic margins, gaps, control heights, row heights, icon sizes, and panel floors derive
from the desktop design module. The chosen grid is 8px with half-grid 4px for hairline adjacency.
Allowed layout spacing is `{0, 4, 8, 16, 24, 32, 40, 48}`. A one-pixel border is a rendering
primitive, not layout spacing.

Layouts and dock/splitter constraints provide the “snap to grid” behavior. This is not a draggable
dashboard, so free-positioning widgets would harm the writing task. The content hierarchy stays
shallow: window -> region -> control group -> control. Decorative cards nested inside decorative
cards are forbidden.

Metadata must not consume the upper half while squeezing the editor into the bottom. It belongs in
the inspector, and every document tab expands to the full central body.

## 5. Commands, menus, toolbar, and buttons

Every reusable command is one named `QAction` owned by the main window. Menus organize the complete
surface:

- **File:** New Note, Save, Revert, Attach File, Open File, Open Containing Folder, Close;
- **Edit:** Find, Move Note, Move to Trash;
- **View:** Write, Preview, Library, Inspector, Trash, GitHub, Refresh;
- **Tools:** Reindex Catalogs, Doctor, Settings;
- **Help:** Getting Started, Keyboard Shortcuts, About.

The toolbar is the daily-work front door. In task order it exposes Library, New, an expanding Search Notes
field, Save, Revert, Move, Attach, Trash, GitHub, Refresh, Open, Folder, Settings, Reindex, Doctor,
and Help by reusing the same `QAction` objects as the native menus. “Trash” is the compact toolbar
projection of the complete “Move to Trash” command; its tooltip, menu, and confirmation retain the
unambiguous outcome. At interface scale 1.0 the complete row remains
visible without Qt's overflow button at the supported 1040px minimum width, uses a chosen maximum
44px height, and never adds an application-owned More menu. Compact toolbar labels are projections;
the native menus retain the complete command names. The toolbar uses the native text-only `QToolBar`
presentation because
Qt's cross-platform standard pixmaps rendered as oversized document/floppy/grid glyphs in the rejected
macOS screenshot; hand-authored emoji, fixed icon sizing, and decorative glyphs are forbidden. If a
future icon is introduced, it must come from the active platform `QStyle` or a reviewed packaged
vector, keep a text menu equivalent, and pass the same light/dark/focus evidence. Every action has a
tooltip/status tip and appropriate shortcut. Library remains first so collapsing or hiding the
sidebar cannot remove its own recovery control. No destructive empty-trash shortcut exists.

The Library rows are navigation; the toolbar is an action surface. Note-specific toolbar commands
are visibly disabled outside the document view rather than pretending to operate on GitHub, Trash,
or Help. “Move to Trash” is distinct from the Library's “Trash” destination. Enabled toolbar buttons
must emit their shared `QAction` in every central view, and editing Search while another view is open
returns to **All notes** and shows the matching file list.

There is exactly one filled primary action per area:

- Save Changes in the document footer when dirty;
- Restore Selected in Trash;
- Prepare exact changes in GitHub;
- Save in a modal form.

Neutral actions use an outlined/flat hierarchy. Destructive actions name the outcome and use danger
color plus text; color is never their only signal.

All ordinary desktop action buttons use the same compact 28px content height as the toolbar controls;
their rendered border box is 30px at font scale 1.0. Document-footer Save/Revert, dialog
Create/Cancel, help actions, and quiet mode badges therefore share one vertical rhythm. Primary
actions differ through fill and weight, not by becoming physically larger. Form fields remain 36px
because they need a distinct editing target and must not force action bars to become oversized.
An active primary uses the theme accent fill. A disabled primary returns to the same neutral border,
surface, and muted text family as other disabled controls; it never retains a bright accent outline.
The read-only note-kind badge uses the same accent fill and inverse text as the active primary action,
at the same compact height. Its label semantics and lack of button behavior keep it read-only. These
states are token-derived in both Paper and Midnight.

## 6. Library and finding artifacts

The Library begins with the workspace name and “Local files” status. It is wide enough to show a
typical workspace name without clipping it as the only visible copy. New Note is always available in
the toolbar, File menu, standard shortcut, and empty state without consuming a large sidebar button.
Mode rows are
whole-row targets with quiet icons/text, a subtle hover surface, and an accent left indicator on the
selected row. Row height is a chosen 40px. Modes and their field
schemas come from one shared Python mode catalog projected from validated configuration; Qt and web
must not own divergent maps.

Search lives in the toolbar beside New Note, has an accessible “Search notes” name, clear button,
`Ctrl/Cmd+F`, and searches title, path, content, and tags. Result count and no-results text are visible
above the note tree inside Library. Normal browsing groups by first path segment. A non-empty search
flattens matches into directly visible, scrollable rows that show title and relative path; it never
reports “notes found” while hiding every match in collapsed groups. Selecting any result opens it in
the same editor. Whole-row selection and tooltips keep the complete path available.

Within the Library, **Views** and **Files** are the two children of a vertical splitter. Its visible
handle lets users shrink the mode list and move the file tree upward, or expand the views list when
custom modes are numerous. Both regions retain usable minimums and scroll internally; their
proportions persist in the workspace-local desktop state.

Changing selection while dirty invokes Save / Discard / Stay. Changing mode, refreshing, closing,
or opening Trash/GitHub/Help obeys the same guard.

## 7. Document editor and preview

The center header presents path context, a quiet kind badge, a large editable title, and explicit
dirty/saved/conflict state. It does not repeat status/tags forms that belong in the Inspector.

The document area has **Write** then **Preview** tabs. Write is the default for newly selected
artifacts. Markdown enables both tabs; plain text enables Write only. Code uses a monospace editor;
other modes use the platform writing font unless the user chooses source styling. The editor and
preview each consume the full available document body. The editable title and the complete tabbed
document surface retain a one-pixel strong-token boundary at rest in both themes. Focus strengthens
that boundary but is not the first moment at which a user can tell where an editable surface ends.

Chosen type values at font scale 1.0:

- title: 24px-equivalent, semibold;
- body/editor: 16px-equivalent;
- metadata/navigation: at least 13px-equivalent;
- editor line spacing: at least 1.45;
- preview content measure: approximately 72–76 characters with generous document margins.

`appearance.font_scale` is the editor text size: it changes note, code, and preview content without
resizing toolbar labels, navigation, dialogs, or action geometry. `appearance.interface_scale` is a
separate deliberate accessibility preference for application chrome and defaults to `1.0`. A 2.0
editor preference must therefore leave the compact toolbar and Settings dialog at their configured
interface scale.

The footer carries dirty state, word/character count, Revert, and Save Changes. Save uses the loaded
SHA-256. Conflict keeps the draft and explains reload/copy options; it never silently overwrites.

When no note exists or no result matches, the central surface shows an intentional empty state with
New Note, clear-search where applicable, and Help. It does not show a blank editor or a tiny
italic message in an unrelated panel.

## 8. Inspector and mode-specific fields

The Inspector is secondary and top-aligned. It includes kind (read-only), status, tags, file format,
relative path, and the active mode schema:

- task: priority and due date;
- code: language and source/related path;
- research: question and related project;
- note: no invented extra fields.

The relative path is visible; the absolute root is available only through a tooltip/details action,
not persistent status chrome or screenshots. Hiding the Inspector never loses edited values because
its widgets remain alive and save through the same application request.

## 9. Trash, GitHub, settings, and dialogs

Trash is a first-class central view with explanatory text, a readable entry list, Restore Selected,
and Permanently Empty Trash. Restore is the primary action. Empty-trash states the exact count,
defaults to Cancel, and has no shortcut. Corrupt trash is reported without deleting evidence.

GitHub is a reviewed publication view, not synchronization. It is directly reachable from the
toolbar and the Library. It is a flat two-pane workflow rather
than a sparse form above an unexplained blank box. The compact setup pane uses section headings and
spacing—not nested outlined group boxes—to let the user choose among any number of named destinations,
always show the resolved OWNER/REPO, directory, and base branch, and select one or more notes. A
destination's **Saved name** is only a local Scratchpad label and cannot alter its repository or
folder. A new destination starts with no repository or folder selected. Its suggested saved name
follows repository changes until the user deliberately edits it, after which the custom label is
preserved. Every destination picker renders `saved name — OWNER/REPO/folder`; repository root is a valid
target only when the user explicitly selects the item labeled **Repository root (explicit)**. Adding
or editing a destination makes that exact saved target active and opens **Send to GitHub** when
Settings closes. Existing rows can
be edited through the same API-backed chooser rather than being removed and recreated. The
dominant pane names the exact diff and owns all remaining space. The panes use a transparent,
resizable splitter gutter rather than a decorative vertical rule. **Prepare exact changes** is a
compact, content-sized action aligned with the setup content; it is not stretched into a full-column
banner. A single border may define an input, selection list, or diff viewport; decorative containers
must not create an outline around every subsection.
Preparing binds the preview and visibly repeats repository, folder, and every target file; a separate
Cancel-default confirmation repeats those exact values before creating a draft pull request.
When no destination exists, the blank selector is replaced by an explanatory empty state and a
Connect GitHub / Add Destination route. GitHub setup uses `gh auth` and authenticated `gh api`
requests to load accessible repositories, branches, and repository folders into selectors. Users do
not have to remember or type `OWNER/REPOSITORY`, branch names, remote directory paths, or local note
paths. The note chooser projects the current Scratchpad library as labeled multi-select rows with the
title primary and relative location secondary; selection remains visibly highlighted in both themes.
**Use selected note** replaces the shortcut selection with exactly the note open in the editor and is
idempotent. Direct interaction with the list remains the intentional way to select multiple notes.
Manually entering an identifier remains an Advanced/CLI escape hatch, not the primary GUI flow. Scratchpad
source remains in place, authentication stays delegated to GitHub CLI's credential handling, and no
credential field appears in `scratchpad.toml`.

Capture and Settings are bounded modal tasks. Each has a title, short explanation, aligned labels,
one primary Save/Create action, Cancel, logical focus order, and a body/table area that receives
elastic space. Settings first separates Guided from Advanced TOML. Guided then uses four native task
tabs: Appearance owns theme, independent editor/interface scales, modes, and categories; Shortcuts
owns command overrides; GitHub owns reviewed destinations; Catalogs owns index projections. No
heading may scroll away from unrelated content because there is no mixed all-settings scroller.
Advanced TOML remains an explicit escape hatch over the same validation/backup authority. Both tab
levels plus shortcut, destination, and projection tables have explicit Paper/Midnight surfaces.
Configuration tables hide decorative row-number headers, corner buttons, dense cell grids, and any
initial selection the user did not make.

## 10. Help, onboarding, and feedback

`F1` opens an in-app Getting Started surface. It covers:

- create, find, write/preview, and save;
- modes and portable source files;
- Trash and recovery;
- catalogs and README marker ownership;
- GitHub exact-preview promotion;
- root selection and local-only behavior;
- keyboard shortcuts and links to the packaged/user documentation.

Entering Getting Started always restores the Library so the selected “Getting Started” row plus
**All notes** and the mode rows remain the visible return path. A redundant page-level Back button is
not added while that navigation is present. Help must never become a full-window dead end whose only
exit is an undiscoverable menu or shortcut.

The empty workspace links to the same help content. About reports application/Python/Qt versions
without exposing personal paths.

The status bar uses bounded, actionable messages such as “Saved ideas/example.md” and “3 artifacts •
demo-scratchpad.” Persistent absolute paths are forbidden. Errors use titled dialogs with preserved
draft/recovery state. Success never relies only on color or transient animation.

## 11. Theme, tokens, typography, and focus

`desktop_design.py` is the only source-code owner of desktop color literals, `QPalette` construction,
and stylesheet generation. `QApplication.setPalette()` and `QApplication.setStyleSheet()` each have
one call site. The Paper and Midnight role palettes use a shared neutral/accent vocabulary:

- Paper: background `#f6f8fa`, surface `#ffffff`, raised `#eef1f5`, ink `#1f2328`, secondary
  `#57606a`, border `#d0d7de`, accent `#0969da`, danger `#cf222e`;
- Midnight: background `#0d1117`, surface `#161b22`, raised `#1c2330`, ink `#e6edf3`, secondary
  `#9aa7b8`, border `#2d3648`, accent `#4a9eff`, danger `#f85149`.

State additions such as focus, selection, editor surface, and success derive from named roles.
Widgets do not embed raw hex colors or maintain stale theme fragments. The active palette covers
windows, dialogs, scroll-area viewports, document and Settings tabs, configuration tables and headers,
menus, toolbars, inputs, editors, previews, disabled controls, selections, and tooltips. Switching
theme re-polishes existing top-level widgets. `system`,
`light`, and `dark` come from validated `scratchpad.toml`; system resolution uses the captured native
palette rather than the previously applied Scratchpad palette. Editor text and interface scales are
independent, as defined above. Popup menus and selector popups paint an opaque UI surface;
underlying labels must never show through their content.

Keyboard focus is visible with a high-contrast border/ring and state is never color-only. Disabled,
hovered, focused, selected, checked, dirty, error, and destructive states are visibly distinct in
both themes.

## 12. Accessibility and keyboard behavior

Every actionable widget has an accessible name; non-obvious controls also have accessible help.
Trees, lists, tabs, text editors, forms, menus, and dialogs retain native Qt semantics. Icon-only
controls always have tooltips. Focus can move directly to Library, artifact list, editor, and
Inspector through actions/shortcuts, matching the region model documented by Joplin.

Default portable shortcuts use `QKeySequence.StandardKey` where Qt supplies one. Chosen additional
defaults are F1 Help, `Ctrl/Cmd+Shift+F` Library focus, `Ctrl/Cmd+Alt+I` Inspector toggle, and
`Ctrl/Cmd+Shift+R` Reindex. Valid `scratchpad.toml` shortcut overrides are applied through one
resolver and reject conflicts instead of silently shadowing another command.

Tab order follows task order. Destructive empty-trash is reachable by keyboard but intentionally has
no accelerator. Screen-reader names never depend on placeholder text.

## 13. State, lifecycle, and external changes

The desktop state vocabulary is closed: welcome, loading, empty, no-results, selected-clean,
selected-dirty, saving, saved, conflict, external-change, trashed, restored, prepared, submitted,
diagnostic-ok, diagnostic-warning, and error. Each state has one visible text owner.

Refresh runs explicitly and after window activation. It preserves selection where safe and never
discards a dirty draft. Open File and Open Containing Folder are explicit external actions and use
the selected managed path. Layout state saves only after pending-change resolution.

## 14. Source boundaries and comments

- `desktop_design.py`: role tokens, geometry constants, theme resolution, and stylesheet generation;
- `mode_catalog.py`: shared mode vocabulary for Qt and web projections;
- `qt_panels.py`: focused unified Library, Editor, Inspector, Trash, and GitHub view components;
- `qt_actions.py`: reusable QAction, menu, toolbar, and shortcut projections;
- `desktop_commands.py`: the user-configurable command/shortcut inventory;
- `qt_help.py`: Getting Started and About surfaces;
- `qt_dialogs.py`: bounded capture/settings dialogs;
- `qt_workbench.py`: view orchestration over `ScratchpadApplication` only;
- `gui.py`: optional dependency boundary, root selection, settings, and process launch.

Comments explain ownership, safety, lifecycle, or non-obvious design constraints. They do not narrate
widget construction. Core/domain modules never import PySide6.

## 15. Automated and manual checks

Automated tests cover contract schema, source ownership, token tables and contrast, grid constants,
one theme owner, unified-sidebar splitter structure, editor dominance/floors, absence of dock
tabification, action/menu reuse, toolbar search and frequent-action ownership, one-primary hierarchy,
accessible names/help,
mode-catalog sharing, help content, dirty guards, status-path sanitization, complete theme switching,
multi-destination GitHub states, and layout persistence.

The following require a manual test record containing the source revision, Qt/Python/platform
versions, screen scale, theme, window size, command, screenshot, and result:

- hierarchy and writing focus read as intended;
- no clipping or overlap at 1040x680, 1220x780, 1440x900, and a large display;
- preview measure and typography are comfortable on real displays;
- keyboard traversal and assistive technology announce the intended regions/actions;
- light/dark focus, contrast, destructive hierarchy, and disabled states render correctly;
- macOS, Windows, and Linux native chrome remain coherent.

An offscreen screenshot is useful regression evidence, not proof of real-display quality. An
unavailable platform or assistive technology is an unknown, never a pass.
