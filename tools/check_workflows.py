#!/usr/bin/env python3
"""Check the workflow files: valid YAML, every job has `runs-on`, every `needs` names a job.

    python3 tools/check_workflows.py

An invalid workflow file makes Forgejo create no job for it, so its own checks cannot report the
fault. `.forgejo/workflows/lint-workflows.yml` runs this script from a file of its own. Needs
PyYAML.
"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = (".forgejo/workflows", ".github/workflows")


def problems(path: Path) -> list[str]:
    """What is wrong with one workflow file; the empty list when it is fine."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        return [f"not valid YAML: {error}"]
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), dict):
        return ["no `jobs` mapping"]
    found = []
    jobs = data["jobs"]
    for name, job in jobs.items():
        if not isinstance(job, dict):
            found.append(f"job {name}: not a mapping")
            continue
        if "runs-on" not in job and "uses" not in job:
            found.append(f"job {name}: no `runs-on`")
        needs = job.get("needs", [])
        for need in [needs] if isinstance(needs, str) else needs:
            if need not in jobs:
                found.append(f"job {name}: needs `{need}`, which is not a job of this file")
    return found


def main() -> int:
    files = sorted(f for folder in FOLDERS for f in (ROOT / folder).glob("*.y*ml"))
    failed = 0
    for path in files:
        for problem in problems(path):
            print(f"{path.relative_to(ROOT)}: {problem}")
            failed += 1
    print(f"{len(files)} workflow files checked, {failed} problems")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
