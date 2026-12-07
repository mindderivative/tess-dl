"""The schema readers and the language service survive a schema of any shape.

A schema file is written by another program and can be old, new or damaged. `from_data` may refuse
it with `ValueError` (that is its contract); nothing else may escape, and a schema it accepted must
not break completion or hover.
"""

import sys
import types

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from layouts import HEAD
from tess_dl.lsp import completion, schema, service
from test_lsp_completion import SHELL, UI

LEAVES = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-5, 5),
    st.text(max_size=8),
    st.sampled_from(["Shell", "Bar", "Children", "$color.x", "color", "direct", "children"]),
)
JSON = st.recursive(
    LEAVES,
    lambda inner: st.one_of(
        st.lists(inner, max_size=4),
        st.dictionaries(
            st.sampled_from(
                [
                    "schema_version",
                    "roots",
                    "blocks",
                    "modules",
                    "enums",
                    "tokens",
                    "system_tokens",
                    "heads",
                    "keys",
                    "style",
                    "allowed_children",
                    "module_calls",
                    "children_form",
                    "doc",
                    "kind",
                    "choices",
                    "enum",
                    "default",
                    "required",
                    "params",
                    "ref",
                    "allOf",
                    "definitions",
                    "if",
                    "then",
                    "properties",
                    "widget",
                    "const",
                    "children",
                    "$ref",
                    "type",
                    "description",
                    "anyOf",
                    "Shell",
                    "Bar",
                    "Name",
                    "name",
                    "style",
                ]
            ),
            inner,
            max_size=6,
        ),
    ),
    max_leaves=25,
)
SHELLISH = st.fixed_dictionaries(
    {"schema_version": st.just("1.60")},
    optional={
        "roots": JSON,
        "blocks": JSON,
        "modules": JSON,
        "enums": JSON,
        "tokens": JSON,
        "system_tokens": JSON,
    },
)
UIISH = st.fixed_dictionaries({"allOf": JSON, "definitions": JSON})
TEXTS = st.sampled_from(
    [
        HEAD + "Shell { Bar { Name: $co| } }\n",
        HEAD + "Shell {\n  |\n}\n",
        HEAD + "Bar {\n  Children {\n    |\n  }\n}\n",
        HEAD + "Shell { Bar { Style { Background: | } } }\n",
    ]
)


def cursor(text: str) -> tuple[str, int, int]:
    index = text.index("|")
    before = text[:index]
    return text.replace("|", "", 1), before.count("\n"), len(before.rsplit("\n", 1)[-1])


@settings(max_examples=400, deadline=None)
@given(st.one_of(JSON, SHELLISH, UIISH), TEXTS)
def test_a_schema_of_any_shape_is_refused_or_usable(data, text):
    try:
        found = schema.from_data(data) if isinstance(data, dict) else None
    except ValueError:
        return
    if found is None:
        return
    body, line, character = cursor(text)
    completion.completions(body, line, character, found)
    completion.hover(body, line, character, found)
    found.resolve(["Shell", "Bar", "Children"])


# ---- text built from the language's own pieces, at any position, with and without tess_el

PIECES = st.sampled_from(
    ["<|", "|>", "{", "}", "x: ", "For i In ", "Key ", "If ", "Else ", "\n", " ", "'", "$c", "\r"]
    + [
        "Bar ",
        "Shell ",
        "Children ",
        "Style ",
        "#",
        ",",
        "[",
        "]",
        "(",
        ")",
        "\U0001f600",
        "\u00e9",
    ]
)


def install_tess_el(monkeypatch, mode):
    """A stand-in for `tess_el` that is absent, raises or answers nonsense."""
    module = types.ModuleType("tess_el")
    junk = types.SimpleNamespace(start=-9, end=10**6, code=None, message=None, hint=None)

    def analyze(text):
        if mode == "raises":
            raise RuntimeError("no")
        return types.SimpleNamespace(diagnostics=[junk] if mode == "garbage" else [])

    def completions(text, names=()):
        if mode == "raises":
            raise RuntimeError("no")
        return [types.SimpleNamespace(label=None)] if mode == "garbage" else []

    module.analyze, module.completions = analyze, completions
    monkeypatch.setitem(sys.modules, "tess_el", None if mode == "absent" else module)
    monkeypatch.setattr(service, "_tel_module", False)


@settings(max_examples=300, deadline=None)
@given(
    st.lists(PIECES, max_size=40),
    st.integers(-2, 8),
    st.integers(-2, 80),
    st.sampled_from(["absent", "empty", "garbage", "raises"]),
)
def test_the_service_survives_any_built_text_position_and_tess_el(pieces, line, character, mode):
    with pytest.MonkeyPatch.context() as monkeypatch:
        install_tess_el(monkeypatch, mode)
        text = HEAD + "".join(pieces)
        service.diagnostics(text)
        service.document_symbols(text)
        service.folding_ranges(text)
        service.format_edits(text)
        service.slot_before_cursor(text, line, character)
        for which in (SHELL, UI):
            completion.completions(text, line, character, which)
            completion.hover(text, line, character, which)
