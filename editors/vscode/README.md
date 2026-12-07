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
says so once and highlighting still works. Command: `TDL: Restart the Language Server`.

### Completion and hover

They come from a schema export of the program that reads the file (TDL itself knows no key). A view
`*_View.tdl` uses `.tesserae/tess-ui-widget-schema.json` in the workspace folder (write it with
`tesserae schema --project`). Anything else needs the setting `tdl.schemas`, for example
`{"Shell_*.tdl": "shell-schema.json"}` with the file written by `tesserae-shell schema --out
shell-schema.json`. Without a schema nothing is completed.
