# TDL for VS Code

Syntax highlighting for `.tdl` files, the data language of the Tesserae projects (language 0.2).

- The grammar `syntaxes/tdl.tmLanguage.json` is **generated** by `tools/build_grammar.py` (edit the
  builder, then run it; CI fails when the file is out of date).
- It colors exactly what `tess_dl.tokenize` reads. `scope-map.json` names the TextMate scope of each
  token kind; `tests/test_vscode_grammar.py` (a small TextMate interpreter) and `test/drift.js`
  (vscode-textmate, the engine VS Code uses) check every valid corpus file and the sample file against
  it, so the two cannot drift apart.
- Scopes are standard TextMate names, so any theme colors them. A call name, a bare name and
  unquoted text carry `meta.*` scopes: themes leave them as default text (the Code Editor spec's rule).
- A slot `<| expression |>` is an embedding point: the expression gets `meta.embedded.expression.tdl`
  and includes `source.tel`, the TEL grammar of tess-el, which ships in this extension as
  `syntaxes/tel.tmLanguage.json` (vendored: `vendor.json` pins its source commit and sha256, and a
  test fails when the file and the pin differ). Without that file the slot text is plain and still ends
  at the first `|>` outside a quoted string.

| tess_dl token kind | Scope |
|---|---|
| block_name | `entity.name.type.block.tdl` |
| key | `support.type.property-name.tdl` |
| keyword | `keyword.control.tdl` |
| string | `string.quoted.double.tdl` / `string.quoted.single.tdl` |
| number | `constant.numeric.tdl` |
| constant | `constant.language.tdl` |
| identifier, text, function | `meta.identifier.tdl`, `meta.text.tdl`, `meta.function-call.tdl` |
| comment | `comment.line.number-sign.tdl` |
| punctuation | `punctuation.*.tdl` |
| slot_delimiter / slot_text | `punctuation.section.embedded.{begin,end}.tdl` / `meta.embedded.expression.tdl` |
| error | `invalid.illegal.*.tdl` |

## Install

CI builds `tesserae-tdl.vsix` (the `VS Code extension` workflow keeps it as an artifact). Install it
by hand: `code --install-extension tesserae-tdl.vsix`. Nothing is published to the Marketplace.

## Language server

The extension starts `python -m tess_dl.lsp` (the `tesserae-dl[lsp]` Python package) for diagnostics
(the same errors and wording as `tess_dl.parse`), an outline, folding and formatting. It uses the
interpreter in the setting `tdl.languageServer.pythonPath`, else the Python extension's
`python.defaultInterpreterPath`, else `python3`. If that interpreter lacks the package the extension
says so once and highlighting still works. Commands: `TDL: Restart the Language Server` and
`TDL: Show Language Server Status`.

### Is it running?

The status bar shows `TDL` with a check (running), a spinner (starting), a crossed circle (off: the
setting `tdl.languageServer.enable` is false) or an error mark (the package is missing or the server
did not start). Click it, or run `TDL: Show Language Server Status`: the output channel `TDL Language
Server` then lists the interpreter, the versions of `tesserae-dl`, `pygls` and `tesserae-el`, the
active file, the schema file that applies to it (and what it reads) and why completion is empty when
it is. The same report is written when the server starts. Without `tesserae-el` the slots `<| |>`
are neither checked nor completed.

A view `*_View.tdl` needs the project schema first: run `tesserae schema --project` once in the
project folder (again after upgrading tesserae-ui). When a view is open and the file is missing, the
status bar reads `TDL: no schema` and a message says so once, with `Copy command` and `Generate
schema` buttons. The button and the command `TDL: Generate Project Schema` run `python -m tess_ui
schema --project` with the configured interpreter in the workspace folder, only when you click.

### Views that call views

In a project of views (the folder the server starts in, `*_View.tdl` anywhere under it, `Views/`
first) a node `Stat { }` calls `Stat_View.tdl`. The server reads those files (it never runs them):

- Go to Definition (F12, Ctrl+click) on the node's name opens the view's file; hovering shows its
  file and params.
- A view that includes itself, alone or through others, is an error on the call:
  `view Main includes itself (Main -> Main)`, `view A includes itself (A -> B -> A)`.
- A call that leaves out a param its view marks `Required: true` (or lists in `Params: [Title]`)
  is an error: `Stat: 'label' is required`.
- With a schema applied, a node that is neither a view of the project nor a widget of the schema
  is a warning (`unknown view or widget 'Buton'`).
- The other open views are checked again when a view is saved.

When a view of the project or the installed tesserae-ui is newer than `.tesserae/tess-ui-widget-schema.json`,
one message per session offers to run `tesserae schema --project` again (button `Generate schema`).

If completion shows only words from the file, the server is off or no schema applies: VS Code's own
word suggestions are not from TDL.

### Completion and hover

They come from a schema export of the program that reads the file (TDL itself knows no key). A view
`*_View.tdl` uses `.tesserae/tess-ui-widget-schema.json` in the workspace folder (write it with
`tesserae schema --project` once in the folder; the status command names the file it looks for and
says when it is missing). Anything else needs the setting `tdl.schemas`, for example
`{"Shell_*.tdl": "shell-schema.json"}` with the file written by `tesserae-shell schema --out
shell-schema.json`. Without a schema nothing is completed.
