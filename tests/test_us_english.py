"""Prose, comments, messages and identifiers use US English spelling (owner rule, 2026-12-03).

The changelog is history and is not checked. A word on the list below is a British spelling with
its US form after it; add words here when one slips in.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRITISH = {
    "colour": "color",
    "behaviour": "behavior",
    "centre": "center",
    "grey": "gray",
    "neighbour": "neighbor",
    "favour": "favor",
    "honour": "honor",
    "licence": "license",
    "labelled": "labeled",
    "artefact": "artifact",
    "judgement": "judgment",
    "cancelled": "canceled",
    "modelled": "modeled",
    "catalogue": "catalog",
    "analyse": "analyze",
    "normalise": "normalize",
    "parametrise": "parametrize",
    "serialise": "serialize",
    "initialise": "initialize",
    "organise": "organize",
    "recognise": "recognize",
    "optimise": "optimize",
    "minimise": "minimize",
    "summarise": "summarize",
    "customise": "customize",
}
PATTERN = re.compile(
    r"(?<![A-Za-z])("
    + "|".join(sorted(BRITISH, key=len, reverse=True))
    + r")(?:d|s|r|ing|ed|ation|ations)?(?![A-Za-z])",
    re.IGNORECASE,
)
FOLDERS = ("src", "docs", "tests", "benchmarks", "tools", "editors")
SUFFIXES = {".py", ".md", ".toml", ".yml", ".js", ".tdl"}
SKIP_PARTS = {"node_modules", "site", "__pycache__", ".venv", "corpus"}  # the corpus is data


def files() -> list[Path]:
    found = [ROOT / "README.md", ROOT / "pyproject.toml", ROOT / "mkdocs.yml"]
    for folder in FOLDERS:
        found += [p for p in (ROOT / folder).rglob("*") if p.suffix in SUFFIXES]
    return [
        p
        for p in found
        if p.is_file() and p != Path(__file__).resolve() and not SKIP_PARTS & set(p.parts)
    ]


def test_no_british_spelling_in_the_repository():
    found = []
    for path in files():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for match in PATTERN.finditer(line):
                word = match.group(1).lower()
                found.append(
                    f"{path.relative_to(ROOT)}:{number}: {match.group(0)!r}, write {BRITISH[word]}"
                )
    assert not found, "British spelling (the owner rule is US English):\n" + "\n".join(found[:40])


def test_the_list_finds_the_british_forms_and_not_the_american_ones():
    for word in ("colour", "Colours", "behaviour", "neighbours", "normalised", "centre", "licence"):
        assert PATTERN.search(f"a {word} here"), word
    for word in ("color", "colors", "behavior", "neighbors", "normalized", "center", "license"):
        assert not PATTERN.search(f"a {word} here"), word
