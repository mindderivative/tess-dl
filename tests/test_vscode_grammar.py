"""The VS Code grammar and `tess_dl.tokenize` color the same things the same way.

`editors/vscode/scope-map.json` says which TextMate scope each `TokenKind` must get. For every
valid file (the corpus and the sample file) each token of `tess_dl.tokenize` must have that scope on
each of its characters in the grammar's output, and nothing may get an error scope. The Node test
`editors/vscode/test/drift.js` repeats this with vscode-textmate itself.
"""

import importlib.util
import json
from pathlib import Path

import pytest

from layouts import CORPUS
from tess_dl import tokenize
from textmate import Grammar

EDITOR = Path(__file__).resolve().parent.parent / "editors" / "vscode"
if not EDITOR.is_dir():  # the source distribution ships the tests but not the editor extension
    pytest.skip("editors/vscode is not in the source distribution", allow_module_level=True)
SAMPLES = sorted((EDITOR / "test" / "samples").glob("*.tdl"))
CORPUS_FILES = sorted(
    p
    for p in CORPUS.rglob("*.tdl")
    if p.parent.name not in {"errors", "edits"} and not p.name.endswith(".result.tdl")
)
FILES = [*SAMPLES, *CORPUS_FILES]
SCOPE_MAP = json.loads((EDITOR / "scope-map.json").read_text(encoding="utf-8"))
GRAMMAR = Grammar(json.loads((EDITOR / "syntaxes" / "tdl.tmLanguage.json").read_text("utf-8")))


def normalized(text: str) -> str:
    """The text as the tokenizer reads it: no byte-order mark, no `\\r` at a line end."""
    return "\n".join(line.removesuffix("\r") for line in text.removeprefix("\ufeff").split("\n"))


def mismatches(text: str) -> list[str]:
    text = normalized(text)
    scopes = GRAMMAR.tokenize(text)
    found = []
    for token in tokenize(text):
        if token.kind == "error":
            found.append(
                f"{token.line}:{token.start_col} tess_dl gives an error token {token.text!r}"
            )
            continue
        expected = SCOPE_MAP.get(token.kind.value)
        if expected is None:
            continue
        for column in range(token.start_col - 1, token.end_col - 1):
            have = scopes[token.line - 1][column]
            if not any(scope.startswith(expected) for scope in have):
                found.append(
                    f"{token.line}:{token.start_col} {token.kind.value} {token.text!r}: "
                    f"wants {expected}, the grammar gives {list(have)}"
                )
                break
    for number, line in enumerate(scopes, 1):
        for column, have in enumerate(line):
            if any(scope.startswith("invalid.illegal") for scope in have):
                found.append(f"{number}:{column + 1} the grammar marks this as an error: {have}")
                break
    return found


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_the_grammar_colors_every_token_as_tess_dl_reads_it(path):
    found = mismatches(path.read_bytes().decode("utf-8"))
    assert not found, "\n" + "\n".join(found[:25])


def test_every_kind_has_a_scope():
    from tess_dl import TokenKind

    assert set(SCOPE_MAP) == {kind.value for kind in TokenKind}


def test_the_grammar_file_is_what_the_builder_makes():
    path = EDITOR / "tools" / "build_grammar.py"
    spec = importlib.util.spec_from_file_location("build_grammar", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (EDITOR / "syntaxes" / "tdl.tmLanguage.json").read_text("utf-8") == module.render()


def test_a_missing_tel_grammar_is_ignored_and_a_slot_still_ends_at_its_first_close():
    scopes = GRAMMAR.tokenize("S { A: <| 'a|>b' |>, B: 1 }")
    # no `source.tel` is loaded: the quoted `|>` stays inside, the real one closes the slot
    line = "S { A: <| 'a|>b' |>, B: 1 }"
    close = line.rindex("|>")
    assert any(s.startswith("punctuation.section.embedded.end") for s in scopes[0][close])
    assert not any(s.startswith("punctuation.section.embedded.end") for s in scopes[0][14])


def test_the_vendored_tel_grammar_is_the_pinned_one():
    import hashlib

    pins = json.loads((EDITOR / "vendor.json").read_text("utf-8"))
    for name, pin in pins.items():
        data = (EDITOR / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == pin["sha256"], f"{name} is not {pin['commit']}"
        assert json.loads(data)["scopeName"] == "source.tel"
