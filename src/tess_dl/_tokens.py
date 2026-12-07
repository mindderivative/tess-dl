"""A tolerant lexer for syntax coloring and block folding (public: `tokenize`, `fold_ranges`).

Unlike `parse`, this reads any text and never raises: a broken file gives tokens, with `error`
tokens where the text cannot be right. It is lexical only. It checks no key, type or duplicate, and
it does not build a tree. Every token sits on one line; whitespace has no token.
"""

import re
from enum import StrEnum
from typing import NamedTuple


class TokenKind(StrEnum):
    """What a token is, for coloring. A member equals its string, so `kind == "key"` works."""

    BLOCK_NAME = "block_name"  # the head word of a block: Shell, Monitor, Children
    KEY = "key"  # the word before `:` (in a block or in the metadata)
    KEYWORD = "keyword"  # If, Else, For, and In, Key inside a For head
    STRING = "string"  # "…" or '…', quotes included
    NUMBER = "number"  # 16, -4, 0.9, 50%
    CONSTANT = "constant"  # true, false, null and ALL_CAPS words: TOP, EXPAND
    IDENTIFIER = "identifier"  # any other single name: Top_Bar, a For variable
    TEXT = "text"  # other unquoted text: Hello world, DP-1, 16px
    FUNCTION = "function"  # the name of a call: rgba in rgba(0 0 0 0.5)
    COMMENT = "comment"  # from # to the end of the line
    PUNCTUATION = "punctuation"  # { } [ ] ( ) : , and the --- lines of the metadata
    SLOT_DELIMITER = "slot_delimiter"  # <| and |>
    SLOT_TEXT = "slot_text"  # what lies between them; opaque here (it is TEL's)
    ERROR = "error"  # text that cannot be right where it stands


class Token(NamedTuple):
    """One token. `line` and `start_col` are 1-based as in `Origin`; `end_col` is the column after
    the last character, so `line_text[start_col - 1 : end_col - 1] == text`. Columns count
    characters. A byte-order mark and a line's `\\r` are not counted."""

    kind: TokenKind
    line: int
    start_col: int
    end_col: int
    text: str


_WS = re.compile(r"[ \t\r]*")
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_CALL = re.compile(r"[A-Za-z][A-Za-z0-9_]*\(")
_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?|[0-9]+%")
_CONSTANT = re.compile(r"[A-Z][A-Z0-9_]*|true|false|null")
_FENCE = re.compile(r"---[ \t]*")
_DOUBLE = re.compile(r'"(?:[^"\\]|\\.)*"')
_SINGLE = re.compile(r"'(?:[^'\\]|\\.)*'")
_SLOT_BODY = re.compile(r"""(?:[^'"|]+|\|(?!>)|'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")*""")
_RUN_END = re.compile(r"[{,}]|<\||[ \t]#")
_RUN_END_LIST = re.compile(r"[{,}\]]|<\||[ \t]#")
_GARBAGE = re.compile(r"[^ \t\r,{}]+")
_GARBAGE_LIST = re.compile(r"[^ \t\r,{}\]]+")
_ARGUMENT = re.compile(r"""[^ \t\r,)(\[\]{#"'<]+|<(?!\|)""")
_COMMENT_START = re.compile(r"[ \t]#")
_AFTER_HASH = frozenset({" ", "\t", ""})  # what may follow a `#` that starts a comment
_HEADER_KEYWORDS = frozenset({"If", "For", "Else"})
_FOR_KEYWORDS = frozenset({"In", "Key"})


def _classify(text: str) -> TokenKind:
    if _NUMBER.fullmatch(text):
        return TokenKind.NUMBER
    if _CONSTANT.fullmatch(text):
        return TokenKind.CONSTANT
    if _NAME.fullmatch(text):
        return TokenKind.IDENTIFIER
    return TokenKind.TEXT


def _skip(line: str, pos: int) -> int:
    """The position after the spaces, tabs and carriage returns that start at `pos`."""
    match = _WS.match(line, pos)
    return match.end() if match else pos


class _Scanner:
    """One pass over the text; collects the tokens and the fold ranges together."""

    def __init__(self) -> None:
        self.tokens: list[Token] = []
        self.folds: list[tuple[int, int]] = []
        self.stack: list[tuple[str, int]] = []  # open `{` and `[`, with the line they opened on
        self.ln = 0
        self.line = ""

    def emit(self, kind: TokenKind, start: int, end: int) -> None:
        self.tokens.append(Token(kind, self.ln, start + 1, end + 1, self.line[start:end]))

    def scan(self, text: str) -> None:
        metadata = 0  # 0: first line not seen, 1: inside the metadata block, 2: past it
        for ln, line in enumerate(text.split("\n"), 1):
            if line.endswith("\r"):
                line = line[:-1]
            if ln == 1 and line.startswith("\ufeff"):
                line = line[1:]
            self.ln = ln
            self.line = line
            if metadata == 0:
                metadata = 1 if _FENCE.fullmatch(line) else 2
                if metadata == 1:
                    self.emit(TokenKind.PUNCTUATION, 0, 3)
                    continue
            elif metadata == 1:
                if _FENCE.fullmatch(line):
                    self.emit(TokenKind.PUNCTUATION, 0, 3)
                    metadata = 2
                else:
                    self.metadata_line()
                continue
            self.body_line()

    # ---- the metadata block: `Key: value`, comments, blank lines

    def metadata_line(self) -> None:
        line = self.line
        n = len(line)
        pos = _skip(line, 0)
        if pos >= n:
            return
        if line[pos] == "#":
            self.emit(TokenKind.COMMENT, pos, n)
            return
        key = _NAME.match(line, pos)
        colon = _skip(line, key.end()) if key else pos
        if key is None or line[colon : colon + 1] != ":":
            self.emit(TokenKind.ERROR, pos, len(line.rstrip(" \t")))
            return
        self.emit(TokenKind.KEY, pos, key.end())
        self.emit(TokenKind.PUNCTUATION, colon, colon + 1)
        pos = _skip(line, colon + 1)
        if pos >= n:
            return
        char = line[pos]
        if char == '"' or char == "'":
            pos = self.string(pos)
        elif char == "#" and line[pos + 1 : pos + 2] not in _AFTER_HASH:
            self.emit(TokenKind.ERROR, pos, len(line.rstrip(" \t")))
            return
        elif char != "#":
            hit = _COMMENT_START.search(line, pos)
            stop = n if hit is None else hit.start()
            word = line[pos:stop].rstrip(" \t")
            self.emit(_classify(word), pos, pos + len(word))
            pos = stop
        pos = _skip(line, pos)
        if pos < n:
            if line[pos] == "#":
                self.emit(TokenKind.COMMENT, pos, n)
            else:
                self.emit(TokenKind.ERROR, pos, len(line.rstrip(" \t")))

    # ---- the root block and everything inside it

    def body_line(self) -> None:
        line = self.line
        n = len(line)
        stack = self.stack
        pos = 0
        header = False  # inside the head of an If, For or Else, up to its `{`
        junk = False  # a value just ended: only `,`, `}` or a comment may follow
        while True:
            pos = _skip(line, pos)
            if pos >= n:
                return
            char = line[pos]
            if stack and stack[-1][0] == "[":
                if char == ",":
                    self.emit(TokenKind.PUNCTUATION, pos, pos + 1)
                    pos += 1
                    continue
                if char == "]":
                    self.emit(TokenKind.PUNCTUATION, pos, pos + 1)
                    stack.pop()
                    pos += 1
                    continue
                if char == "}":
                    while stack and stack[-1][0] == "[":  # a `}` closes the lists it reaches
                        stack.pop()
                elif char == "#" and line[pos + 1 : pos + 2] in _AFTER_HASH:
                    self.emit(TokenKind.COMMENT, pos, n)
                    return
                else:
                    pos = self.value(pos, True)
                    continue
            if char == "#":
                self.emit(TokenKind.COMMENT, pos, n)
                return
            if junk and char not in ",{}":
                pos = self.garbage(pos)
                continue
            if char == ",":
                self.emit(TokenKind.PUNCTUATION, pos, pos + 1)
                junk = False
                pos += 1
                continue
            if char == "{":
                self.emit(TokenKind.PUNCTUATION, pos, pos + 1)
                stack.append(("{", self.ln))
                header = junk = False
                pos += 1
                continue
            if char == "}":
                if stack:
                    self.emit(TokenKind.PUNCTUATION, pos, pos + 1)
                    _, opened = stack.pop()
                    if self.ln > opened:
                        self.folds.append((opened, self.ln))
                else:
                    self.emit(TokenKind.ERROR, pos, pos + 1)
                junk = False
                pos += 1
                continue
            if char == "<" and line.startswith("<|", pos):
                pos = self.slot(pos)
                continue
            word = _NAME.match(line, pos)
            if word is None:
                pos = self.garbage(pos)
                continue
            text = word.group()
            end = word.end()
            if header:
                self.emit(
                    TokenKind.KEYWORD if text in _FOR_KEYWORDS else TokenKind.IDENTIFIER, pos, end
                )
                pos = end
                continue
            if text in _HEADER_KEYWORDS:
                self.emit(TokenKind.KEYWORD, pos, end)
                header = True
                pos = end
                continue
            after = _skip(line, end)
            following = line[after : after + 1]
            if following == ":":
                self.emit(TokenKind.KEY, pos, end)
                self.emit(TokenKind.PUNCTUATION, after, after + 1)
                depth = len(stack)
                pos = _skip(line, after + 1)
                if pos < n:
                    pos = self.value(pos, False)
                junk = len(stack) == depth
                continue
            self.emit(TokenKind.BLOCK_NAME if following == "{" else TokenKind.IDENTIFIER, pos, end)
            pos = end

    def garbage(self, pos: int) -> int:
        """Text that cannot start or follow anything here: one error token."""
        line = self.line
        char = line[pos]
        if char == '"' or char == "'":
            end = (_DOUBLE if char == '"' else _SINGLE).match(line, pos)
            stop = end.end() if end else len(line)
        else:
            run = _GARBAGE.match(line, pos)
            stop = run.end() if run else pos + 1
        self.emit(TokenKind.ERROR, pos, stop)
        return stop

    # ---- values

    def value(self, pos: int, in_list: bool) -> int:
        """Reads one value at `pos` and returns where the next thing starts."""
        line = self.line
        char = line[pos]
        if char == '"' or char == "'":
            return self.string(pos)
        if char == "[":
            self.emit(TokenKind.PUNCTUATION, pos, pos + 1)
            self.stack.append(("[", self.ln))
            return pos + 1
        if char == "#":
            if line[pos + 1 : pos + 2] in _AFTER_HASH:
                return pos  # a comment: the value is missing
            run = (_GARBAGE_LIST if in_list else _GARBAGE).match(line, pos)
            stop = run.end() if run else pos + 1
            self.emit(TokenKind.ERROR, pos, stop)  # a color needs quotes: "#fff"
            return stop
        if char == "," or char == "}" or (in_list and char == "]"):
            return pos
        if char == "{":
            self.emit(TokenKind.ERROR, pos, pos + 1)
            return pos + 1
        call = _CALL.match(line, pos)
        if call is not None:
            return self.call(call)
        return self.run(pos, in_list)

    def run(self, pos: int, in_list: bool) -> int:
        """An unquoted value: text, a number, a constant, a slot or text around slots."""
        line = self.line
        n = len(line)
        pattern = _RUN_END_LIST if in_list else _RUN_END
        seg = pos
        has_slot = False
        while True:
            hit = pattern.search(line, seg)
            stop = n if hit is None else hit.start()
            if hit is None or line[stop] != "<":
                break
            self.text_segment(seg, stop, TokenKind.TEXT)
            has_slot = True
            seg = self.slot(stop)
        if hit is not None and line[stop] == "{":  # a stray brace inside an unquoted value
            self.text_segment(seg, stop, TokenKind.TEXT)
            self.emit(TokenKind.ERROR, stop, stop + 1)
            return stop + 1
        self.text_segment(seg, stop, TokenKind.TEXT if has_slot else None)
        return stop

    def text_segment(self, start: int, end: int, kind: TokenKind | None) -> None:
        """A stretch of unquoted text, trimmed; `kind=None` classifies it as a whole value."""
        text = self.line[start:end]
        stripped = text.lstrip(" \t")
        start += len(text) - len(stripped)
        stripped = stripped.rstrip(" \t")
        if stripped:
            self.emit(_classify(stripped) if kind is None else kind, start, start + len(stripped))

    def string(self, pos: int) -> int:
        line = self.line
        match = (_DOUBLE if line[pos] == '"' else _SINGLE).match(line, pos)
        if match is None:  # no closing quote on the line
            self.emit(TokenKind.ERROR, pos, len(line))
            return len(line)
        self.emit(TokenKind.STRING, pos, match.end())
        return match.end()

    def slot(self, pos: int) -> int:
        """`<| … |>` at `pos`; the text between is opaque. An unclosed slot is one error."""
        line = self.line
        body = _SLOT_BODY.match(line, pos + 2)
        end = body.end() if body else pos + 2
        if not line.startswith("|>", end):
            self.emit(TokenKind.ERROR, pos, len(line))
            return len(line)
        self.emit(TokenKind.SLOT_DELIMITER, pos, pos + 2)
        if end > pos + 2:
            self.emit(TokenKind.SLOT_TEXT, pos + 2, end)
        self.emit(TokenKind.SLOT_DELIMITER, end, end + 2)
        return end + 2

    def call(self, head: re.Match[str]) -> int:
        """`name(` and its space-separated arguments up to `)`, on this line. Never recursive."""
        line = self.line
        n = len(line)
        self.emit(TokenKind.FUNCTION, head.start(), head.end() - 1)
        self.emit(TokenKind.PUNCTUATION, head.end() - 1, head.end())
        depth = 1
        lists = 0  # open `[` of lists inside this call: a `,` is allowed there
        pos = head.end()
        while depth:
            pos = _skip(line, pos)
            if pos >= n:
                break
            char = line[pos]
            if char == ")":
                self.emit(TokenKind.PUNCTUATION, pos, pos + 1)
                depth -= 1
                pos += 1
            elif char == '"' or char == "'":
                pos = self.string(pos)
            elif char == "[" or char == "]":
                self.emit(TokenKind.PUNCTUATION, pos, pos + 1)
                lists = lists + 1 if char == "[" else max(0, lists - 1)
                pos += 1
            elif char == "<" and line.startswith("<|", pos):
                pos = self.slot(pos)
            elif char == "#":
                if line[pos + 1 : pos + 2] in _AFTER_HASH:
                    self.emit(TokenKind.COMMENT, pos, n)  # the call is left open
                    return n
                run = _GARBAGE.match(line, pos)
                stop = run.end() if run else pos + 1
                self.emit(TokenKind.ERROR, pos, stop)
                pos = stop
            elif char == "," and lists:
                self.emit(TokenKind.PUNCTUATION, pos, pos + 1)
                pos += 1
            elif char == "," or char == "{":
                self.emit(TokenKind.ERROR, pos, pos + 1)
                pos += 1
            else:
                call = _CALL.match(line, pos)
                if call is not None:
                    self.emit(TokenKind.FUNCTION, pos, call.end() - 1)
                    self.emit(TokenKind.PUNCTUATION, call.end() - 1, call.end())
                    depth += 1
                    pos = call.end()
                    continue
                token = _ARGUMENT.match(line, pos)
                if token is None:  # a lone `(`
                    self.emit(TokenKind.ERROR, pos, pos + 1)
                    pos += 1
                else:
                    self.emit(_classify(token.group()), pos, token.end())
                    pos = token.end()
        return pos


def tokenize(text: str) -> list[Token]:
    """The tokens of `text` in source order, for syntax coloring. Never raises.

    Reads any text, valid or not: where the text cannot be right it gives an `error` token and goes
    on. Reads the metadata block and the body alike. It is lexical only (use `parse` for the
    errors): a kind is a hint for color, so a metadata `TDL: 0.2` is a `number` here although the
    language calls it a word.
    """
    scanner = _Scanner()
    scanner.scan(text)
    return scanner.tokens


def fold_ranges(text: str) -> list[tuple[int, int]]:
    """`(start_line, end_line)` for every balanced `{ … }` that spans lines, for code folding.

    Lines are 1-based. `start_line` holds the `{` (the head, such as `Monitor {` or `If <| c |> {`,
    is on that line) and `end_line` holds its matching `}`, so folding hides the lines after
    `start_line` and the `}` shows after a `{ …`. A `} Else {` line ends one range and starts the
    next. Single-line blocks are left out. An unclosed `{` and a stray `}` give no range. The list
    is sorted by start line, the outer block first when two start on one line. Never raises.
    """
    scanner = _Scanner()
    scanner.scan(text)
    return sorted(scanner.folds, key=lambda fold: (fold[0], -fold[1]))
