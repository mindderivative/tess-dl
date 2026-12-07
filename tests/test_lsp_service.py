"""The language service (`tess_dl.lsp.service`): diagnostics, outline, folds, format, slots."""

import sys
import types

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from layouts import HEAD, SOUP
from tess_dl.lsp import service

BODY = """\
Shell {
  Monitor {
    Name: Main
    Bar {
      Name: Top_Bar
      Edge: TOP
    }
    If <| battery.low |> {
      Icon {
        Name: Warning
      }
    } Else {
      Icon {
        Name: Ok
      }
    }
  }
}
"""
GOOD = HEAD + BODY


def shape(symbols):
    return [(s.name, s.detail, shape(s.children)) for s in symbols]


# ---- diagnostics


def test_a_valid_file_has_no_diagnostic():
    assert service.diagnostics(GOOD) == []


def test_an_error_has_its_code_its_wording_and_its_place():
    text = HEAD + "Shell {\n  Width:\n}\n"
    (found,) = service.diagnostics(text)
    assert found.code == "tdl-unexpected-text"
    assert found.message.startswith("This property has no value.")
    assert found.range.start == service.Position(5, 8)
    assert found.source == "tess_dl" and found.severity == 1


def test_every_error_of_a_broken_file_is_listed_in_order():
    text = HEAD + 'Shell {\n  A: "open\n  B: 1\n  B: 2\n}\n}\n'
    codes = [d.code for d in service.diagnostics(text)]
    assert codes == ["tdl-unclosed-string", "tdl-duplicate-key", "tdl-unexpected-close"]


def test_a_place_with_no_width_covers_the_character_it_points_at():
    (found,) = service.diagnostics(HEAD + "Shell {\n  Width:\n}\n")
    assert found.range.end.character > found.range.start.character or (
        found.range.end.line > found.range.start.line
    )


def test_the_protocol_counts_utf16_units_not_characters():
    text = HEAD + 'Shell {\n  A: "\U0001f600\U0001f600", B: "x\n}\n'
    (found,) = service.diagnostics(text)
    assert found.code == "tdl-unclosed-string"
    # `  A: "` is 6 characters, two emoji 2 units each (+2), `", B: ` 6 more: the quote is at 16
    assert found.range.start == service.Position(5, 16)


def test_a_related_place_is_kept():
    text = HEAD + "Shell {\n  K: 1\n  K: 2\n}\n"
    (found,) = service.diagnostics(text)
    assert found.code == "tdl-duplicate-key"
    assert found.range.start.line == 6
    assert [r.range.start.line for r in found.related] == [5]


# ---- the slots (tess_el is optional)


def fake_tess_el(monkeypatch, diagnostics):
    module = types.ModuleType("tess_el")

    def analyze(text):
        return types.SimpleNamespace(diagnostics=diagnostics(text))

    module.analyze = analyze
    monkeypatch.setitem(sys.modules, "tess_el", module)
    monkeypatch.setattr(service, "_tel_module", False)


def test_without_tess_el_a_slot_is_not_checked(monkeypatch):
    monkeypatch.setitem(sys.modules, "tess_el", None)  # an import of it fails
    monkeypatch.setattr(service, "_tel_module", False)
    assert service.diagnostics(HEAD + "S { A: <| 1 + |> }\n") == []


def test_a_slot_mistake_from_tess_el_is_placed_inside_the_file(monkeypatch):
    item = types.SimpleNamespace(start=3, end=4, code="tel-bad", message="Bad.", hint="Fix it")
    fake_tess_el(monkeypatch, lambda text: [item])
    text = HEAD + "S { A: <| 1 + |> }\n"
    (found,) = service.diagnostics(text)
    # the slot text starts after `S { A: <|` (9 characters), the mistake is at its offset 3
    assert found.range.start == service.Position(4, 12)
    assert found.range.end == service.Position(4, 13)
    assert (found.code, found.source, found.message) == ("tel-bad", "tess_el", "Bad. (Fix it)")


def test_a_checker_that_raises_is_ignored(monkeypatch):
    def boom(text):
        raise RuntimeError("no")

    fake_tess_el(monkeypatch, boom)
    assert service.diagnostics(HEAD + "S { A: <| 1 |> }\n") == []


# ---- outline


def test_the_outline_nests_blocks_and_names_them():
    assert shape(service.document_symbols(GOOD)) == [
        (
            "Shell",
            "",
            [
                (
                    "Monitor",
                    "Main",
                    [
                        ("Bar", "Top_Bar", []),
                        ("If", "battery.low", [("Icon", "Warning", [])]),
                        ("Else", "", [("Icon", "Ok", [])]),
                    ],
                )
            ],
        )
    ]


def test_a_symbol_spans_its_head_to_its_closing_brace_and_selects_its_head():
    (shell,) = service.document_symbols(GOOD)
    assert shell.range == service.Range(service.Position(4, 0), service.Position(21, 1))
    assert shell.selection_range == service.Range(service.Position(4, 0), service.Position(4, 5))
    assert shell.kind == service.KIND_CLASS


def test_the_outline_exists_for_unclosed_and_broken_text():
    text = HEAD + "Shell {\n  Monitor {\n    Name: M\n    Bar { Edge: \n"
    assert shape(service.document_symbols(text)) == [
        ("Shell", "", [("Monitor", "M", [("Bar", "", [])])])
    ]
    assert service.document_symbols("}}} {{{") != []


# ---- folding


def test_a_fold_keeps_the_closing_brace_visible():
    # the Shell block: `{` on line 5, `}` on line 22 (1-based): fold 0-based lines 4..20
    folds = service.folding_ranges(GOOD)
    assert (4, 20) in folds
    assert (5, 19) in folds  # Monitor
    assert all(start < end for start, end in folds)


def test_a_block_with_nothing_between_its_braces_does_not_fold():
    assert service.folding_ranges(HEAD + "S {\n}\n") == []


# ---- formatting


def test_formatting_replaces_the_whole_document():
    text = HEAD + "Shell {   Width: 1,  Height: 2 }\n"
    (edit,) = service.format_edits(text)
    assert edit.range.start == service.Position(0, 0)
    assert edit.range.end == service.Position(5, 0)
    assert edit.new_text == HEAD + "Shell {\n  Width: 1\n  Height: 2\n}\n"


def test_a_document_already_in_the_canonical_layout_gets_no_edit():
    assert service.format_edits(GOOD) == []


def test_a_document_with_errors_is_not_formatted():
    assert service.format_edits(HEAD + "Shell {\n  A:\n}\n") == []


# ---- the slot under the cursor


def test_the_expression_up_to_the_cursor_is_found_inside_a_slot():
    text = HEAD + "S { A: <| battery.pe |> }\n"
    assert service.slot_before_cursor(text, 4, 9) == ""
    assert service.slot_before_cursor(text, 4, 20) == " battery.pe"
    assert service.slot_before_cursor(text, 4, 4) is None
    assert service.slot_before_cursor(text, 9, 0) is None


# ---- never raises


@settings(max_examples=300, deadline=None)
@given(st.one_of(SOUP, SOUP.map(lambda s: HEAD + "S {" + s), st.text(max_size=120)))
def test_no_function_raises_on_any_text(text):
    service.diagnostics(text)
    service.document_symbols(text)
    service.folding_ranges(text)
    service.format_edits(text)
    service.slot_before_cursor(text, 0, 0)


@pytest.mark.parametrize("text", ["", "\n", "\ufeff", "---", HEAD, "\ud800"])
def test_edge_texts(text):
    service.diagnostics(text)
    service.document_symbols(text)
    service.folding_ranges(text)
    service.format_edits(text)
