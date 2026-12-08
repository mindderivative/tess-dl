"""`python -m tess_dl.lsp --status`: what the editor's status command shows, as JSON.

It must work when pygls is missing (that is one of the answers), so it imports nothing of the
server. The arguments are the server's (`--root`, `--schema`) plus `--file`, the file whose schema
is reported."""

import argparse
import json
from importlib import metadata
from pathlib import Path

from . import discovery

PACKAGES = ("tesserae-dl", "pygls", "tesserae-el")


def status(argv: list[str]) -> dict[str, object]:
    parser = argparse.ArgumentParser(prog="tdl-language-server --status")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--root")
    parser.add_argument("--schema", action="append", default=[], metavar="GLOB=FILE")
    parser.add_argument("--file")
    args = parser.parse_args(argv)
    schemas = discovery.Schemas(root=Path(args.root) if args.root else None)
    for entry in args.schema:
        glob, _, name = entry.partition("=")
        if glob and name:
            schemas.mapping[glob] = name
    versions: dict[str, str | None] = {}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return {"versions": versions, **schemas.report(args.file)}


def main(argv: list[str]) -> None:
    print(json.dumps(status(argv)))
