#!/usr/bin/env python3
"""Builds `syntaxes/tdl.tmLanguage.json`, the TextMate grammar of TDL, from the pieces below.

    python3 editors/vscode/tools/build_grammar.py           # write the file
    python3 editors/vscode/tools/build_grammar.py --check   # fail when the file is out of date

The grammar has two variants of every value rule (a value in a property, in a list, in a call, in
the metadata) that differ only in what ends a bare value, so it is written here once and generated.
`scope-map.json` says which scope each `tess_dl.TokenKind` gets; `tests/test_vscode_grammar.py`
tokenizes files with this grammar and with `tess_dl.tokenize` and compares them.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
TARGET = HERE / "syntaxes" / "tdl.tmLanguage.json"

NAME = r"[A-Za-z][A-Za-z0-9_]*"
NUMBER = r"(?:-?[0-9]+(?:\.[0-9]+)?|[0-9]+%)"
CONSTANT = r"(?:true|false|null|[A-Z][A-Z0-9_]*)"
# What may follow a whole bare value: the end of it in a property, a list, a call or the metadata.
END = {
    "property": r"(?=[ \t]*(?:[,}]|$)|[ \t]+#)",
    "list": r"(?=[ \t]*(?:[,}\]]|$)|[ \t]+#)",
    "call": r"(?=[ \t,)(\[\]{#\"'<]|$)",
    "metadata": r"(?=[ \t]*$|[ \t]+#)",
}
# Text that is none of the above: one run, up to what ends a value (a slot `<|` ends it too).
TEXT = {
    "property": r"[^ \t,{}\n](?:[^,{}<\n]|<(?!\|))*?(?=[ \t]+#|[ \t]*(?:[{,}]|<\||$))",
    "list": r"[^ \t,{}\]\n](?:[^,{}\]<\n]|<(?!\|))*?(?=[ \t]+#|[ \t]*(?:[{,}\]]|<\||$))",
    "call": r"[^ \t,)(\[\]{#\"'<]+|<(?!\|)",
    "metadata": r"[^ \t\n][^\n]*?(?=[ \t]+#|[ \t]*$)",
}


def scope(name: str) -> str:
    return f"{name}.tdl"


def include(name: str) -> dict:
    return {"include": f"#{name}"}


def invalid(name: str) -> str:
    return scope(f"invalid.illegal.{name}")


def value_patterns(where: str) -> list[dict]:
    """The patterns that read one value, for a value in `where` (property, list, call, metadata)."""
    kind = "call" if where == "call-list" else where  # a list in a call reads values like a call
    end = END[kind]
    out: list[dict] = []
    if where == "metadata":
        out.append(include("bare-hash-start"))
        out.append(include("comment"))
        out += [include("string-double"), include("string-single")]
    elif kind == "call":
        out += [include("comment-in-call"), include("bare-hash-in-call")]
        out += [include("string-double"), include("string-single"), include("slot")]
        out += [
            include("comma")
            if where == "call-list"
            else {"match": ",", "name": invalid("in-call")},
            {"match": r"\{", "name": invalid("in-call")},
            include("call-list"),
            include("call"),
        ]
    elif where == "list":
        out += [include("comma"), include("bare-hash-in-list"), include("comment")]
        out += [include("string-double"), include("string-single"), include("slot")]
        out += [include("list"), include("call")]
    else:
        out += [include("bare-hash-start"), include("comment")]
        out += [include("string-double"), include("string-single"), include("slot")]
        out += [include("list"), include("call")]
    out += [
        {"match": f"{NUMBER}{end}", "name": scope("constant.numeric")},
        {"match": f"{CONSTANT}{end}", "name": scope("constant.language")},
        {"match": f"{NAME}{end}", "name": scope("meta.identifier")},
    ]
    if where in ("property", "list"):
        out.append({"match": r"\{", "name": scope("invalid.illegal.brace-in-value")})
    out.append({"match": TEXT[kind], "name": scope("meta.text")})
    return out


def build() -> dict:
    repository: dict[str, dict] = {
        "comment": {"match": r"#[^\n]*", "name": scope("comment.line.number-sign")},
        "comma": {"match": ",", "name": scope("punctuation.separator.comma")},
        "comment-in-call": {
            "match": r"#(?=[ \t]|$)[^\n]*",
            "name": scope("comment.line.number-sign"),
        },
        "bare-hash-start": {
            "match": r"\G#(?![ \t]|$)[^ \t,}\n]*",
            "name": scope("invalid.illegal.bare-hash"),
        },
        "bare-hash-in-list": {
            "match": r"#(?![ \t]|$)[^ \t,}\]\n]*",
            "name": scope("invalid.illegal.bare-hash"),
        },
        "bare-hash-in-call": {
            "match": r"#(?![ \t]|$)[^ \t,)\n]*",
            "name": scope("invalid.illegal.bare-hash"),
        },
        "string-double": {
            "patterns": [
                {"match": r'"(?:[^"\\\n]|\\.)*"', "name": scope("string.quoted.double")},
                {"match": r'"[^\n]*', "name": scope("invalid.illegal.unclosed-string")},
            ]
        },
        "string-single": {
            "patterns": [
                {"match": r"'(?:[^'\\\n]|\\.)*'", "name": scope("string.quoted.single")},
                {"match": r"'[^\n]*", "name": scope("invalid.illegal.unclosed-string")},
            ]
        },
        # A slot: `<| expression |>`. The expression is TEL's: the fragment `source.tel`, when it is
        # installed, colors it. A quoted string keeps a `|>` inside it, so the end rule goes last.
        "slot": {
            "name": scope("meta.slot"),
            "begin": r"(<\|)",
            "beginCaptures": {"1": {"name": scope("punctuation.section.embedded.begin")}},
            "end": r"(\|>)|$",
            "endCaptures": {"1": {"name": scope("punctuation.section.embedded.end")}},
            "contentName": scope("meta.embedded.expression"),
            "applyEndPatternLast": 1,
            "patterns": [
                {"include": "source.tel"},
                {"match": r'"(?:[^"\\\n]|\\.)*"'},
                {"match": r"'(?:[^'\\\n]|\\.)*'"},
            ],
        },
        # A list inside a call: the same values as the call, and a `,` between them.
        "call-list": {
            "name": scope("meta.list"),
            "begin": r"\[",
            "beginCaptures": {"0": {"name": scope("punctuation.section.brackets.begin")}},
            "end": r"(\])|$",
            "endCaptures": {"1": {"name": scope("punctuation.section.brackets.end")}},
            "patterns": value_patterns("call-list"),
        },
        "list": {
            "name": scope("meta.list"),
            "begin": r"\[",
            "beginCaptures": {"0": {"name": scope("punctuation.section.brackets.begin")}},
            "end": r"(\])|(?=\})",
            "endCaptures": {"1": {"name": scope("punctuation.section.brackets.end")}},
            "patterns": value_patterns("list"),
        },
        "call": {
            "name": scope("meta.call"),
            "begin": f"({NAME})(\\()",
            "beginCaptures": {
                "1": {"name": scope("meta.function-call")},
                "2": {"name": scope("punctuation.section.parens.begin")},
            },
            "end": r"(\))|$",
            "endCaptures": {"1": {"name": scope("punctuation.section.parens.end")}},
            "patterns": value_patterns("call"),
        },
        # `Key: value`: the value ends at a `,`, a `}`, a comment or the end of the line.
        "property": {
            "name": scope("meta.property"),
            "begin": f"(?<![A-Za-z0-9_])({NAME})[ \\t]*(:)[ \\t]*",
            "beginCaptures": {
                "1": {"name": scope("support.type.property-name")},
                "2": {"name": scope("punctuation.separator.key-value")},
            },
            "end": r"(?=[ \t]*[,}])|(?=[ \t]+#)|$",
            "patterns": value_patterns("property"),
        },
        # `If <| c |> {`, `Else {`, `For i In <| xs |> Key <| i |> {`: up to the `{` of the body.
        "header": {
            "name": scope("meta.header"),
            "begin": r"(?<![A-Za-z0-9_])(If|For|Else)(?![A-Za-z0-9_])",
            "beginCaptures": {"1": {"name": scope("keyword.control")}},
            "end": r"(?=\{)|$",
            "patterns": [
                include("comment"),
                include("slot"),
                include("comma"),
                {
                    "match": r"(?<![A-Za-z0-9_])(In|Key)(?![A-Za-z0-9_])",
                    "name": scope("keyword.control"),
                },
                {"match": NAME, "name": scope("meta.identifier")},
            ],
        },
        "block": {
            "name": scope("meta.block"),
            "begin": r"\{",
            "beginCaptures": {"0": {"name": scope("punctuation.section.block.begin")}},
            "end": r"\}",
            "endCaptures": {"0": {"name": scope("punctuation.section.block.end")}},
            "patterns": [include("entries")],
        },
        "entries": {
            "patterns": [
                include("comment"),
                include("comma"),
                include("header"),
                include("property"),
                {
                    "match": f"(?<![A-Za-z0-9_]){NAME}(?=[ \\t]*\\{{)",
                    "name": scope("entity.name.type.block"),
                },
                include("block"),
                include("slot"),
                {"match": NAME, "name": scope("meta.identifier")},
                {"match": r"\r+"},  # a lone carriage return is whitespace (G6)
                {"match": r"[^ \t\r,{}#\n][^ \t\r,{}\n]*", "name": scope("invalid.illegal.entry")},
            ]
        },
        # The metadata block between the two `---` lines: `Key: value`, comments.
        "metadata-entry": {
            "name": scope("meta.property"),
            "begin": f"^[ \\t]*({NAME})[ \\t]*(:)[ \\t]*",
            "beginCaptures": {
                "1": {"name": scope("support.type.property-name")},
                "2": {"name": scope("punctuation.separator.key-value")},
            },
            "end": "$",
            "patterns": value_patterns("metadata"),
        },
        "metadata": {
            "name": scope("meta.metadata"),
            "begin": r"\A(---)[ \t]*$",
            "beginCaptures": {"1": {"name": scope("punctuation.definition.metadata")}},
            "end": r"^(---)[ \t]*$",
            "endCaptures": {"1": {"name": scope("punctuation.definition.metadata")}},
            "patterns": [
                include("comment"),
                include("metadata-entry"),
                {"match": r"[^ \t\n][^\n]*", "name": scope("invalid.illegal.metadata")},
            ],
        },
    }
    return {
        "$schema": (
            "https://raw.githubusercontent.com/martinring/tmlanguage/master/tmlanguage.json"
        ),
        "name": "TDL (Tesserae Data Language)",
        "scopeName": "source.tdl",
        "fileTypes": ["tdl"],
        "patterns": [
            include("metadata"),
            include("entries"),
            {"match": r"\}", "name": scope("invalid.illegal.stray-close")},
        ],
        "repository": repository,
    }


def render() -> str:
    return json.dumps(build(), indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--check" in argv:
        if TARGET.read_text(encoding="utf-8") != text:
            print(f"{TARGET} is out of date: run tools/build_grammar.py", file=sys.stderr)
            return 1
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
