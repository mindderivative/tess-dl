"""Completion and hover for a TDL file, from a schema (see `tess_dl.lsp.schema`).

Like `service`, plain functions on text that never raise, with the protocol's positions (0-based
line, UTF-16 `character`). The context is read from `tess_dl.tokenize`, which works on text that is
half typed: which blocks the cursor is inside, and whether it stands where a key or block name, or a
value after `Key:`, is expected.
"""

from dataclasses import dataclass

from .. import Token, TokenKind
from .schema import BlockInfo, KeyInfo, Schema
from .service import Position, Range, _lines, _tel, _utf16, slot_before_cursor, tokens_of

# Kinds of an item, for the editor's icon.
KEY = "key"
BLOCK = "block"
VALUE = "value"


@dataclass(frozen=True, slots=True)
class Completion:
    label: str
    kind: str  # KEY, BLOCK or VALUE
    insert_text: str
    detail: str = ""
    documentation: str = ""


@dataclass(frozen=True, slots=True)
class Hover:
    markdown: str
    range: Range


@dataclass(frozen=True, slots=True)
class _Context:
    place: str  # "entry", "value", "slot" or "none"
    path: list[str]  # the block heads the cursor is inside, outermost first
    key: str | None  # the key whose value is being written
    prefix: str  # what is typed of the word at the cursor
    token: Token | None  # the token the cursor is in or at the end of
    present: list[str]  # the keys already written in the innermost block


_WORD = frozenset(
    {
        TokenKind.IDENTIFIER,
        TokenKind.KEY,
        TokenKind.BLOCK_NAME,
        TokenKind.KEYWORD,
        TokenKind.TEXT,
        TokenKind.CONSTANT,
        TokenKind.NUMBER,
    }
)
_KEYWORDS = ("If", "Else", "For")


def _column(lines: list[str], line: int, character: int) -> tuple[int, int] | None:
    """The 1-based line and the 0-based character index of a protocol position, or `None`."""
    if not 0 <= line < len(lines):
        return None
    row = lines[line]
    index = 0
    while index < len(row) and _utf16(row, index) < character:
        index += 1
    return line + 1, index


def _context(text: str, line: int, character: int) -> _Context:
    lines = _lines(text)
    at = _column(lines, line, character)
    if at is None:
        return _Context("none", [], None, "", None, [])
    ln, col = at
    stack: list[str | None] = []  # the head of each open `{`; None for an If, Else or For body
    keys: list[list[str]] = []  # the keys written in each open `{`
    head: str | None = None
    previous: list[Token] = []  # the tokens before the cursor on its line
    current: Token | None = None
    for token in tokens_of(text):
        if token.line > ln or (token.line == ln and token.start_col - 1 >= col):
            break
        inside = token.line == ln and token.start_col - 1 < col <= token.end_col - 1
        closing = token.kind in (TokenKind.PUNCTUATION, TokenKind.SLOT_DELIMITER)
        if inside and not (closing and col == token.end_col - 1):
            current = token
            break
        if token.kind == TokenKind.BLOCK_NAME:
            head = token.text
        elif token.kind == TokenKind.KEYWORD and token.text in _KEYWORDS:
            head = None
        elif token.kind == TokenKind.PUNCTUATION and token.text == "{":
            stack.append(head)
            keys.append([])
            head = None
        elif token.kind == TokenKind.PUNCTUATION and token.text == "}" and stack:
            stack.pop()
            keys.pop()
        elif token.kind == TokenKind.KEY and keys:
            keys[-1].append(token.text)
        if token.line == ln:
            previous.append(token)
    path = [name for name in stack if name is not None]
    present = keys[-1] if keys else []
    if current is not None and current.kind == TokenKind.SLOT_TEXT:
        return _Context("slot", path, None, "", current, present)
    if current is not None and current.kind not in _WORD:
        return _Context("none", path, None, "", current, present)
    prefix = "" if current is None else current.text[: col - (current.start_col - 1)]
    last = previous[-1] if previous else None
    if last is not None and last.kind == TokenKind.SLOT_DELIMITER:
        return _Context("slot" if last.text == "<|" else "none", path, None, "", None, present)
    if last is not None and last.kind == TokenKind.PUNCTUATION and last.text == ":":
        before = previous[-2] if len(previous) > 1 else None
        key = before.text if before is not None and before.kind == TokenKind.KEY else None
        return _Context("value", path, key, prefix, current, present)
    return _Context("entry", path, None, prefix, current, present)


def _loop_variables(text: str, line: int, character: int) -> list[str]:
    """The variables of the `For` blocks the cursor is inside (`For i, x In ...`)."""
    at = _column(_lines(text), line, character)
    if at is None:
        return []
    ln, col = at
    scopes: list[list[str]] = []
    pending: list[str] | None = None
    naming = False
    for token in tokens_of(text):
        if token.line > ln or (token.line == ln and token.start_col - 1 >= col):
            break
        if token.kind == TokenKind.KEYWORD and token.text == "For":
            pending, naming = [], True
        elif token.kind == TokenKind.KEYWORD and token.text == "In":
            naming = False
        elif token.kind == TokenKind.IDENTIFIER and naming and pending is not None:
            pending.append(token.text)
        elif token.kind == TokenKind.PUNCTUATION and token.text == "{":
            scopes.append(pending or [])
            pending, naming = None, False
        elif token.kind == TokenKind.PUNCTUATION and token.text == "}" and scopes:
            scopes.pop()
    return [name for scope in scopes for name in scope]


def _slot_names(
    text: str, line: int, character: int, context: _Context, schema: Schema
) -> dict[str, dict[str, str]]:
    """The names a slot at the cursor can read, as `{name: {type, doc}}`: the schema's global
    names, the names of the blocks the cursor is inside and the enclosing `For` variables."""
    names: dict[str, KeyInfo] = dict(schema.global_names)
    for depth in range(1, len(context.path) + 1):
        block = schema.resolve(context.path[:depth])
        if block is not None:
            names.update(block.names)
    for variable in _loop_variables(text, line, character):
        names[variable] = KeyInfo(variable, "loop variable")
    return {name: {"type": info.kind, "doc": info.doc} for name, info in names.items()}


def _slot_hover(
    text: str, line: int, character: int, context: _Context, schema: Schema
) -> Hover | None:
    """The documentation of the name or function under the cursor in a slot, from `tess_el`."""
    token = context.token
    tel = _tel()
    at = _column(_lines(text), line, character)
    if tel is None or token is None or token.kind != TokenKind.SLOT_TEXT or at is None:
        return None
    row = _lines(text)[token.line - 1]
    base = token.start_col - 1
    names = _slot_names(text, line, character, context, schema)
    try:
        found = tel.hover(token.text, at[1] - base, names)
        if found is None:
            return None
        start = base + min(max(int(found.start), 0), len(token.text))
        end = base + min(max(int(found.end), int(found.start)), len(token.text))
        span = Range(
            Position(token.line - 1, _utf16(row, start)), Position(token.line - 1, _utf16(row, end))
        )
        return Hover(str(found.text), span)
    except Exception:  # an expression checker must not take the request down
        return None


def _slot_items(
    text: str, line: int, character: int, context: _Context, schema: Schema
) -> list[Completion]:
    """What can be written inside a `<| |>` slot: tess_el completes the expression (built-ins,
    methods after a dot) and is told the names the slot can read: the schema's global names, the
    names of the blocks the cursor is inside, and the variables of the enclosing `For` blocks."""
    tel = _tel()
    if tel is None:
        return []
    expression = slot_before_cursor(text, line, character)
    known = _slot_names(text, line, character, context, schema)
    try:
        found = list(tel.completions("" if expression is None else expression, known))
    except Exception:  # an expression completer must not take the request down
        return []
    return [
        Completion(
            item.label,
            VALUE,
            item.label,
            str(getattr(item, "detail", "") or ""),
            str(getattr(item, "doc", "") or ""),
        )
        for item in found
    ]


def _block(schema: Schema, path: list[str]) -> BlockInfo | None:
    return schema.resolve(path) if path else None


def _key_detail(key: KeyInfo) -> str:
    parts = [key.kind] if key.kind else []
    if key.default is not None:
        parts.append(f"default {key.default}")
    if key.required:
        parts.append("required")
    return ", ".join(parts)


_HOVERABLE = frozenset({TokenKind.KEY, TokenKind.BLOCK_NAME, TokenKind.TEXT, TokenKind.IDENTIFIER})


def completions(text: str, line: int, character: int, schema: Schema) -> list[Completion]:
    """What can be written at the cursor: the keys and inner blocks of the block it is inside (a
    file's root blocks at the top), or the choices of the key whose value is being written. Keys
    the block already has are left out."""
    context = _context(text, line, character)
    if context.place == "slot":
        return _slot_items(text, line, character, context, schema)
    if context.place == "none":
        return []
    block = _block(schema, context.path)
    if context.place == "value":
        key = block.keys.get(context.key or "") if block is not None else None
        if key is None:
            return []
        is_bool = key.kind == "bool" or "boolean" in key.kind.split("|")  # the shell's, tess-ui's
        choices = key.choices or (("true", "false") if is_bool else ())
        values = [
            Completion(choice, VALUE, choice, key.name, key.doc)
            for choice in choices
            if choice.startswith(context.prefix)
        ]
        if key.token_groups:  # a theme token of one of the groups the key takes
            values += [
                Completion(ref, VALUE, ref, _key_detail(info), info.doc)
                for ref, info in schema.tokens.items()
                if ref[1:].split(".")[0] in key.token_groups and ref.startswith(context.prefix)
            ]
        return values
    found: list[Completion] = []
    if not context.path:
        names = schema.roots or tuple(schema.blocks)
        found += [_block_item(schema.blocks[n]) for n in names if n in schema.blocks]
    elif block is not None:
        found += [
            Completion(k.name, KEY, f"{k.name}: ", _key_detail(k), k.doc)
            for k in block.keys.values()
            if k.name not in context.present
        ]
        found += [_block_item(b) for b in block.sub.values()]
        found += [_block_item(schema.blocks[n]) for n in block.children if n in schema.blocks]
    return [item for item in found if item.label.startswith(context.prefix)]


def _block_item(block: BlockInfo) -> Completion:
    return Completion(block.name, BLOCK, f"{block.name} {{ }}", "block", block.doc)


def hover(text: str, line: int, character: int, schema: Schema) -> Hover | None:
    """The documentation of the key or block name under the cursor, or `None`."""
    context = _context(text, line, character)
    if context.place == "slot":
        return _slot_hover(text, line, character, context, schema)
    token = context.token
    if token is None or token.kind not in _HOVERABLE:
        return None
    lines = _lines(text)
    row = lines[token.line - 1]
    span = Range(
        Position(token.line - 1, _utf16(row, token.start_col - 1)),
        Position(token.line - 1, _utf16(row, token.end_col - 1)),
    )
    if token.kind in (TokenKind.TEXT, TokenKind.IDENTIFIER):  # a theme token, `$color.surface`
        theme = schema.tokens.get(token.text)
        if theme is None:
            return None
        detail = _key_detail(theme)
        body = f"**{token.text}**" + (f" ({detail})" if detail else "")
        return Hover(body + (f"\n\n{theme.doc}" if theme.doc else ""), span)
    if token.kind == TokenKind.KEY:
        block = _block(schema, context.path)
        key = block.keys.get(token.text) if block is not None else None
        if key is None:
            return None
        detail = _key_detail(key)
        body = f"**{key.name}**" + (f" ({detail})" if detail else "")
        if key.choices:
            body += "\n\nOne of: " + ", ".join(f"`{c}`" for c in key.choices)
        return Hover(body + (f"\n\n{key.doc}" if key.doc else ""), span)
    info = (
        schema.resolve([*context.path, token.text])
        if context.path
        else schema.blocks.get(token.text)
    )
    if info is None:
        return None
    return Hover(f"**{info.name}**" + (f"\n\n{info.doc}" if info.doc else ""), span)
