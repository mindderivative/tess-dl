"""Completion and hover from a schema (`tess_dl.lsp.completion`, `tess_dl.lsp.schema`).

The two small schemas below have the shape of the real exports (the shell's `schema --json` and
tess-ui's `tess-ui-widget-schema.json`), with a few blocks and keys.
"""

import json
import re
import sys
import types

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from layouts import HEAD, SOUP
from tess_dl.lsp import completion, schema, service

SHELL_EXPORT = {
    "schema_version": "1.60",
    "enums": {"Edge": ["TOP", "BOTTOM"]},
    "roots": {
        "Shell": {
            "doc": "The root block of a shell file.",
            "heads": ["Shell"],
            "keys": {},
            "allowed_children": ["Monitor"],
            "module_calls": False,
        },
        "Monitor": {
            "doc": "One monitor.",
            "heads": ["Monitor"],
            "keys": {"Name": {"kind": "name", "doc": "The monitor's name."}},
            "allowed_children": ["Bar"],
            "module_calls": False,
            "children_form": "direct",  # the export says so (the default would be `Children { }`)
        },
        "Bar": {
            "doc": "A bar.",
            "heads": ["Bar"],
            "keys": {
                "Name": {"kind": "name", "doc": "The unique name."},
                "Edge": {"kind": "enum", "enum": "Edge", "doc": "Where the bar sits."},
                "Auto_Hide": {"kind": "bool", "default": False, "doc": "Hide when idle."},
            },
            "style": {"Background": {"kind": "color", "doc": "The fill.", "tokens": ["color"]}},
            "allowed_children": ["Text"],
            "module_calls": True,
        },
    },
    "blocks": {
        "Text": {
            "doc": "A line of text.",
            "heads": ["Text"],
            "keys": {"Text": {"kind": "text_or_number", "doc": "What it shows."}},
            "style": ["Foreground"],
            "allowed_children": [],
            "module_calls": False,
        }
    },
    "tokens": {
        "color": {
            "surface": {
                "kind": "color",
                "ref": "$color.surface",
                "default": '"#12171D"',
                "doc": "The ground.",
            }
        },
        "space": {"gap": {"kind": "number", "ref": "$space.gap", "default": "8", "doc": "A gap."}},
    },
    "system_tokens": [
        {"name": "color.on_surface", "ref": "$color.on_surface", "kind": "color", "doc": "Text."}
    ],
    "modules": {
        "Clock": {
            "doc": "The time.",
            "params": {"format": {"type": "string", "kind": "string", "default": "%H:%M"}},
            "values": {
                "time_text": {"type": "string", "doc": "Now."},
                "entries": {
                    "type": "list",
                    "doc": "Rows.",
                    "fields": {"summary": {"type": "string", "doc": "One line."}},
                },
                "forecast": {
                    "type": "map",
                    "doc": "Day.",
                    "fields": {"high": {"type": "number", "doc": "Max."}},
                },
            },
        }
    },
    "scopes": {
        "density.compact": {"type": "number", "doc": "The compact density."},
        "event.key": {"type": "string", "doc": "The key."},
    },
}

UI_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "definitions": {
        "style": {
            "type": "object",
            "properties": {
                "corner_radius": {"type": "number", "description": "How round the corners are."},
                "flex_direction": {"enum": ["vertical", "horizontal"]},
                "wrap": {"type": "boolean"},
            },
        }
    },
    "allOf": [
        {
            "if": {"properties": {"widget": {"const": "Container"}}, "required": ["widget"]},
            "then": {
                "properties": {
                    "widget": {"type": "string"},
                    "name": {"type": "string", "description": "The node's name."},
                    "style": {"$ref": "#/definitions/style"},
                    "focus_group": {"enum": ["horizontal", "vertical", "both"]},
                    "children": {"type": "array", "items": {"$ref": "#"}},
                    "handlers": {"type": "object", "additionalProperties": {"type": "string"}},
                }
            },
        },
        {
            "if": {"properties": {"widget": {"const": "Button"}}, "required": ["widget"]},
            "then": {
                "properties": {
                    "widget": {"type": "string"},
                    "label": {
                        "anyOf": [{"type": "string"}, {"type": "string", "pattern": "<\\|"}],
                        "description": "The text.",
                    },
                    "variant": {"enum": ["filled", "outlined"], "default": "filled"},
                },
                "x-names": {"count": {"type": "number", "doc": "The count."}},
            },
        },
    ],
    "x-globals": {
        "density": {"type": "string", "doc": "The density."},
        "format_number": {"type": "function", "signature": "format_number(v, n)", "doc": "Round."},
    },
}

SHELL = schema.from_data(SHELL_EXPORT)
UI = schema.from_data(UI_SCHEMA)


def labels(items):
    return [item.label for item in items]


def at(text):
    """The text without the cursor marker `|` (not one of a slot's `<|` and `|>`) and the cursor
    where it was: (text, line, character)."""
    found = re.search(r"(?<!<)\|(?!>)", text)
    index = found.start()
    before = text[:index]
    line = before.count("\n")
    units = len(before.rsplit("\n", 1)[-1].encode("utf-16-le")) // 2
    return text[:index] + text[index + 1 :], line, units


def complete(text, which):
    return completion.completions(*at(text), which)


def hover(text, which):
    return completion.hover(*at(text), which)


# ---- the two readers


def test_the_shell_export_is_told_from_the_ui_schema_by_its_content():
    assert SHELL.name == "shell" and UI.name == "ui-widget"
    with pytest.raises(ValueError):
        schema.from_data({"nothing": 1})


def test_the_default_form_is_children_except_for_the_section_blocks():
    export = json.loads(json.dumps(SHELL_EXPORT))
    del export["roots"]["Monitor"]["children_form"]
    default = schema.from_data(export)
    assert default.resolve(["Shell", "Monitor", "Bar"]) is None  # Monitor holds a Children { }
    assert default.resolve(["Shell", "Monitor", "Children", "Bar"]).name == "Bar"
    assert default.resolve(["Shell", "Monitor"]).children == ()
    assert default.resolve(["Shell"]).children == ("Monitor",)  # Shell is a section block


def test_a_shell_block_with_module_calls_holds_its_blocks_in_children():
    assert SHELL.resolve(["Shell", "Monitor", "Bar"]).keys["Edge"].choices == ("TOP", "BOTTOM")
    children = SHELL.resolve(["Shell", "Monitor", "Bar", "Children"])
    assert children.children == ("Text", "Clock")  # the blocks it allows, then the shipped modules
    assert SHELL.resolve(["Shell", "Monitor", "Bar", "Style"]).keys["Background"].kind == "color"
    assert SHELL.resolve(["Shell", "Monitor", "Bar", "Text"]) is None  # not directly in a Bar
    assert SHELL.resolve(["Shell", "Bar"]) is None  # not directly in a Shell


def test_the_shell_export_keys_carry_their_kind_default_and_doc():
    key = SHELL.resolve(["Shell", "Monitor", "Bar"]).keys["Auto_Hide"]
    assert (key.kind, key.default, key.doc) == ("bool", "False", "Hide when idle.")


def test_a_module_is_a_block_with_its_params():
    clock = SHELL.blocks["Clock"]
    assert clock.keys["format"].default == "%H:%M" and clock.doc == "The time."


def test_a_module_names_what_its_slots_read_and_the_export_names_the_scopes():
    clock = SHELL.blocks["Clock"]
    assert clock.names["params.format"].default == "%H:%M"  # a param, typed
    assert clock.names["time_text"].kind == "string" and clock.names["time_text"].doc == "Now."
    assert clock.names["entries"].kind == "list"
    assert clock.names["entries[].summary"].doc == "One line."  # a list value's field
    assert clock.names["forecast.high"].kind == "number"  # a map value's field
    assert SHELL.global_names["density.compact"].kind == "number"  # a scope of the shell
    assert SHELL.global_names["event.key"].doc == "The key."


def test_the_ui_schema_writes_its_keys_title_case_and_its_objects_as_blocks():
    container = UI.blocks["Container"]
    assert set(container.keys) == {"Name", "Focus_Group"}
    assert container.keys["Focus_Group"].choices == ("horizontal", "vertical", "both")
    assert set(container.sub) == {"Style", "Children", "Handlers"}
    assert container.sub["Style"].keys["Corner_Radius"].doc == "How round the corners are."
    assert container.sub["Children"].children == ("Container", "Button")
    assert UI.blocks["Button"].keys["Label"].doc == "The text."
    assert UI.blocks["Button"].keys["Variant"].default == "filled"


def test_title_case():
    assert schema.title_case("corner_radius") == "Corner_Radius"
    assert schema.title_case("a11y") == "A11y"


def test_a_schema_file_is_read_from_disk(tmp_path):
    path = tmp_path / "ui.json"
    path.write_text(json.dumps(UI_SCHEMA))
    assert schema.load(path).name == "ui-widget"
    path.write_text("[]")
    with pytest.raises(ValueError):
        schema.load(path)


# ---- completion


def test_at_the_top_of_a_file_the_root_blocks_are_offered():
    assert labels(complete(HEAD + "|", SHELL)) == ["Shell", "Monitor", "Bar"]
    assert labels(complete(HEAD + "Con|", UI)) == ["Container"]


def test_inside_a_block_its_keys_sub_blocks_and_children_are_offered():
    text = HEAD + "Shell {\n  Monitor {\n    Bar {\n      |\n    }\n  }\n}\n"
    assert labels(complete(text, SHELL)) == ["Name", "Edge", "Auto_Hide", "Children", "Style"]
    inside = HEAD + "Shell {\n  Monitor {\n    |\n  }\n}\n"
    assert labels(complete(inside, SHELL)) == ["Name", "Bar"]


def test_a_prefix_narrows_and_a_key_already_written_is_not_offered_again():
    text = HEAD + "Shell { Monitor { Bar {\n  Name: a\n  Au|\n} } }\n"
    assert labels(complete(text, SHELL)) == ["Auto_Hide"]
    text = HEAD + "Shell { Monitor { Bar {\n  Name: a\n  |\n} } }\n"
    assert "Name" not in labels(complete(text, SHELL))


def test_an_item_says_what_it_inserts():
    (key,) = complete(HEAD + "Shell { Monitor { Bar { Edg| } } }\n", SHELL)
    assert (key.kind, key.insert_text, key.detail) == ("key", "Edge: ", "enum")
    (block,) = complete(HEAD + "Shell { Monitor { Bar { Chil| } } }\n", SHELL)
    assert (block.kind, block.insert_text) == ("block", "Children { }")


def test_the_choices_of_a_key_are_offered_after_its_colon():
    text = HEAD + "Shell { Monitor { Bar {\n  Edge: |\n} } }\n"
    assert labels(complete(text, SHELL)) == ["TOP", "BOTTOM"]
    assert labels(complete(HEAD + "Shell { Monitor { Bar { Edge: B| } } }\n", SHELL)) == ["BOTTOM"]
    assert labels(complete(HEAD + "Shell { Monitor { Bar { Auto_Hide: | } } }\n", SHELL)) == [
        "true",
        "false",
    ]
    assert complete(HEAD + "Shell { Monitor { Bar { Name: | } } }\n", SHELL) == []


def test_a_boolean_key_of_a_tess_ui_schema_offers_true_and_false():
    text = HEAD + "Container {\n  Style {\n    Wrap: |\n  }\n}\n"
    assert labels(complete(text, UI)) == ["true", "false"]


def test_an_if_or_for_body_offers_what_its_block_takes():
    text = HEAD + "Shell { Monitor { Bar {\n  If <| x |> {\n    |\n  }\n} } }\n"
    assert "Edge" in labels(complete(text, SHELL))


def test_nothing_is_offered_inside_a_block_the_schema_does_not_know_a_comment_or_a_slot():
    assert complete(HEAD + "Shell { Nope { | } }\n", SHELL) == []
    assert complete(HEAD + "Shell { # a com|ment\n}\n", SHELL) == []
    assert complete(HEAD + "Shell { Monitor { Bar { Name: <| a|b |> } } }\n", SHELL) == []
    assert complete(HEAD + 'Shell { Monitor { Bar { Name: "ab|c" } } }\n', SHELL) == []


def test_the_ui_schema_offers_children_and_style_keys():
    text = HEAD + "Container {\n  Children {\n    |\n  }\n}\n"
    assert labels(complete(text, UI)) == ["Container", "Button"]
    text = HEAD + "Container {\n  Style {\n    Corn|\n  }\n}\n"
    assert labels(complete(text, UI)) == ["Corner_Radius"]
    text = HEAD + "Button {\n  Variant: |\n}\n"
    assert labels(complete(text, UI)) == ["filled", "outlined"]


def test_the_cursor_position_is_counted_in_utf16_units():
    text = HEAD + 'Shell { Monitor { Bar { Name: "\U0001f600", Ed| } } }\n'
    assert labels(complete(text, SHELL)) == ["Edge"]


def test_a_theme_token_is_offered_after_a_dollar_to_a_key_that_takes_one():
    head = "Shell { Monitor { Bar { Style { Background: "
    both = labels(complete(HEAD + head + "| } } } }\n", SHELL))
    assert both == ["$color.surface", "$color.on_surface"]  # no plain choices for this key
    assert labels(complete(HEAD + head + "$color.on| } } } }\n", SHELL)) == ["$color.on_surface"]
    assert labels(complete(HEAD + head + "$sp| } } } }\n", SHELL)) == []  # not a group it takes
    assert complete(HEAD + "Shell { Monitor { Bar { Name: $|\n} } }\n", SHELL) == []


def test_hover_on_a_theme_token_gives_its_default_and_doc():
    text = HEAD + "Shell { Monitor { Bar { Style { Background: $color.%s } } } }\n"
    found = hover(text % "su|rface", SHELL)
    assert found.markdown == '**$color.surface** (color, default "#12171D")\n\nThe ground.'
    assert hover(text % "no|ne", SHELL) is None


def fake_tess_el(monkeypatch, complete=None):
    """A `tess_el` whose completions are recorded in `calls` and answer `complete`."""
    calls = []
    module = types.ModuleType("tess_el")

    def completions(text, names=()):
        calls.append((text, dict(names) if isinstance(names, dict) else list(names)))
        if complete is not None:
            return complete(text, names)
        return [types.SimpleNamespace(label="format_number", kind="function", detail="fn", doc="D")]

    module.completions = completions
    module.analyze = lambda text: types.SimpleNamespace(diagnostics=())
    monkeypatch.setitem(sys.modules, "tess_el", module)
    monkeypatch.setattr(service, "_tel_module", False)
    return calls


def test_a_slot_is_completed_by_tess_el_with_the_names_it_can_read(monkeypatch):
    calls = fake_tess_el(monkeypatch)
    found = complete(HEAD + "Button {\n  Label: <| co| |>\n}\n", UI)
    assert [(i.label, i.kind, i.detail, i.documentation) for i in found] == [
        ("format_number", "value", "fn", "D")
    ]
    text, names = calls[0]
    assert text == " co"  # the expression up to the cursor
    assert names["count"] == {"type": "number", "doc": "The count."}  # a name of the view
    assert names["density"] == {"type": "string", "doc": "The density."}  # a global name
    assert names["format_number"]["doc"] == "`format_number(v, n)`\n\nRound."  # signature first


def test_the_variables_of_the_enclosing_for_blocks_are_names_inside_their_body_only(monkeypatch):
    calls = fake_tess_el(monkeypatch)
    body = (
        "Container {\n  Children {\n    For i, x In <| xs |> Key <| i |> {\n"
        "      Button { Label: <| | |> }\n    }\n  }\n}\n"
    )
    complete(HEAD + body.replace("<| xs", "<| x|s"), UI)  # in the head: not yet visible
    complete(HEAD + body, UI)  # in the body: visible
    assert "i" not in calls[0][1] and "x" not in calls[0][1]
    assert {"i", "x"} <= set(calls[1][1])
    assert calls[1][1]["x"]["type"] == "loop variable"


def test_the_empty_slot_just_opened_is_completed_too(monkeypatch):
    calls = fake_tess_el(monkeypatch)
    text = HEAD + "Button { Label: <||> }\n"  # the editor closes the pair: the cursor is between
    completion.completions(text, 4, text.split("\n")[4].index("<|") + 2, UI)
    assert calls[0][0] == ""


def test_without_tess_el_or_when_it_fails_a_slot_gets_nothing(monkeypatch):
    monkeypatch.setitem(sys.modules, "tess_el", None)
    monkeypatch.setattr(service, "_tel_module", False)
    assert complete(HEAD + "Button { Label: <| co| |> }\n", UI) == []

    def boom(text, names):
        raise RuntimeError("no")

    fake_tess_el(monkeypatch, boom)
    assert complete(HEAD + "Button { Label: <| co| |> }\n", UI) == []


def test_hover_in_a_slot_asks_tess_el_with_the_names_and_maps_its_range(monkeypatch):
    calls = []
    module = types.ModuleType("tess_el")

    def hover(text, offset, names=()):
        calls.append((text, offset, dict(names)))
        return types.SimpleNamespace(start=1, end=6, text="**title**")

    module.hover = hover
    module.analyze = lambda text: types.SimpleNamespace(diagnostics=())
    monkeypatch.setitem(sys.modules, "tess_el", module)
    monkeypatch.setattr(service, "_tel_module", False)
    head = HEAD + "Button {\n  Label: <| title |>\n}\n"
    line = head.count("\n", 0, head.index("Label"))
    col = head.splitlines()[line].index("title") + 2
    found = completion.hover(head, line, col, UI)
    assert found is not None
    assert found.markdown == "**title**"
    base = head.splitlines()[line].index("<|") + 2
    assert (found.range.start.character, found.range.end.character) == (base + 1, base + 6)
    assert calls and calls[0][0] == " title " and calls[0][1] == col - base


# ---- hover


def test_hover_on_a_key_gives_its_kind_choices_and_doc():
    found = hover(HEAD + "Shell { Monitor { Bar { Ed|ge: TOP } } }\n", SHELL)
    assert found.markdown == "**Edge** (enum)\n\nOne of: `TOP`, `BOTTOM`\n\nWhere the bar sits."
    assert found.range.start.line == 4


def test_hover_on_a_block_name_gives_its_doc():
    found = hover(HEAD + "Shell { Monitor { Ba|r { } } }\n", SHELL)
    assert found.markdown == "**Bar**\n\nA bar."
    assert hover(HEAD + "Shell { Monitor { Bar { Name: a|b } } }\n", SHELL) is None
    assert hover(HEAD + "Shell { Nope { Na|me: 1 } }\n", SHELL) is None


# ---- never raises


@settings(max_examples=200, deadline=None)
@given(
    st.one_of(SOUP, SOUP.map(lambda s: HEAD + "Shell {" + s)),
    st.integers(-2, 12),
    st.integers(-2, 60),
)
def test_no_function_raises_for_any_text_or_position(text, line, character):
    for which in (SHELL, UI):
        completion.completions(text, line, character, which)
        completion.hover(text, line, character, which)
