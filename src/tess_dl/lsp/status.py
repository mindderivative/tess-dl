"""`python -m tess_dl.lsp --status`: what the editor's status command shows, as JSON.

It must work when pygls is missing (that is one of the answers), so it imports nothing of the
server. The arguments are the server's (`--root`, `--schema`) plus `--file`, the file whose schema
is reported."""

import argparse
import json
from importlib import metadata
from pathlib import Path

from . import discovery, project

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
    report = {"versions": versions, **schemas.report(args.file)}
    stale = _stale(report, schemas.root)
    if stale is not None:
        report["stale"] = stale
    return report


def _installed_at(name: str) -> float | None:
    """When the package was installed (the time of its METADATA file), or `None`."""
    try:
        dist = metadata.distribution(name)
        for file in dist.files or ():
            if file.name == "METADATA":
                return Path(str(dist.locate_file(file))).stat().st_mtime
    except metadata.PackageNotFoundError, OSError:
        pass
    return None


def _stale(report: dict[str, object], root: Path | None) -> list[str] | None:
    """Why the project's schema file is out of date, as a list of `views` (a view file is newer)
    and `tesserae-ui` (the package was installed after the file was written); `None` when no
    schema file applies, `[]` when it is current."""
    target = report.get("schema")
    if not isinstance(target, str) or report.get("why"):
        return None
    try:
        written = Path(target).stat().st_mtime
    except OSError:
        return None
    reasons: list[str] = []
    try:
        newest = max(
            (path.stat().st_mtime for path in project.Project(root).index().values()), default=0.0
        )
    except OSError:
        newest = 0.0
    if newest > written:
        reasons.append("views")
    installed = _installed_at("tesserae-ui")
    if installed is not None and installed > written:
        reasons.append("tesserae-ui")
    return reasons


def main(argv: list[str]) -> None:
    print(json.dumps(status(argv)))
