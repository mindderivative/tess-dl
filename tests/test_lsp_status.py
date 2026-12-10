"""`python -m tess_dl.lsp --status`: the report the editor's status command shows."""

import json
import os
import subprocess
import sys

import pytest

from tess_dl.lsp.status import status


def test_a_view_without_its_schema_file_is_told_how_to_get_one(tmp_path):
    report = status(["--status", "--root", str(tmp_path), "--file", str(tmp_path / "A_View.tdl")])
    assert report["schema"] is None
    assert "tesserae schema --project" in report["why"]


def test_a_file_with_no_setting_is_told_to_add_one(tmp_path):
    report = status(["--status", "--root", str(tmp_path), "--file", str(tmp_path / "Shell_x.tdl")])
    assert report["schema"] is None
    assert "tdl.schemas" in report["why"]


def test_a_schema_that_is_missing_or_damaged_is_named_with_the_reason(tmp_path):
    args = ["--status", "--root", str(tmp_path), "--schema", "*.tdl=s.json", "--file", "a.tdl"]
    assert str(tmp_path / "s.json") == status(args)["schema"]
    assert "cannot be read" in status(args)["why"]
    (tmp_path / "s.json").write_text("[]")
    assert "not a JSON object" in status(args)["why"]


def test_the_versions_are_reported_and_the_command_prints_json(tmp_path):
    report = status(["--status"])
    assert report["versions"]["tesserae-dl"]
    assert report["schema"] is None  # no file named
    done = subprocess.run(
        [sys.executable, "-m", "tess_dl.lsp", "--status", "--root", str(tmp_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert set(json.loads(done.stdout)["versions"]) == {"tesserae-dl", "pygls", "tesserae-el"}


@pytest.mark.parametrize("file", [None, "x.tdl"])
def test_status_never_raises_on_a_folder_less_run(file):
    args = ["--status"] + (["--file", file] if file else [])
    assert "versions" in status(args)


def test_a_schema_older_than_a_view_is_reported_stale(tmp_path):
    from test_lsp_completion import UI_SCHEMA

    schema = tmp_path / ".tesserae" / "tess-ui-widget-schema.json"
    schema.parent.mkdir()
    schema.write_text(json.dumps(UI_SCHEMA))
    (tmp_path / "Views").mkdir()
    view = tmp_path / "Views" / "A_View.tdl"
    view.write_text("---\nTDL: 0.2\nName: T\n---\nContainer { }\n")
    os.utime(schema, (2_000_000_000, 2_000_000_000))  # written after the view and the install
    args = ["--status", "--root", str(tmp_path), "--file", str(view)]
    assert status(args)["stale"] == []
    os.utime(view, (2_000_000_100, 2_000_000_100))
    assert status(args)["stale"] == ["views"]
    assert "stale" not in status(["--status", "--root", str(tmp_path), "--file", "x.tdl"])
