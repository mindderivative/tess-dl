"""`tokenize` and `fold_ranges`: the tolerant lexer behind syntax coloring and folding."""

import time

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import tess_dl
from layouts import CORPUS, HEAD, OK_TEXTS, SOUP, files
from tess_dl import TokenKind, fold_ranges, tokenize

K = TokenKind


def kinds(text: str) -> list[tuple[str, str]]:
    return [(t.kind.value, t.text) for t in tokenize(text)]


def body(text: str) -> list[tuple[str, str]]:
    """The tokens of `text` written after a minimal metadata block."""
    return kinds(HEAD + text)[len(kinds(HEAD)) :]


def walk(entries):
    """Every Block and Property of a list of entries, in source order, into If, Else and For."""
    for entry in entries:
        if isinstance(entry, tess_dl.Block):
            yield entry
            yield from walk(entry.entries)
        elif isinstance(entry, tess_dl.Property):
            yield entry
        elif isinstance(entry, tess_dl.If):
            yield from walk(entry.body)
            yield from walk(entry.else_body or ())
        elif isinstance(entry, tess_dl.For):
            yield from walk(entry.body)


def tree_names(text: str) -> tuple[list[str], list[str]]:
    root = tess_dl.loads(text).root
    nodes = [root, *walk(root.entries)]
    blocks = [n.type for n in nodes if isinstance(n, tess_dl.Block)]
    keys = [n.key for n in nodes if isinstance(n, tess_dl.Property)]
    return blocks, keys


def token_names(text: str) -> tuple[list[str], list[str]]:
    tokens = tokenize(text)
    first = next(i for i, t in enumerate(tokens) if t.kind == K.BLOCK_NAME)
    return (
        [t.text for t in tokens if t.kind == K.BLOCK_NAME],
        [t.text for t in tokens[first:] if t.kind == K.KEY],
    )


def check_positions(text: str, tokens) -> None:
    """Each token is where it says, on one line, in order, and does not overlap the last."""
    lines = text.split("\n")
    lines[0] = lines[0].removeprefix("\ufeff")
    last = (0, 0)
    for t in tokens:
        line = lines[t.line - 1].removesuffix("\r")
        assert 1 <= t.start_col < t.end_col <= len(line) + 1, t
        assert line[t.start_col - 1 : t.end_col - 1] == t.text, t
        assert (t.line, t.start_col) >= last, t
        last = (t.line, t.end_col)


# ---- what each kind is


def test_a_file_is_colored_part_by_part():
    text = (
        "---\nTDL: 0.2\nName: Main  # n\n---\n"
        "Shell {\n  Edge: TOP\n  Text: Battery <| b.pct |>%\n"
        '  Color: rgba(0 0 0 0.5)\n  Mark: "a\\"b"\n  W: 50%, X: true, Y: Top_Bar, Z: DP-1\n}\n'
    )
    assert kinds(text) == [
        ("punctuation", "---"),
        ("key", "TDL"),
        ("punctuation", ":"),
        ("number", "0.2"),
        ("key", "Name"),
        ("punctuation", ":"),
        ("identifier", "Main"),
        ("comment", "# n"),
        ("punctuation", "---"),
        ("block_name", "Shell"),
        ("punctuation", "{"),
        ("key", "Edge"),
        ("punctuation", ":"),
        ("constant", "TOP"),
        ("key", "Text"),
        ("punctuation", ":"),
        ("text", "Battery"),
        ("slot_delimiter", "<|"),
        ("slot_text", " b.pct "),
        ("slot_delimiter", "|>"),
        ("text", "%"),
        ("key", "Color"),
        ("punctuation", ":"),
        ("function", "rgba"),
        ("punctuation", "("),
        ("number", "0"),
        ("number", "0"),
        ("number", "0"),
        ("number", "0.5"),
        ("punctuation", ")"),
        ("key", "Mark"),
        ("punctuation", ":"),
        ("string", '"a\\"b"'),
        ("key", "W"),
        ("punctuation", ":"),
        ("number", "50%"),
        ("punctuation", ","),
        ("key", "X"),
        ("punctuation", ":"),
        ("constant", "true"),
        ("punctuation", ","),
        ("key", "Y"),
        ("punctuation", ":"),
        ("identifier", "Top_Bar"),
        ("punctuation", ","),
        ("key", "Z"),
        ("punctuation", ":"),
        ("text", "DP-1"),
        ("punctuation", "}"),
    ]


def test_if_else_and_for_heads():
    assert body("S { If <| a |> { } Else { }\nFor i, x In <| xs |> Key <| i |> { } }") == [
        ("block_name", "S"),
        ("punctuation", "{"),
        ("keyword", "If"),
        ("slot_delimiter", "<|"),
        ("slot_text", " a "),
        ("slot_delimiter", "|>"),
        ("punctuation", "{"),
        ("punctuation", "}"),
        ("keyword", "Else"),
        ("punctuation", "{"),
        ("punctuation", "}"),
        ("keyword", "For"),
        ("identifier", "i"),
        ("punctuation", ","),
        ("identifier", "x"),
        ("keyword", "In"),
        ("slot_delimiter", "<|"),
        ("slot_text", " xs "),
        ("slot_delimiter", "|>"),
        ("keyword", "Key"),
        ("slot_delimiter", "<|"),
        ("slot_text", " i "),
        ("slot_delimiter", "|>"),
        ("punctuation", "{"),
        ("punctuation", "}"),
        ("punctuation", "}"),
    ]


def test_a_list_can_span_lines_and_a_slot_hides_its_quotes_braces_and_hashes():
    assert body("S { L: [a, 2,\n  'x'\n]\n T: <| {'a': '|>', 'b': #} |> }") == [
        ("block_name", "S"),
        ("punctuation", "{"),
        ("key", "L"),
        ("punctuation", ":"),
        ("punctuation", "["),
        ("identifier", "a"),
        ("punctuation", ","),
        ("number", "2"),
        ("punctuation", ","),
        ("string", "'x'"),
        ("punctuation", "]"),
        ("key", "T"),
        ("punctuation", ":"),
        ("slot_delimiter", "<|"),
        ("slot_text", " {'a': '|>', 'b': #} "),
        ("slot_delimiter", "|>"),
        ("punctuation", "}"),
    ]


def test_a_hash_inside_a_word_or_a_string_is_not_a_comment():
    assert body("S { A: a#b, B: '# x' # real\n}")[2:] == [
        ("key", "A"),
        ("punctuation", ":"),
        ("text", "a#b"),
        ("punctuation", ","),
        ("key", "B"),
        ("punctuation", ":"),
        ("string", "'# x'"),
        ("comment", "# real"),
        ("punctuation", "}"),
    ]


def test_columns_ignore_a_byte_order_mark_and_carriage_returns():
    tokens = tokenize("\ufeff---\r\nTDL: 0.2\r\n")
    positions = [(t.line, t.start_col, t.end_col) for t in tokens]
    assert positions == [(1, 1, 4), (2, 1, 4), (2, 4, 5), (2, 6, 9)]


def test_columns_count_characters_not_bytes():
    tokens = tokenize(HEAD + 'S { T: "\u00e9\U0001f600", U: 1 }')
    string = next(t for t in tokens if t.kind == K.STRING)
    number = tokens[-2]
    assert (string.start_col, string.end_col) == (8, 12)
    assert (number.kind, number.start_col) == (K.NUMBER, 17)


def test_a_kind_equals_its_string():
    assert tokenize("---\n---\n")[0].kind == "punctuation"


def test_a_list_inside_a_call_may_hold_commas_but_a_call_may_not():
    assert [k for k, _ in body("S { A: f([1, 2]) }") if k == "error"] == []
    assert [t for k, t in body("S { A: f(1, 2) }") if k == "error"] == [","]


# ---- broken text: tokens and error tokens, never an exception


@pytest.mark.parametrize(
    ("text", "bad"),
    [
        ('S { A: "open\n}', '"open'),
        ("S { A: <| x\n}", "<| x"),
        ("S { A: #fff\n}", "#fff"),
        ('S { A: "s" junk\n}', "junk"),
        ("S { A: a{b }", "{"),
        ("S { }\n}", "}"),
        ("S { 12: x }", "12:"),
        ("S { A: f(1, 2) }", ","),
    ],
)
def test_text_that_cannot_be_right_has_an_error_token(text, bad):
    errors = [t.text for t in tokenize(HEAD + text) if t.kind == K.ERROR]
    assert bad in errors, (text, errors)


def test_a_broken_file_still_gets_every_other_token():
    assert body('S {\n  A: "open\n  B: 2\n}') == [
        ("block_name", "S"),
        ("punctuation", "{"),
        ("key", "A"),
        ("punctuation", ":"),
        ("error", '"open'),
        ("key", "B"),
        ("punctuation", ":"),
        ("number", "2"),
        ("punctuation", "}"),
    ]


def test_unclosed_metadata_and_a_missing_first_fence_do_not_raise():
    assert tokenize("---\nTDL: 0.2\nS {\n") != []
    assert tokenize("S { A: 1 }\n")[0].kind == K.BLOCK_NAME
    assert tokenize("") == []
    assert tokenize("\n\n") == []


def test_deep_nesting_does_not_recurse():
    deep = 200_000
    text = HEAD + "S { A: " + "f(" * deep
    check_positions(text, tokenize(text))
    text = HEAD + "{" * deep + "[" * deep
    check_positions(text, tokenize(text))
    assert fold_ranges(text) == []


# ---- the tree agrees with the tokens


@pytest.mark.parametrize("text", OK_TEXTS, ids=range(len(OK_TEXTS)))
def test_a_valid_corpus_file_has_no_error_token_and_the_names_of_its_tree(text):
    tokens = tokenize(text)
    assert [t for t in tokens if t.kind == K.ERROR] == []
    check_positions(text, tokens)
    assert token_names(text) == tree_names(text)


@settings(max_examples=300, deadline=None)
@given(files())
def test_any_valid_file_has_no_error_token_and_the_names_of_its_tree(text):
    tokens = tokenize(text)
    assert [t for t in tokens if t.kind == K.ERROR] == []
    check_positions(text, tokens)
    assert token_names(text) == tree_names(text)


@settings(max_examples=400, deadline=None)
@given(st.one_of(SOUP, SOUP.map(lambda s: HEAD + "S {" + s), st.text(max_size=120)))
def test_any_text_gives_ordered_tokens_that_match_their_lines(text):
    check_positions(text, tokenize(text))
    for start, end in fold_ranges(text):
        assert 1 <= start < end


PIECES = st.sampled_from(
    [
        "{",
        "}",
        "[",
        "]",
        "(",
        ")",
        "<|",
        "|>",
        ":",
        ",",
        "#",
        " ",
        "\n",
        "'",
        '"',
        "\\",
        "A",
        "If",
        "Else",
    ]
    + ["For", "In", "Key", "1", "%", "f(", "x: ", "S {", "<| ", "-", "\r", "\ufeff", "\u00e9"]
)


@settings(max_examples=600, deadline=None)
@given(st.lists(PIECES, max_size=60).map("".join), st.booleans())
def test_text_built_from_the_language_s_own_pieces_is_tokenized_in_place(text, head):
    text = HEAD + text if head else text
    check_positions(text, tokenize(text))
    for start, end in fold_ranges(text):
        assert 1 <= start < end


def test_the_corpus_error_cases_tokenize_where_their_text_is():
    for path in sorted((CORPUS / "errors").glob("*.tdl")):
        text = path.read_bytes().decode("utf-8", errors="replace")
        check_positions(text, tokenize(text))


# ---- folding


def test_every_multi_line_block_folds_from_its_brace_to_its_close():
    text = HEAD + "Shell {\n  Monitor {\n    Name: M\n    Bar { }\n  }\n  Spacer { }\n}\n"
    assert fold_ranges(text) == [(5, 11), (6, 9)]


def test_an_if_else_pair_gives_two_ranges_that_meet_on_one_line():
    text = HEAD + "S {\n  If <| c |> {\n    A { }\n  } Else {\n    B { }\n  }\n}\n"
    assert fold_ranges(text) == [(5, 11), (6, 8), (8, 10)]


def test_braces_in_strings_slots_and_comments_do_not_fold():
    text = HEAD + 'S {\n  A: "{"\n  B: <| {{ |>\n  # }\n  C: x # {\n}\n'
    assert fold_ranges(text) == [(5, 10)]


def test_unbalanced_braces_fold_what_balances():
    assert fold_ranges(HEAD + "S {\n  A {\n    B: 1\n  }\n") == [(6, 8)]  # S never closes
    assert fold_ranges(HEAD + "S {\n  B: 1\n}\n}\n}\n") == [(5, 7)]  # stray closes
    assert fold_ranges("") == []


@settings(max_examples=300, deadline=None)
@given(files())
def test_folds_match_the_multi_line_blocks_of_the_tree(text):
    folds = set(fold_ranges(text))
    root = tess_dl.loads(text).root
    blocks = [root, *(n for n in walk(root.entries) if isinstance(n, tess_dl.Block))]
    for block in blocks:
        origin = block.origin
        if origin.end_line > origin.line:
            assert (origin.line, origin.end_line) in folds


# ---- speed


def test_a_file_of_thousands_of_lines_tokenizes_in_a_fraction_of_a_second():
    line = "    Label { Text: Battery <| battery.percent |>%, Color: rgba(0 0 0 0.5), W: 50% }\n"
    text = HEAD + "Shell {\n" + (line * 5000) + "}\n"
    start = time.perf_counter()
    tokenize(text)
    fold_ranges(text)
    assert time.perf_counter() - start < 2.0  # a loose guard; the real figure is far lower
