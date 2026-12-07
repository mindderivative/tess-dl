"""Which schema completes which file (`tess_dl.lsp.discovery`)."""

import json

from tess_dl.lsp.discovery import Schemas
from test_lsp_completion import SHELL_EXPORT, UI_SCHEMA


def project(tmp_path, *, view_schema=True):
    if view_schema:
        (tmp_path / ".tesserae").mkdir()
        (tmp_path / ".tesserae" / "tess-ui-widget-schema.json").write_text(json.dumps(UI_SCHEMA))
    (tmp_path / "shell-schema.json").write_text(json.dumps(SHELL_EXPORT))
    return tmp_path


def test_a_view_uses_the_schema_the_project_writes(tmp_path):
    found = Schemas(project(tmp_path)).for_file(tmp_path / "Views" / "Main_View.tdl")
    assert found is not None and found.name == "ui-widget"


def test_nothing_is_guessed_for_other_files(tmp_path):
    schemas = Schemas(project(tmp_path))
    assert schemas.for_file(tmp_path / "Shell_Main.tdl") is None
    assert schemas.for_file(tmp_path / "Views" / "Main_Stylesheet.tdl") is None


def test_a_view_without_the_projects_schema_has_none(tmp_path):
    assert Schemas(project(tmp_path, view_schema=False)).for_file(tmp_path / "A_View.tdl") is None


def test_a_setting_maps_files_to_a_schema_and_beats_the_convention(tmp_path):
    root = project(tmp_path)
    schemas = Schemas(
        root, {"Shell_*.tdl": "shell-schema.json", "**/Views/*.tdl": "shell-schema.json"}
    )
    assert schemas.for_file(root / "Shell_Main.tdl").name == "shell"
    assert schemas.for_file(root / "Views" / "Main_View.tdl").name == "shell"
    assert schemas.for_file(root / "Other_View.tdl").name == "ui-widget"  # no setting matches


def test_a_schema_that_cannot_be_read_is_none_and_reported_once(tmp_path):
    schemas = Schemas(tmp_path, {"*.tdl": "missing.json"})
    assert schemas.for_file(tmp_path / "A.tdl") is None
    assert schemas.for_file(tmp_path / "A.tdl") is None
    assert len(schemas.errors) == 1 and "missing.json" in schemas.errors[0]
    (tmp_path / "missing.json").write_text("[]")
    assert schemas.for_file(tmp_path / "A.tdl") is None
    assert len(schemas.errors) == 2


def test_a_changed_schema_file_is_read_again(tmp_path):
    root = project(tmp_path)
    schemas = Schemas(root)
    file = root / "A_View.tdl"
    assert "Button" in schemas.for_file(file).blocks
    edited = json.loads(json.dumps(UI_SCHEMA))
    edited["allOf"] = edited["allOf"][:1]
    path = root / ".tesserae" / "tess-ui-widget-schema.json"
    path.write_text(json.dumps(edited))
    stat = path.stat()
    import os

    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10_000_000))
    assert "Button" not in schemas.for_file(file).blocks
