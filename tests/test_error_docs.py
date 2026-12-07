"""The error table in docs/language.md says what the code says: every code, and its hint."""

import re
from pathlib import Path

from tess_dl import errors

LANGUAGE = (Path(__file__).parent.parent / "docs" / "language.md").read_text(encoding="utf-8")
ROW = re.compile(r"^\| `(tdl-[a-z-]+)` \| .*? \| (.*?) \| .*? \|$", re.MULTILINE)
# These rows describe the hint instead of quoting it (the hint depends on the kind of mistake).
DESCRIBED = {"tdl-unexpected-text"}


def test_every_code_is_in_the_language_reference():
    missing = [code for code in errors.CODES if f"`{code}`" not in LANGUAGE]
    assert not missing, f"codes the reference does not mention: {missing}"


def test_the_hint_in_the_reference_is_the_hint_the_error_carries():
    rows = {code: hint for code, hint in ROW.findall(LANGUAGE)}
    wrong = []
    for code, (_message, hint) in errors._WORDS.items():
        if code in DESCRIBED or code not in rows:
            continue
        written = rows[code].replace("`", "")
        if not written.startswith(hint):  # a row may add an explanation after the hint
            wrong.append(f"{code}: the reference says {written!r}, the error says {hint!r}")
    assert not wrong, "\n".join(wrong)
