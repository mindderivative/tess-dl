# Changelog

All notable changes to the package. Versions follow [Semantic Versioning](https://semver.org); below
1.0 a minor version may break the API. The language version is separate and is 0.1 up to package 0.1.1 and 0.2 from package 0.2.0
here (`docs/versioning.md`).

## Unreleased

- Slot names from the shell's export: a module's `values` (a list value's fields as `entries[].summary`, a map's as `forecast.high`) and the top-level `scopes` (`density.*`, `event.*`, `caller.data`), read like tess-ui's `x-names` and `x-globals`.
- Docs: an Editor support section in the README and the docs index.
- Completion inside `<| |>` slots, through `tess_el.completions` when `tesserae-el` is installed: it is told the names the slot can read, which are the schema's global names, the names of the blocks the cursor is inside and the variables of the enclosing `For` blocks. The schema readers take them from `x-names` (per view) and `x-globals` of tess-ui's widget schema and from `values` (and the typed `params`) of a shell module; a schema without them still works.
- Docs: the hint column of the error table in `docs/language.md` now says what the errors say (five hints differed), and a test keeps the table and `errors.py` in step. The source distribution's tests skip the editor-extension tests, whose files it does not ship.
- Language server robustness and speed: a schema export of an unexpected shape is refused with `ValueError` (never `AttributeError`/`TypeError`), and a failing completion or hover request is logged and answered empty instead of stopping the server; the tokens of the last four texts are kept, so the diagnostics, outline, folds and completion of one edit tokenize it once, and a file is not tokenized at all for slot checks when `tess_el` is absent.
- Theme tokens in the language service: from the shell's export, completion offers `$color.surface` and the other tokens of the groups a key takes, and hover on a token gives its default and documentation.
- `benchmarks/bench.py` also times what an editor runs per keystroke (`tokenize`, `fold_ranges` and the language service on 100 KB to 400 KB files) and flags super-linear growth; the `Benchmark` workflow (started by hand, never part of a pull request) prints the report in its log.
- Completion and hover reach the editor: the language server answers `completion` and `hover`, finding the schema by the project's convention (views use `.tesserae/tess-ui-widget-schema.json`) or the setting `tdl.schemas` (`--root`, `--schema GLOB=FILE`); the shell's blocks follow its real rule (`Shell`, `Stylesheet`, ... write inner blocks directly, the others in `Children { }`).
- Added completion and hover to the language service from a schema: `tess_dl.lsp.schema` reads the shell's `schema --json` export and tess-ui's widget JSON Schema into one model (keys, kinds, choices, defaults, docs, inner blocks), and `tess_dl.lsp.completion` offers the keys, blocks and choices at the cursor and the documentation of the key or block under it, from the tokens, so it works on half-typed text.
- Added the language server: `tdl-language-server` / `python -m tess_dl.lsp` (pygls, optional extra `tesserae-dl[lsp]`; `tess_dl` itself stays dependency-free) with diagnostics, outline, folding and formatting over stdio, and a VS Code client in the extension that starts it with the project's Python (setting `tdl.languageServer.pythonPath`, default `python.defaultInterpreterPath`).
- The VS Code extension carries tess-el's TEL grammar (`source.tel`, vendored with a pinned hash) and embeds it in `<| |>` slots.
- Added a VS Code extension under `editors/vscode/`: syntax highlighting for `.tdl` files from a generated TextMate grammar that is tested against `tess_dl.tokenize` (the `.vsix` is built in CI and published only as a dev package to the Forgejo registry). `tokenize` now allows a `,` inside a list that is an argument of a call (`f([1, 2])` was wrongly an `error` token).
- Added the `Dev publish` workflow (dev versions of the package on the current minor line to the Forgejo registry).
- Added `tess_dl.lsp.service`, the language service behind the VS Code language server and the Tesserae editors: `diagnostics`, `document_symbols`, `folding_ranges`, `format_edits` and `slot_before_cursor`, on text, with LSP positions (UTF-16), no LSP library imported, never raising. When `tess_el` is installed its mistakes inside slots are reported too.
- Hover inside `<| |>` slots, through `tess_el.hover` when it provides one, with the same names as slot completion.
- The VS Code extension says what the language server is doing: a status bar item (on, starting, off by `tdl.languageServer.enable`, error), the output channel `TDL Language Server` with the interpreter, package versions and schema at start, and the command `TDL: Show Language Server Status`. For it, `python -m tess_dl.lsp --status [--root D] [--schema G=F] [--file F]` prints the versions and the schema that applies to the file as JSON, and works without pygls.
- The VS Code extension tells when a view `*_View.tdl` has no schema: the status bar reads `TDL: no schema`, a message once per session offers `Copy command` and `Generate schema`, and the command `TDL: Generate Project Schema` runs `tesserae schema --project` with the configured interpreter (only on click). README: run it first, and again after upgrading tesserae-ui.
- Added the `Pages` workflow (Forgejo): the MkDocs site is published to the local git-pages server, `main` at `http://phil.pages.home.arpa/tess-dl/` and each pull request as an expiring preview, with `mkdocs-pages.yml` setting the site URL. The GitHub Pages deploy is unchanged.
- Completion offers `true` and `false` after a boolean key of tess-ui's schema (`Resizable:`), as it already did for the shell's.
- The language server knows the views of a project (`*_View.tdl` under `--root`, `Views/` first): go to definition and hover on a node that calls a view, an error for a view that includes itself (`view Main includes itself (Main -> Main)`, also through other views), an error for a required param a call leaves out (`Stat: 'label' is required`), and a warning for a node that is neither a view nor a widget of the schema. Saving a view checks the other open ones again. `python -m tess_dl.lsp --status` reports `stale` (`views`, `tesserae-ui`) when the schema file is older than a view or the installed tesserae-ui, and the VS Code extension then offers once per session to run `tesserae schema --project` again.
- Added the `Agent docs` workflow and `tools/check_agent_docs.py`: CI fails when `AGENTS.md` is over 150 lines or 2,000 tokens, names a path that does not exist, carries a private address or token, or `CLAUDE.md` is not the one-line `@AGENTS.md` import.
- Docs: a page `Install from the local Forgejo` (releases and dev builds from the maintainer's Forgejo server, the token and `~/.netrc`, check, upgrade, back to PyPI) and a `Dev builds` section in `docs/versioning.md`.

## 0.2.1

- Added `tess_dl.tokenize(text)` and `tess_dl.fold_ranges(text)` (with `Token` and `TokenKind`): a tolerant lexer for syntax coloring and a list of foldable `{ … }` line ranges, for editors. They never raise on broken text. Additive; no language change (G39).
- Linux only for now; Windows and macOS are paused until the framework is stable and mature. CI already ran on Linux only; the package classifier now says `POSIX :: Linux`. No code change.

## 0.2.0

### Breaking: language 0.2 (G38)

- A slot is written `<| expression |>`; `{{ }}` is no longer a slot. `{{` in an unquoted value is
  `tdl-unexpected-text` with a hint. Files declare `TDL: 0.2`; `tess_dl.LANGUAGE_VERSION` is `"0.2"`.
  `tools/migrate_slots.py` rewrites 0.1 files (run it with `uv run --no-project --with
  tesserae-dl==0.1.1`). `If.with_condition`, `For.with_items` and `For.with_key` take the new form.
- `tdl-double-close` is removed: `}}` is two closing braces, and a slot may hold braces, so
  `<| {'a': {'b': 1}} |>` is one slot. 22 error codes still: `tdl-duplicate-variable` is new.
- `For` takes several loop variables, `For i, item In <| enumerate(items) |> Key <| item.id |> { }`:
  `For.variables` (a tuple; `For.variable` is the first), `with_variable("i, item")` or a sequence;
  `canonical()` writes a list for two or more names.

### Added

- Block edits: `Block.without_property(key)`, `Block.with_child(block_text, index=None)` (returns the
  new document and the new block), `Block.without_child(child)` and `Block.move_child(child, to)`.
  Comments, order and layout of everything untouched stay byte for byte; the reread result is
  checked. Errors in `block_text` carry origins inside the text.
- `Block.index_path` (also on `If` and `For`) and `Document.at(index_path)`: an address by position
  that survives edits, for blocks without a `Name:`.
- 12 new edit cases in the corpus (`without_property`, `with_child`, `without_child`, `move_child`;
  G35).
- `If.with_condition(slot_text)`, `For.with_items(slot_text)`, `For.with_key(slot_text)` and
  `For.with_variable(name)`: replace a slot or the loop variable in place (G37). The slot is given with
  its braces; errors in it carry origins inside the text. `with_variable` does not rename references
  in slots. Only the named bytes change and every `index_path` stays valid. 9 new corpus edit cases;
  edits inside an `Else` are tested.
- The formatter: `format_block(text)` (one block, as a string) and `format(document)` (a new
  `Document`), writing the canonical layout of `docs/api.md` (G36): two spaces a level, one entry per
  line, comments and blank lines kept, values written as they were. Idempotent; the result is
  reread and must hold the same content and comments.

## 0.1.1

### Breaking: the import name is `tess_dl`

The package is now imported as `tess_dl`, to avoid a clash with another project's top-level `tdl`.
The PyPI name is unchanged (`pip install tesserae-dl`). To migrate, change `import tdl` to
`import tess_dl` and `tdl.` to `tess_dl.` (or `import tess_dl as tdl`). There is no `tdl` alias.

Unchanged: the error codes (`tdl-unclosed-block` and the rest), the `.tdl` file extension and the
language itself. The hint of `tdl-unsupported-version` now says to use a newer `tesserae-dl`.

## 0.1.0

The first release: everything in the first-slice plan, steps 1 to 8.

### The language

- A file is a metadata block (`TDL:`, `Name:` and other keys) and exactly one root block. Blocks,
  properties, `If`/`Else`/`For`, comments, and the values word, string, number, percentage, call,
  list, `{{ slot }}` and template. The reference is `docs/language.md`; the 32 decisions behind it
  are in `docs/decisions.md`.
- 22 error codes with a plain message, a hint and a position (18 language codes and four for
  what the library will not read: `tdl-too-large`, `tdl-too-deep`, `tdl-unsupported-version`,
  `tdl-bad-encoding`).

### The library

- `loads`, `load`, `parse`, `dumps`, `dump`. `parse` never raises for a syntax error: it returns the
  best tree it could build and every error found, in source order, up to 50.
- A lossless tree: `Document`, `Metadata`, `Block`, `Property`, `If`, `For`, `Comment` and the value
  classes, immutable and carrying where they came from. `dumps(loads(text)) == text`, byte for byte:
  comments, blank lines, indentation, `\n` and `\r\n` per line, a byte-order mark and a missing
  final newline are all kept.
- Edits that change only the bytes they name: `Document.with_metadata`, `without_metadata`,
  `replace` and `Block.with_property`, and `Document.find` for a dotted path of `Name:` values. An
  edit that would break the file raises and returns nothing.
- `Limits`: 1 MiB of text, 50 errors, 64 levels of nesting.
- Python 3.14 or later, no dependencies, typed (`py.typed`).

### The conformance corpus

- `tests/corpus/`: 54 valid files with their normalised content, 57 files with errors and their
  positions, 13 edits with their results. It ships in the source distribution.

### Measured

- A 100 KB file reads in 13 ms and a file at the 1 MiB limit in 140 ms; time grows linearly, and no
  input built to be slow (`benchmarks/bench.py`) is super-linear. See `docs/benchmarks.md`.

### Not in this release

- Checking keys or types against a schema, and anything that knows what a block means: that is the
  program that reads the file.
- Building a tree in code and formatting it, `canonical()` on such a tree, `to_data()`, a command
  line, a TextMate grammar and a language server (`docs/api.md`, open questions).
- `Block.properties`, `Block.blocks`, `Block.get`, `Block.walk` and `Document.imports`, listed in
  `docs/api.md` but in no step of the first slice.
