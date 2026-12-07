"""The edit and format calls fail only in the stated way, whatever text and arguments they get.

`TDLError` (a mistake in the text), `ValueError` (a refused edit or an argument of the wrong shape)
and `KeyError` (a key or path that is not there) and `IndexError` (an index out of range: `at`,
`with_child`, `without_child`, `move_child`) are the stated failures; anything else, an
`AttributeError` or a `TypeError` for example, is a bug.
"""

from hypothesis import given, settings
from hypothesis import strategies as st

import tess_dl
from layouts import OK_TEXTS, SOUP

STATED = (tess_dl.TDLError, ValueError, KeyError, IndexError)
WORDS = st.one_of(SOUP, st.sampled_from(["Name", "UID", "A", "Width", "Shell", "x: 1", "<| a |>"]))
INDEXES = st.one_of(st.none(), st.integers(-3, 40))


def attempt(call, *args):
    try:
        return call(*args)
    except STATED:
        return None


@settings(max_examples=300, deadline=None)
@given(st.sampled_from(OK_TEXTS), WORDS, WORDS, INDEXES, st.integers(-3, 400), st.integers(-3, 400))
def test_the_document_edits_fail_only_in_the_stated_way(text, key, value, index, start, end):
    doc = tess_dl.loads(text)
    attempt(doc.with_metadata, key, value)
    attempt(doc.without_metadata, key)
    attempt(doc.replace, start, end, value)
    attempt(doc.find, key)
    attempt(doc.at, (start % 7, end % 5))
    attempt(tess_dl.format_block, value)
    attempt(tess_dl.format, doc)
    root = doc.root
    attempt(root.with_property, key, value)
    attempt(root.without_property, key)
    result = attempt(root.with_child, value, index)
    attempt(root.without_child, 0 if index is None else index)
    attempt(root.move_child, 0, 0 if index is None else index)
    if result is not None:
        new_doc, child = result
        attempt(child.with_property, key, value)


@settings(max_examples=300, deadline=None)
@given(st.sampled_from(OK_TEXTS), WORDS, WORDS)
def test_the_slot_edits_fail_only_in_the_stated_way(text, slot, name):
    doc = tess_dl.loads(text)
    stack = [doc.root]
    while stack:  # every If and For of the file
        block = stack.pop()
        for entry in getattr(block, "entries", getattr(block, "body", ())):
            if isinstance(entry, tess_dl.If):
                attempt(entry.with_condition, slot)
            elif isinstance(entry, tess_dl.For):
                attempt(entry.with_items, slot)
                attempt(entry.with_key, slot)
                attempt(entry.with_variable, name)
                attempt(entry.with_variable, [name, name])
            if hasattr(entry, "entries") or hasattr(entry, "body"):
                stack.append(entry)
