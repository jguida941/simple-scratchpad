# Web workbench design contract

Status: normative for the maintained HTML, CSS, and JavaScript in
`src/simple_scratchpad/web_assets/`.

This document governs the complete browser interface. It is not a mood board.
The automated check inventory is `contracts/web-design.json`, and
`tests/test_web_design_contract.py` evaluates every source-level check. Visual and
interaction quality still require manual browser testing.

## 1. Public references

- [Notepad.js](https://notepad.js.org/) and its
  [maintained source](https://github.com/amitmerchant1990/notepad) supply the
  reference behavior for compact commands, generous editor padding, readable
  line length, focus-oriented writing, dark mode, keyboard operation, and
  grouped preferences. Scratchpad is not a visual clone and retains its larger
  local-file, Trash, modes, catalogs, and GitHub feature set.
- Joplin supplies the one-library-plus-editor region model and the requirement
  that hideable navigation remains recoverable.
- WAI-ARIA toolbar and tabs patterns govern keyboard semantics. WCAG 2.2
  governs focus, names, contrast, status, targets, and reduced motion.

Numeric values are Simple Scratchpad product choices unless a public platform or
accessibility standard requires them.

## 2. Product archetype and task order

The browser is a local note workbench, not a dashboard and not a settings app.
Its dominant task sequence is:

1. open or create a note;
2. find it by title, content, path, or tag;
3. write or preview in the dominant surface;
4. save, revert, move, attach, or move it to recoverable Trash;
5. optionally inspect an exact catalog or GitHub projection;
6. run maintenance only when needed.

The shell therefore has three persistent regions: one compact command bar, one
Library, and one dominant work surface. Trash and Send to GitHub replace the
work surface as bounded task views. Settings and capture are dialogs; they do
not become nested applications.

## 3. Compact command bar

- The bar is a chosen 48px high and remains one row.
- Search and frequent commands stay in that row. There is no ambiguous More
  menu hiding normal work.
- Commands use one coherent set of maintained stroke SVGs. They are not emoji,
  font glyphs, or copied brand artwork.
- Every icon-only command has an `aria-label` and matching native tooltip.
- Library, New, Save, Revert, Move, Trash, Send to GitHub, Refresh, and Settings
  remain reachable from the same stable toolbar owner.
- Disabled commands remain visible so their location does not move; disabled
  state is conveyed by semantics and appearance.

## 4. Library and responsive navigation

The Library owns workspace orientation, configured modes, result count, empty
and error states, and note selection. Search remains in the command bar; there
is no second search field or duplicate note list.

- Desktop Library width is a chosen 264px.
- Its mode labels come from `/api/v1/workspace`; JavaScript owns no duplicate
  mode-to-kind vocabulary.
- The persistent Library command toggles `aria-expanded`, an accessible name,
  and the drawer state together.
- Closing Library animates one bounded translate/opacity transition and never
  removes the recovery control. Reduced-motion preference collapses that
  transition.
- At 900px Library becomes an overlay drawer so the editor retains the
  viewport width. At 680px utility forms and settings rows become one column.
- The shell contains long Unicode names, paths, tags, and toolbar controls at a
  390px viewport without horizontal page scrolling. This requires browser
  verification in addition to source checks.

## 5. Dominant writing surface

The note is the main page. Chrome yields to it.

- The editor stage receives all flexible remaining height.
- Note text is centered at a chosen maximum of 78ch with tokenized 32px/24px
  top/side padding and 48px trailing space. Preview prose is capped at 76ch.
- Title, Write/Preview tabs, note details, path, and save state surround the
  editor without competing with it.
- Note details start collapsed. Status, tags, and mode-specific metadata are
  available without permanently narrowing the writing area.
- Markdown provides Write and Preview. Plain text provides Write. Code,
  research, and task fields come from the server-emitted mode schema.
- `appearance.font_scale` changes note and preview content only.
  `appearance.interface_scale` changes surrounding chrome independently.
- Editing is explicit Save/Revert. Dirty state blocks accidental navigation,
  refresh, and close. Save sends the loaded SHA-256 and preserves a conflicting
  draft instead of silently overwriting external changes.

## 6. Tokens, color, type, and spacing

Paper and Midnight share the accepted desktop UI roles:

- Paper: canvas `#f6f8fa`, surface `#ffffff`, hairline `#d0d7de`, ink
  `#1f2328`, accent `#0969da`, and selected surface `#ddeafb`.
- Midnight: canvas `#0d1117`, surface `#161b22`, hairline `#2d3648`, ink
  `#e6edf3`, accent `#4a9eff`, and selected surface `#1c2939`.

Raw colors occur only in auditable root token blocks. Components consume role
tokens. Spacing uses the 4px rhythm, borders are one hairline, and nesting stays
shallow. There are no decorative gradients, glass effects, arbitrary shadows,
or page-local palettes. Token pairs are mathematically contrast-tested;
rendered-pixel contrast remains a separate browser judgment.

The system sans stack owns interface copy. Note content uses the editor type
role; code may use the system monospace stack. Product, note, region, body, and
metadata tiers stay distinct. Placeholder text is never the only label.

## 7. Settings and configuration authority

Settings has one flat tablist: Appearance, Workspace, Shortcuts, GitHub,
Catalogs, and Advanced TOML. There is no Guided tab containing a second set of
peer tabs.

All tabs edit the same validated `scratchpad.toml` used by CLI and desktop.
The backend `ConfigStore` owns validation, backup, and atomic replacement.
JavaScript displays and submits values; it does not decide whether a mode,
shortcut, destination, or projection combination is valid.

Appearance separates editor size from interface scale. Workspace owns enabled
modes, default mode, and categories. Shortcuts exposes every supported command
and its platform default. GitHub owns reviewed destinations. Catalogs owns
marker-bounded projections. Advanced TOML remains available for exact source
control.

## 8. GitHub and catalog workflows

Send to GitHub is a reviewed publication flow, not a free-form path form:

- destinations are selected from saved, validated repository/branch/folder
  facts;
- one destination is rendered as a static summary, while multiple destinations
  use a native select;
- notes use explicit checkboxes with title and workspace-relative path;
- the exact target folder and diff are shown before submission;
- creating a draft pull request is a separate confirmation;
- Scratchpad source notes remain in the local workspace.

Catalog projections may update only their declared marker blocks. The web
adapter calls the same application authority as CLI and desktop, so it cannot
invent independent path, index, Trash, configuration, or publication rules.

## 9. Controls, dialogs, and feedback

Native controls are retained unless a custom primitive has a demonstrated need
and complete keyboard semantics. Interactive targets retain the chosen minimum
target token and visible focus ring. Every dialog references its visible
heading, has Cancel and one commit action, and returns focus through native
dialog behavior.

Selection, dirty, saving, saved, conflict, loading, empty, error, trashed,
restored, prepared, and submitted states have visible text. Toasts use polite
status semantics; blocking failures use alerts. Trash is recoverable, never
expires, and permanent emptying names the count and requires confirmation.

## 10. Source and data ownership

Frontend files are readable maintained source, never hand-minified output:

- `api.js` owns HTTP, request tokens, URL encoding, aborts, and normalized
  failures.
- `state.js` owns coherent editor and collection state.
- `render.js` owns safe DOM projection and performs no fetches.
- `app.js` owns orchestration and installs handlers once.

User and server data enters through `createElement` and `textContent`, never
`innerHTML`. Search is debounced by 250ms, aborts the previous request, and
admits only the newest response. Prettier and ESLint enforce maintained source
format. Comments explain ownership, safety, concurrency, or a non-obvious law;
they do not narrate syntax.

## 11. Security and failure behavior

The server binds to loopback and rejects non-loopback clients. Every mutation
carries the per-process request token. The shared application validates and
encodes managed paths; the web adapter never opens them directly. External
changes are detected by hashes. Abort is not presented as failure. Error output
is bounded and does not expose stack traces or absolute local paths.

## 12. Testing limits

Source checks cannot certify pixels or interaction. The following require a
manual browser test record with the source revision, browser version, viewport,
theme, command, and screenshot:

- hierarchy reads in orient/find/write/act order;
- no clipping or overlap at 1440, 900, 680, and 390px;
- Library closes and is recoverable by keyboard and pointer;
- keyboard traversal and dialog focus return;
- rendered contrast, focus visibility, and preview legibility;
- reduced-motion behavior.

An unavailable browser is untested, not a pass. A screenshot does not certify
behavior, and a passing source check does not certify visual quality.
