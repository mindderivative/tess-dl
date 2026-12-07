#!/usr/bin/env python3
"""Writes what `tess_dl.tokenize` reads in the sample files and the valid corpus files, as JSON.

    python editors/vscode/tools/dump_tokens.py > tokens.json

`test/drift.js` reads this and checks that the grammar, run by vscode-textmate (the engine VS Code
uses), gives every token the scope `scope-map.json` names for its kind.
"""

import json
import sys
from pathlib import Path

import tess_dl

ROOT = Path(__file__).resolve().parents[3]
EDITOR = ROOT / "editors" / "vscode"


def files() -> list[Path]:
    corpus = sorted(
        p
        for p in (ROOT / "tests" / "corpus").rglob("*.tdl")
        if p.parent.name not in {"errors", "edits"} and not p.name.endswith(".result.tdl")
    )
    return [*sorted((EDITOR / "test" / "samples").glob("*.tdl")), *corpus]


def main() -> int:
    out = []
    for path in files():
        text = path.read_bytes().decode("utf-8")
        text = "\n".join(
            line.removesuffix("\r") for line in text.removeprefix("\ufeff").split("\n")
        )
        tokens = [
            [t.kind.value, t.line, t.start_col, t.end_col, t.text] for t in tess_dl.tokenize(text)
        ]
        out.append({"file": str(path.relative_to(ROOT)), "text": text, "tokens": tokens})
    json.dump(out, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
