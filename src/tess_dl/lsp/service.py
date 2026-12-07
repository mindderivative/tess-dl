"""The language service: what an editor asks of a TDL file, with no editor in it.

Plain functions from text to plain results, so the VS Code language server, the Tesserae
configuration application and the future Tesserae Editor can all call the same code in-process.
Nothing here imports an LSP library. Every function accepts any text and never raises: a broken
file gives the diagnostics, symbols and folds that can be told, which is what an editor needs
while the text is being typed.

Positions follow the language server protocol: 0-based `line` and `character`, where `character`
counts UTF-16 code units. `tess_dl` itself counts characters (1-based), so every position is
converted here, and only here.
"""

import importlib
from dataclasses import dataclass, field
from functools import lru_cache
from types import ModuleType

from .. import TDLError, Token, TokenKind, fold_ranges, loads, parse, tokenize
from .. import format as format_document


@lru_cache(maxsize=4)
def tokens_of(text: str) -> tuple[Token, ...]:
    """The tokens of `text`, kept for the last few texts: one edit makes the editor ask for the
    diagnostics, the outline and the folds of the same text, and completion for it too."""
    return tuple(tokenize(text))


SOURCE = "tess_dl"


@dataclass(frozen=True, slots=True)
class Position:
    line: int
    character: int


@dataclass(frozen=True, slots=True)
class Range:
    start: Position
    end: Position


@dataclass(frozen=True, slots=True)
class Related:
    """A second place that belongs to a diagnostic (the first use of a duplicate key)."""

    range: Range
    message: str


@dataclass(frozen=True, slots=True)
class Diagnostic:
    range: Range
    message: str
    code: str
    source: str = SOURCE
    severity: int = 1  # 1 = error, in the language server protocol's numbering
    related: tuple[Related, ...] = ()


@dataclass(frozen=True, slots=True)
class TextEdit:
    range: Range
    new_text: str


# The kinds of the protocol that an outline of TDL uses.
KIND_CLASS = 5  # a block
KIND_STRUCT = 23  # `If`, `Else`, `For`


@dataclass(slots=True)
class Symbol:
    """One entry of the outline: a block, with the blocks inside it as `children`."""

    name: str
    detail: str
    kind: int
    range: Range
    selection_range: Range
    children: list[Symbol] = field(default_factory=list)


# ---- positions


def _utf16(line: str, column: int) -> int:
    """The UTF-16 offset of the character index `column` (0-based) of `line`."""
    if line.isascii():
        return column
    return len(line[:column].encode("utf-16-le", "surrogatepass")) // 2


def _lines(text: str) -> list[str]:
    """The lines as `tess_dl` counts them: split at `\\n`, no byte-order mark, no trailing `\\r`."""
    lines = text.removeprefix("\ufeff").split("\n")
    return [line.removesuffix("\r") for line in lines]


def _position(lines: list[str], line: int, column: int) -> Position:
    """The protocol position of a `tess_dl` place (1-based line and column in characters)."""
    index = min(max(line - 1, 0), len(lines) - 1)
    return Position(index, _utf16(lines[index], max(column - 1, 0)))


def _range(lines: list[str], line: int, column: int, end_line: int, end_column: int) -> Range:
    return Range(_position(lines, line, column), _position(lines, end_line, end_column))


def _widened(lines: list[str], line: int, column: int, end_line: int, end_column: int) -> Range:
    """Like `_range`, but a place with no width gets the character it points at, if there is one."""
    if (end_line, end_column) == (line, column):
        index = min(max(line - 1, 0), len(lines) - 1)
        if column - 1 < len(lines[index]):
            end_column = column + 1
    return _range(lines, line, column, end_line, end_column)


# ---- diagnostics


_tel_module: ModuleType | None | bool = False  # False: not looked for yet


def _tel() -> ModuleType | None:
    """`tess_el`, the expression language, when it is installed; its slots are then checked."""
    global _tel_module
    if _tel_module is False:
        try:
            module = importlib.import_module("tess_el")
            _tel_module = module if hasattr(module, "analyze") else None
        except ImportError:
            _tel_module = None
    return _tel_module if isinstance(_tel_module, ModuleType) else None


def _expression_diagnostics(lines: list[str], text: str) -> list[Diagnostic]:
    """What `tess_el.analyze` finds in each slot, placed in the file. Empty without `tess_el`."""
    tel = _tel()
    if tel is None:
        return []  # without tess_el nothing is tokenized for this
    tokens = tokens_of(text)
    found: list[Diagnostic] = []
    for token in tokens:
        if token.kind != TokenKind.SLOT_TEXT:
            continue
        try:
            analysis = tel.analyze(token.text)
            items = list(analysis.diagnostics)
        except Exception:  # an expression checker must not take the whole service down
            continue
        base = token.start_col - 1
        line = lines[token.line - 1]
        for item in items:
            start = min(base + max(item.start, 0), len(line))
            end = min(base + max(item.end, item.start + 1), len(line))
            hint = f" ({item.hint})" if getattr(item, "hint", None) else ""
            found.append(
                Diagnostic(
                    Range(
                        Position(token.line - 1, _utf16(line, start)),
                        Position(token.line - 1, _utf16(line, end)),
                    ),
                    f"{item.message}{hint}",
                    item.code,
                    source="tess_el",
                )
            )
    return found


def diagnostics(text: str, path: str | None = None) -> list[Diagnostic]:
    """Every mistake in `text`: the language's errors (the same list `parse` gives, the same codes
    and wording the configuration application shows) and, when `tess_el` is installed, the mistakes
    inside the slots."""
    lines = _lines(text)
    found: list[Diagnostic] = []
    try:
        errors = parse(text, path=path).errors
    except Exception:  # parse is not meant to raise; an editor must not break if it does
        errors = ()
    for error in errors:
        if not isinstance(error, TDLError):
            continue
        o = error.origin
        related = tuple(
            Related(_widened(lines, r.line, r.column, r.end_line, r.end_column), "related")
            for r in error.related
        )
        found.append(
            Diagnostic(
                _widened(lines, o.line, o.column, o.end_line, o.end_column),
                f"{error.message} ({error.hint})",
                error.code,
                related=related,
            )
        )
    found += _expression_diagnostics(lines, text)
    return found


# ---- outline


@dataclass(slots=True)
class _Open:
    name: str
    kind: int
    start: Token  # the head word: where the symbol begins and what its selection is
    detail: str = ""
    children: list[Symbol] = field(default_factory=list)


_VALUE_KINDS = frozenset(
    {TokenKind.IDENTIFIER, TokenKind.TEXT, TokenKind.STRING, TokenKind.CONSTANT, TokenKind.NUMBER}
)


def document_symbols(text: str) -> list[Symbol]:
    """The outline of `text`: every block, `If`, `Else` and `For`, nested, with a block's `Name:` as
    its detail. Built from the tokens, so it exists for broken text too; a block that is never
    closed ends where the text ends."""
    lines = _lines(text)
    tokens = tokens_of(text)
    roots: list[Symbol] = []
    stack: list[_Open] = []
    head: Token | None = None  # the block word or keyword waiting for its `{`
    head_detail = ""

    def close(opened: _Open, end_line: int, end_column: int) -> None:
        start = opened.start
        symbol = Symbol(
            opened.name,
            opened.detail,
            opened.kind,
            _range(lines, start.line, start.start_col, end_line, end_column),
            _range(lines, start.line, start.start_col, start.line, start.end_col),
            opened.children,
        )
        (stack[-1].children if stack else roots).append(symbol)

    for index, token in enumerate(tokens):
        kind, text_ = token.kind, token.text
        if kind == TokenKind.BLOCK_NAME:
            head, head_detail = token, ""
        elif kind == TokenKind.KEYWORD and text_ in ("If", "Else", "For"):
            head, head_detail = token, ""
        elif kind == TokenKind.SLOT_TEXT and head is not None and not head_detail:
            head_detail = text_.strip()
        elif kind == TokenKind.KEY and text_ == "Name" and stack and not stack[-1].detail:
            value = tokens[index + 2] if index + 2 < len(tokens) else None
            if value is not None and value.line == token.line and value.kind in _VALUE_KINDS:
                stack[-1].detail = value.text.strip("\"'")
        elif kind == TokenKind.PUNCTUATION and text_ == "{":
            if head is not None:
                is_block = head.kind == TokenKind.BLOCK_NAME
                stack.append(
                    _Open(
                        head.text,
                        KIND_CLASS if is_block else KIND_STRUCT,
                        head,
                        "" if is_block else head_detail,
                    )
                )
            else:
                stack.append(_Open("{ }", KIND_STRUCT, token))
            head = None
        elif kind == TokenKind.PUNCTUATION and text_ == "}" and stack:
            close(stack.pop(), token.line, token.end_col)
            head = None
    if stack:  # unclosed blocks end where the text does
        last = tokens[-1]
        while stack:
            close(stack.pop(), last.line, last.end_col)
    return roots


# ---- folding


def folding_ranges(text: str) -> list[tuple[int, int]]:
    """`(start_line, end_line)` for each block that can fold, 0-based as the protocol counts.

    A range runs from the line of the `{` to the line before its `}`, so the closing brace stays
    visible when the block is folded. A block with nothing between its braces gives none.
    """
    out = []
    for start, end in fold_ranges(text):
        if end - 2 > start - 1:
            out.append((start - 1, end - 2))
    return out


# ---- formatting


def format_edits(text: str, path: str | None = None) -> list[TextEdit]:
    """The edit that formats the whole document, or none: the text is already in the canonical
    layout (G36), or it has errors (a document with errors is not formatted)."""
    try:
        formatted = format_document(loads(text, path=path)).text
    except TDLError, ValueError:
        return []
    formatted = formatted.removeprefix("\ufeff") if not text.startswith("\ufeff") else formatted
    if formatted == text:
        return []
    lines = text.split("\n")
    end = Position(len(lines) - 1, _utf16(lines[-1], len(lines[-1])))
    return [TextEdit(Range(Position(0, 0), end), formatted)]


# ---- a slot under the cursor (for completion and hover on expressions)


def slot_before_cursor(text: str, line: int, character: int) -> str | None:
    """The expression inside the slot that holds the cursor, up to the cursor, or `None` when the
    cursor is not inside a slot. `line` and `character` are the protocol's (0-based, UTF-16)."""
    lines = _lines(text)
    if not 0 <= line < len(lines):
        return None
    for token in tokens_of(text):
        if token.kind != TokenKind.SLOT_TEXT or token.line - 1 != line:
            continue
        row = lines[line]
        first, last = _utf16(row, token.start_col - 1), _utf16(row, token.end_col - 1)
        if first <= character <= last:
            end = token.start_col - 1
            while end < len(row) and _utf16(row, end) < character:
                end += 1
            return row[token.start_col - 1 : end]
    return None
