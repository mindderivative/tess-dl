"""What a file may hold: a schema model and the readers of the schema exports of the apps.

TDL itself knows no key or block (it is purely lexical). The programs that read TDL files do, and
each exports a description of it: `tesserae-shell schema --json` for the shell's files, and the JSON
Schemas of tess-ui (`tesserae schema`). This module reads them into one small model that completion
and hover use: blocks with their keys, the blocks that may be written inside, and for each key its
kind, choices, default and a line of documentation. Nothing here imports an LSP library.

Two conventions of the exports are handled here:

* tess-ui's schemas describe the data a file loads to, so a key is `corner_radius` where the file
  writes `Corner_Radius` (each word capitalized, joined by `_`), and a node's block head is its
  `widget`.
* In the shell's export a block that allows module calls writes its inner blocks inside a
  `Children { }`; the others (`Shell`, `Monitor`, `Stylesheet`) write them directly.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class KeyInfo:
    name: str
    kind: str = ""
    choices: tuple[str, ...] = ()
    default: str | None = None
    doc: str = ""
    required: bool = False
    token_groups: tuple[str, ...] = ()  # the theme token groups (`color`) a value may name


@dataclass(frozen=True, slots=True)
class BlockInfo:
    """A block: its keys, the blocks written inside it directly, and named inner blocks (`Children`,
    `Style`, `Handlers`) that have a block of their own."""

    name: str
    doc: str = ""
    keys: Mapping[str, KeyInfo] = field(default_factory=dict)
    children: tuple[str, ...] = ()
    sub: Mapping[str, BlockInfo] = field(default_factory=dict)
    names: Mapping[str, KeyInfo] = field(default_factory=dict)  # what a slot inside may read


@dataclass(frozen=True, slots=True)
class Schema:
    """The blocks of one kind of file, by the word that heads them. `roots` are the heads a file
    may start with."""

    name: str
    blocks: Mapping[str, BlockInfo]
    roots: tuple[str, ...] = ()
    tokens: Mapping[str, KeyInfo] = field(default_factory=dict)  # `$color.surface` -> its info
    global_names: Mapping[str, KeyInfo] = field(default_factory=dict)  # readable in any slot

    def resolve(self, path: list[str]) -> BlockInfo | None:
        """The block at `path` (the heads from the file's root block inward), or `None` when the
        schema does not know it. A name that is neither a sub-block nor an allowed child ends the
        path in `None`: nothing is offered inside what the schema does not know."""
        current: BlockInfo | None = None
        for index, name in enumerate(path):
            if index == 0:
                current = self.blocks.get(name)
            elif current is not None:
                inner = current.sub.get(name)
                if inner is None and name in current.children:
                    inner = self.blocks.get(name)
                current = inner
            if current is None:
                return None
        return current


def title_case(name: str) -> str:
    """`corner_radius` -> `Corner_Radius`: a key as a file writes it."""
    return "_".join(part[:1].upper() + part[1:] for part in name.split("_"))


# ---- the shell's export (`tesserae-shell schema --json`)


def _shell_key(name: str, info: Mapping[str, Any]) -> KeyInfo:
    choices = info.get("choices") or ()
    default = info.get("default")
    return KeyInfo(
        name,
        str(info.get("kind") or ""),
        tuple(str(c) for c in choices),
        None if default is None else str(default),
        str(info.get("doc") or ""),
        bool(info.get("required")),
        tuple(str(g) for g in info.get("tokens") or ()),
    )


def _shell_keys(table: Any, enums: Mapping[str, Any]) -> dict[str, KeyInfo]:
    keys: dict[str, KeyInfo] = {}
    if isinstance(table, Mapping):
        for name, info in table.items():
            key = _shell_key(name, info if isinstance(info, Mapping) else {})
            if not key.choices and isinstance(info, Mapping) and info.get("enum") in enums:
                key = replace(key, choices=tuple(str(v) for v in enums[info["enum"]]))
            keys[name] = key
    elif isinstance(table, list):  # a block lists the style keys it takes by name only
        keys = {str(name): KeyInfo(str(name)) for name in table}
    return keys


# The blocks that write the blocks inside them directly (the shell's "section" blocks); every other
# block writes them in a `Children { }`, unless the export says (`children_form`).
_DIRECT = frozenset(
    {
        "Shell",
        "Imported_Shell",
        "Stylesheet",
        "Style",
        "Shadows",
        "Edges",
        "Classes",
        "Params",
        "Receives",
        "Module",
    }
)


def _shell_tokens(data: Mapping[str, Any]) -> dict[str, KeyInfo]:
    """The theme tokens (`$color.surface`) the export lists, by their reference."""
    found: dict[str, KeyInfo] = {}
    entries: list[Mapping[str, Any]] = []
    for group in (data.get("tokens") or {}).values():
        entries += [info for info in group.values() if isinstance(info, Mapping)]
    entries += [info for info in data.get("system_tokens") or [] if isinstance(info, Mapping)]
    for info in entries:
        ref = info.get("ref")
        if isinstance(ref, str) and ref.startswith("$"):
            found[ref] = _shell_key(ref, info)
    return found


def _names(table: Any) -> dict[str, KeyInfo]:
    """The names a slot may read, from `{name: {type, doc, signature?}}` (the exports' `values`,
    `x-names` and `x-globals`); a function's signature leads its documentation."""
    found: dict[str, KeyInfo] = {}
    if isinstance(table, Mapping):
        for name, info in table.items():
            if isinstance(info, Mapping):
                kind = info.get("type") or info.get("kind") or ""
                doc = str(info.get("doc") or "")
                signature = info.get("signature")
                if isinstance(signature, str) and signature:
                    doc = f"`{signature}`" + (f"\n\n{doc}" if doc else "")
                default = info.get("default")
                found[str(name)] = KeyInfo(
                    str(name), str(kind), default=None if default is None else str(default), doc=doc
                )
                fields = info.get("fields")
                if isinstance(fields, Mapping) and kind in ("list", "map"):
                    # a list or map value: `entries[].summary` for a list, `forecast.high` for a map
                    joiner = "[]." if kind == "list" else "."
                    found.update(
                        _names({f"{name}{joiner}{key}": sub for key, sub in fields.items()})
                    )
    return found


def from_shell_export(data: Mapping[str, Any]) -> Schema:
    """The schema of the shell's files from its export (`schema_version` 1.x)."""
    enums = data.get("enums") or {}
    entries: dict[str, Mapping[str, Any]] = {
        **(data.get("roots") or {}),
        **(data.get("blocks") or {}),
    }
    modules = data.get("modules") or {}
    module_names = tuple(modules)
    node_blocks = tuple(data.get("blocks") or ())
    blocks: dict[str, BlockInfo] = {}
    for entry_name, entry in entries.items():
        heads = entry.get("heads") or [entry_name]
        keys = _shell_keys(entry.get("keys"), enums)
        allowed = tuple(entry.get("allowed_children") or ())
        sub: dict[str, BlockInfo] = {}
        children: tuple[str, ...] = ()
        direct = entry.get("children_form", "direct" if entry_name in _DIRECT else "") == "direct"
        if direct:
            children = allowed
            if "Children" in allowed:  # a module file's root: its own `Children { }` too
                sub["Children"] = BlockInfo("Children", children=node_blocks + module_names)
        elif allowed or entry.get("module_calls"):
            inner = allowed + (module_names if entry.get("module_calls") else ())
            sub["Children"] = BlockInfo("Children", children=inner)
        style = _shell_keys(entry.get("style"), enums)
        if style:
            sub["Style"] = BlockInfo("Style", keys=style)
        for head in heads:
            # a head shared by two entries (`Shell` and `Imported_Shell`) means the first
            blocks.setdefault(
                head, BlockInfo(head, str(entry.get("doc") or ""), keys, children, sub)
            )
    for name, module in modules.items():
        params = {
            p: _shell_key(p, {**info, "choices": info.get("choices")})
            for p, info in (module.get("params") or {}).items()
        }
        names = {f"params.{p}": replace(k, name=f"params.{p}") for p, k in params.items()}
        names.update(_names(module.get("values")))
        blocks.setdefault(name, BlockInfo(name, str(module.get("doc") or ""), params, names=names))
    return Schema(
        "shell",
        blocks,
        tuple(data.get("roots") or ()),
        _shell_tokens(data),
        global_names=_names(data.get("scopes")),
    )


# ---- tess-ui's JSON Schemas (`tess-ui-widget-schema.json`)


def _choices(definition: Mapping[str, Any]) -> tuple[str, ...]:
    options = list(definition.get("enum") or ())
    for alternative in definition.get("anyOf") or ():
        if isinstance(alternative, Mapping):
            options += list(alternative.get("enum") or ())
    return tuple(str(o) for o in options if isinstance(o, str))


def _kind(definition: Mapping[str, Any]) -> str:
    kind = definition.get("type")
    if isinstance(kind, list):
        return "|".join(str(k) for k in kind)
    if isinstance(kind, str):
        return kind
    return "enum" if _choices(definition) else ""


def _ui_key(name: str, definition: Mapping[str, Any]) -> KeyInfo:
    default = definition.get("default")
    return KeyInfo(
        title_case(name),
        _kind(definition),
        _choices(definition),
        None if default is None else str(default),
        str(definition.get("description") or ""),
    )


def _ui_block(
    name: str,
    properties: Mapping[str, Any],
    definitions: Mapping[str, Any],
    widgets: tuple[str, ...],
) -> BlockInfo:
    keys: dict[str, KeyInfo] = {}
    sub: dict[str, BlockInfo] = {}
    for prop, definition in properties.items():
        # `if`, `for` and `key` are the wrappers the language writes as `If`/`For` blocks, and
        # `tesserae` is the file's front matter: none is a key of the node
        if prop in ("widget", "if", "for", "key", "tesserae") or not isinstance(
            definition, Mapping
        ):
            continue
        title = title_case(prop)
        reference = str(definition.get("$ref") or "")
        target = definitions.get(reference.rsplit("/", 1)[-1], {}) if reference else definition
        if prop == "children":
            sub["Children"] = BlockInfo("Children", children=widgets)
        elif target.get("type") == "object" or "properties" in target:
            inner = {
                title_case(p): _ui_key(p, d)
                for p, d in (target.get("properties") or {}).items()
                if isinstance(d, Mapping)
            }
            sub[title] = BlockInfo(title, str(definition.get("description") or ""), inner)
        else:
            keys[title] = _ui_key(prop, definition)
    return BlockInfo(name, keys=keys, sub=sub)


def from_ui_widget_schema(data: Mapping[str, Any]) -> Schema:
    """The schema of tess-ui's view files (`*_View.tdl`) from its widget JSON Schema."""
    definitions = data.get("definitions") or {}
    branches = data.get("allOf") or []
    widgets = tuple(
        str(b["if"]["properties"]["widget"]["const"])
        for b in branches
        if isinstance(b, Mapping)
        and "const" in b.get("if", {}).get("properties", {}).get("widget", {})
    )
    blocks: dict[str, BlockInfo] = {}
    for branch in branches:
        condition = branch.get("if", {}).get("properties", {}).get("widget", {})
        if "const" not in condition:
            continue
        name = str(condition["const"])
        block = _ui_block(name, branch.get("then", {}).get("properties", {}), definitions, widgets)
        # tess-ui writes `x-names` inside the branch's `then`; it is also read on the branch itself
        table = branch.get("then", {}).get("x-names") or branch.get("x-names")
        blocks[name] = replace(block, names=_names(table))
    return Schema("ui-widget", blocks, widgets, global_names=_names(data.get("x-globals")))


# ---- reading a file


def from_data(data: Mapping[str, Any]) -> Schema:
    """The schema an export describes, told apart by its content (never by guessing a name).

    Raises `ValueError` for anything it cannot read, a damaged or too different export included:
    the file is written by another program and the language server must not fall over on it.
    """
    try:
        if "schema_version" in data and ("roots" in data or "blocks" in data):
            return from_shell_export(data)
        if "allOf" in data and "definitions" in data:
            return from_ui_widget_schema(data)
    except (AttributeError, TypeError, KeyError, IndexError) as error:
        raise ValueError(f"the export is not shaped as expected ({error!r})") from error
    raise ValueError("not a schema export this language server reads")


def load(path: str | Path) -> Schema:
    """Reads a schema export from a file. Raises `ValueError` (or `OSError`) when it cannot."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: not a JSON object")
    return from_data(data)
