"""The schema readers and the language service survive a schema of any shape.

A schema file is written by another program and can be old, new or damaged. `from_data` may refuse
it with `ValueError` (that is its contract); nothing else may escape, and a schema it accepted must
not break completion or hover.
"""

from hypothesis import given, settings
from hypothesis import strategies as st

from layouts import HEAD
from tess_dl.lsp import completion, schema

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
