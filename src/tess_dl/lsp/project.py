"""What the views of a project say about each other, for an editor: where a view is, which views
call it, which params it requires.

A view is a file `Name_View.tdl`; another view calls it by writing `Name { }` as a node. The files
are only read, never run: the calls and the `Params` come from the tree of each file. Like
`service`, plain functions on text that never raise, with the protocol's positions (0-based, in
UTF-16 units).

The project's folder is the language server's `--root`. Views are looked for under it the way
tess-ui does with `recursive=True` (no hidden folders, virtual environments or build output), and
a `Views/` folder wins when a name is in two places. Without a root nothing is known.
"""

import os
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from .. import Block, Entry, For, If, List, Property, String, TokenKind, Word, parse
from .service import Diagnostic, Position, Range, _lines, _utf16, tokens_of

SUFFIX = "_View.tdl"
_SKIPPED = {"__pycache__", "node_modules", "site-packages", "build", "dist", "site"}
_MAX_FILES = 5000  # views read per project; a bigger tree is not a project of views
_MAX_BYTES = 1 << 20
_MAX_CHAIN = 50
_TTL = 3.0  # seconds a folder scan is kept


@dataclass(frozen=True, slots=True)
class Call:
    """A node of a view that is written as `Name { }`: the head word's place (1-based, in
    characters) and the keys given in it, in lower case."""

    name: str
    line: int
    column: int
    keys: frozenset[str]


@dataclass(frozen=True, slots=True)
class View:
    path: Path
    calls: tuple[Call, ...] = ()
    params: dict[str, bool] = field(default_factory=dict)  # lower-case name -> required


def _text_of(value: object) -> str | None:
    if isinstance(value, Word):
        return value.text
    if isinstance(value, String):
        return value.value
    return None


def _params(root: Block) -> dict[str, bool]:
    """The params a view declares: a mapping (`Label { Type: str, Required: true }`, or
    `Label: str`) or a list of names (each required)."""
    found: dict[str, bool] = {}
    for entry in root.entries:
        if isinstance(entry, Block) and entry.type == "Params":
            for param in entry.entries:
                if isinstance(param, Block):
                    required = any(
                        isinstance(p, Property)
                        and p.key.lower() == "required"
                        and _text_of(p.value) == "true"
                        for p in param.entries
                    )
                    found[param.type.lower()] = required
                elif isinstance(param, Property):
                    found[param.key.lower()] = False
        elif (
            isinstance(entry, Property) and entry.key == "Params" and isinstance(entry.value, List)
        ):
            for item in entry.value.items:
                name = _text_of(item)
                if name:
                    found[name.lower()] = True
    return found


def _nodes(entries: tuple[Entry, ...], depth: int = 0) -> list[Block]:
    """The node blocks among `entries` (the entries of a `Children` block): a block is a node, and
    an `If` or a `For` holds more of them."""
    if depth > _MAX_CHAIN:
        return []
    found: list[Block] = []
    for entry in entries:
        if isinstance(entry, Block):
            found.append(entry)
        elif isinstance(entry, If):
            found += _nodes(entry.body, depth + 1)
            if entry.else_body:
                found += _nodes(entry.else_body, depth + 1)
        elif isinstance(entry, For):
            found += _nodes(entry.body, depth + 1)
    return found


def _calls(node: Block, out: list[Call], depth: int = 0) -> None:
    if depth > _MAX_CHAIN:
        return
    origin = node.origin
    if origin is not None:
        keys = frozenset(e.key.lower() for e in node.entries if isinstance(e, Property))
        out.append(Call(node.type, origin.line, origin.column, keys))
    for entry in node.entries:
        if isinstance(entry, Block) and entry.type == "Children":
            for child in _nodes(entry.entries):
                _calls(child, out, depth + 1)


def read_view(text: str, path: Path) -> View:
    """The calls and params of one view; empty for a file that cannot be read as a tree."""
    try:
        document = parse(text, path=str(path)).document
    except Exception:  # parse is not meant to raise
        document = None
    if document is None:
        return View(path)
    calls: list[Call] = []
    try:
        _calls(document.root, calls)
        return View(path, tuple(calls), _params(document.root))
    except RecursionError:
        return View(path)


def stem(path: str | Path) -> str | None:
    """`Main` for `Views/Main_View.tdl`; `None` for a file that is not a view."""
    name = Path(path).name
    return name.removesuffix(SUFFIX) if name.endswith(SUFFIX) and len(name) > len(SUFFIX) else None


class Project:
    """The views under a folder, found by name, with what each calls and declares."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root
        self._index: dict[str, Path] = {}
        self._scanned = float("-inf")
        self._read: dict[Path, tuple[tuple[int, int], View]] = {}

    # -- where the views are

    def _walk(self) -> list[Path]:
        found: list[Path] = []
        if self.root is None:
            return found
        try:
            for current, names, files in os.walk(self.root):
                names[:] = sorted(
                    n
                    for n in names
                    if not n.startswith(".")
                    and n not in _SKIPPED
                    and not (Path(current, n) / "pyvenv.cfg").exists()
                )
                found += [Path(current, f) for f in sorted(files) if stem(f) is not None]
                if len(found) >= _MAX_FILES:
                    break
        except OSError:
            pass
        return found[:_MAX_FILES]

    def index(self) -> dict[str, Path]:
        """Every view's name and file (in two places: the one in `Views/`, else the first)."""
        now = time.monotonic()
        if now - self._scanned > _TTL:
            found: dict[str, Path] = {}
            for path in self._walk():
                name = stem(path)
                if name is None:
                    continue
                kept = found.get(name)
                if kept is None or (kept.parent.name != "Views" and path.parent.name == "Views"):
                    found[name] = path
            self._index = found
            self._scanned = now
        return self._index

    def refresh(self) -> None:
        """Forget the folder scan (a file was saved, created or deleted)."""
        self._scanned = float("-inf")

    def view(self, name: str) -> View | None:
        """The view called `name`, read from its file (kept until the file changes)."""
        path = self.index().get(name)
        if path is None:
            return None
        try:
            info = path.stat()
            stamp = (info.st_mtime_ns, info.st_size)
            cached = self._read.get(path)
            if cached is not None and cached[0] == stamp:
                return cached[1]
            if info.st_size > _MAX_BYTES:
                return View(path)
            read = read_view(path.read_text(encoding="utf-8", errors="replace"), path)
        except OSError:
            return None
        self._read[path] = (stamp, read)
        return read

    # -- what the views say about each other

    def _chain(self, start: str, target: str) -> list[str] | None:
        """The shortest chain of calls from view `start` to view `target` (included), or `None`."""
        queue = deque([[start]])
        seen = {start}
        while queue:
            chain = queue.popleft()
            view = self.view(chain[-1])
            if view is None:
                continue
            for call in view.calls:
                if call.name == target:
                    return [*chain, target]
                if call.name not in seen and call.name in self.index():
                    seen.add(call.name)
                    queue.append([*chain, call.name])
        return None

    def diagnostics(
        self, path: str | Path | None, text: str, known: frozenset[str] | None = None
    ) -> list[Diagnostic]:
        """The mistakes of a view that only the project shows: a view that includes itself (alone or
        through others), a node that is neither a view of the project nor in `known` (the widgets of
        the schema; `None` skips this), and a required param a call leaves out. Empty for a file
        that is not a view, and for a project with no root."""
        name = stem(path) if path is not None else None
        if self.root is None or path is None or name is None:
            return []
        lines = _lines(text)
        view = read_view(text, Path(path))
        found: list[Diagnostic] = []
        for call in view.calls:
            where = Range(
                _point(lines, call.line, call.column),
                _point(lines, call.line, call.column + len(call.name)),
            )
            callee = self.view(call.name) if call.name in self.index() else None
            if callee is None:
                if known is not None and call.name not in known:
                    found.append(
                        Diagnostic(
                            where,
                            f"unknown view or widget {call.name!r} (no {call.name}{SUFFIX} in the "
                            "project, and the schema has no such widget)",
                            "tdl-unknown-view",
                            severity=2,
                        )
                    )
                continue
            if call.name == name:
                found.append(_cycle(where, name, [name, name]))
            else:
                chain = self._chain(call.name, name)
                if chain is not None:
                    found.append(_cycle(where, name, [name, *chain]))
            for param, required in callee.params.items():
                if required and param not in call.keys:
                    found.append(
                        Diagnostic(
                            where, f"{call.name}: {param!r} is required", "tdl-missing-param"
                        )
                    )
        return found

    def definition(self, text: str, line: int, character: int) -> tuple[Path, Range] | None:
        """The file of the view the cursor's node name calls, and the range it covers there."""
        found = self._call_at(text, line, character)
        if found is None:
            return None
        _, view, _ = found
        return view.path, Range(Position(0, 0), Position(0, 0))

    def hover(self, text: str, line: int, character: int) -> tuple[str, Range] | None:
        """What to show over a view's name: the view's file and its params."""
        found = self._call_at(text, line, character)
        if found is None:
            return None
        name, view, span = found
        where = _relative(view.path, self.root)
        lines = [f"**{name}**: a view of this project, `{where}`"]
        if view.params:
            lines.append("")
            lines.append(
                "Params: "
                + ", ".join(f"`{p}`{' (required)' if r else ''}" for p, r in view.params.items())
            )
        return "\n".join(lines), span

    def _call_at(self, text: str, line: int, character: int) -> tuple[str, View, Range] | None:
        if self.root is None:
            return None
        rows = _lines(text)
        if not 0 <= line < len(rows):
            return None
        row = rows[line]
        for token in tokens_of(text):
            if token.kind != TokenKind.BLOCK_NAME or token.line != line + 1:
                continue
            start = _utf16(row, token.start_col - 1)
            end = _utf16(row, token.end_col - 1)
            if start <= character <= end and token.text in self.index():
                view = self.view(token.text)
                if view is not None:
                    return token.text, view, Range(Position(line, start), Position(line, end))
        return None


def _point(lines: list[str], line: int, column: int) -> Position:
    index = min(max(line - 1, 0), len(lines) - 1)
    return Position(index, _utf16(lines[index], max(column - 1, 0)))


def _cycle(where: Range, name: str, chain: list[str]) -> Diagnostic:
    return Diagnostic(
        where, f"view {name} includes itself ({' -> '.join(chain)})", "tdl-view-cycle"
    )


def _relative(path: Path, root: Path | None) -> str:
    try:
        return path.relative_to(root).as_posix() if root is not None else path.as_posix()
    except ValueError:
        return path.as_posix()
