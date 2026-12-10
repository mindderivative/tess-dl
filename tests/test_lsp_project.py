"""What the views of a project say about each other: calls, cycles, unknown names, params."""

import pytest

from layouts import HEAD
from tess_dl.lsp.project import Project, stem


def view(body: str) -> str:
    return HEAD + body


def write(root, name: str, body: str):
    folder = root / "Views"
    folder.mkdir(exist_ok=True)
    path = folder / f"{name}_View.tdl"
    path.write_text(view(body))
    return path


def tree(root, **views: str) -> Project:
    for name, body in views.items():
        write(root, name, body)
    return Project(root)


def codes(found) -> list[str]:
    return [d.code for d in found]


def check(project: Project, name: str, known=None):
    path = project.index()[name]
    return project.diagnostics(path, path.read_text(), known)


def test_a_view_that_calls_itself_is_told_with_the_chain(tmp_path):
    project = tree(tmp_path, Main="Container {\n  Children {\n    Main { }\n  }\n}\n")
    (found,) = check(project, "Main")
    assert found.message == "view Main includes itself (Main -> Main)"
    assert found.code == "tdl-view-cycle"
    assert (found.range.start.line, found.range.start.character) == (6, 4)  # on the call's name
    assert found.range.end.character == 8


def test_a_cycle_through_other_views_names_every_step_and_only_its_members_are_told(tmp_path):
    project = tree(
        tmp_path,
        A="Container {\n  Children {\n    B { }\n  }\n}\n",
        B="Container {\n  Children {\n    C { }\n  }\n}\n",
        C="Container {\n  Children {\n    A { }\n    Leaf { }\n  }\n}\n",
        Leaf="Container { }\n",
        Outside="Container {\n  Children {\n    A { }\n  }\n}\n",
    )
    assert [d.message for d in check(project, "A")] == ["view A includes itself (A -> B -> C -> A)"]
    assert [d.message for d in check(project, "C")] == ["view C includes itself (C -> A -> B -> C)"]
    assert check(project, "Leaf") == []
    assert check(project, "Outside") == []  # it calls a cycle but is not in it


def test_a_call_inside_if_and_for_counts(tmp_path):
    body = (
        "Container {\n  Children {\n"
        "    If <| a |> {\n      Main { }\n    }\n"
        "    For x In <| xs |> Key <| x |> {\n      Main { }\n    }\n"
        "  }\n}\n"
    )
    project = tree(tmp_path, Main=body)
    assert codes(check(project, "Main")) == ["tdl-view-cycle", "tdl-view-cycle"]


def test_the_keys_of_a_node_are_not_calls(tmp_path):
    body = "Container {\n  Style { Gap: 4 }\n  Handlers { On_Click: save }\n}\n"
    project = tree(tmp_path, Main=body, Style="Container { }\n")
    assert check(project, "Main") == []  # `Style { }` is not a node, though a view is called Style


def test_a_required_param_a_call_leaves_out_is_named(tmp_path):
    project = tree(
        tmp_path,
        Stat=(
            "Container {\n  Params {\n    Label { Type: str, Required: true }\n"
            '    Unit { Type: str, Default: "" }\n    Size: enum\n  }\n}\n'
        ),
        Main=(
            "Container {\n  Children {\n    Stat { Unit: kg }\n    Stat { Label: Users }\n  }\n}\n"
        ),
    )
    (found,) = check(project, "Main")
    assert found.message == "Stat: 'label' is required"
    assert found.code == "tdl-missing-param"
    assert found.range.start.line == 6  # the first call only


def test_a_params_list_makes_each_name_required(tmp_path):
    project = tree(
        tmp_path,
        Pair="Container {\n  Params: [Title, Icon]\n}\n",
        Main="Container {\n  Children {\n    Pair { Title: x }\n  }\n}\n",
    )
    assert [d.message for d in check(project, "Main")] == ["Pair: 'icon' is required"]


def test_an_unknown_node_is_a_warning_only_when_the_widgets_are_known(tmp_path):
    project = tree(
        tmp_path,
        Main="Container {\n  Children {\n    Buton { }\n    Button { }\n    Local { }\n  }\n}\n",
        Local="Container { }\n",
    )
    assert check(project, "Main") == []  # nothing says what is known
    (found,) = check(project, "Main", frozenset({"Container", "Button"}))
    assert (found.code, found.severity) == ("tdl-unknown-view", 2)
    assert "'Buton'" in found.message


def test_a_file_that_is_not_a_view_or_has_no_root_is_left_alone(tmp_path):
    project = tree(tmp_path, Main="Container {\n  Children {\n    Main { }\n  }\n}\n")
    text = view("Container {\n  Children {\n    Main { }\n  }\n}\n")
    assert project.diagnostics(tmp_path / "Shell_x.tdl", text) == []
    assert Project(None).diagnostics(tmp_path / "Main_View.tdl", text) == []
    assert project.diagnostics(None, text) == []


def test_the_views_folder_wins_and_hidden_and_build_folders_are_skipped(tmp_path):
    for folder in ("shared", "Views", ".git", "build", "venv"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "Dup_View.tdl").write_text(view("Container { }\n"))
    (tmp_path / "venv" / "pyvenv.cfg").write_text("")
    (tmp_path / "shared" / "Only_View.tdl").write_text(view("Container { }\n"))
    index = Project(tmp_path).index()
    assert index["Dup"] == tmp_path / "Views" / "Dup_View.tdl"
    assert sorted(index) == ["Dup", "Only"]


def test_definition_and_hover_on_a_called_view(tmp_path):
    project = tree(
        tmp_path,
        Stat=(
            "Container {\n  Params {\n    Label { Type: str, Required: true }\n"
            "    Unit: str\n  }\n}\n"
        ),
        Main="Container {\n  Children {\n    Stat { Label: x }\n  }\n}\n",
    )
    text = (tmp_path / "Views" / "Main_View.tdl").read_text()
    path, where = project.definition(text, 6, 5)
    assert path == tmp_path / "Views" / "Stat_View.tdl"
    assert (where.start.line, where.start.character) == (0, 0)
    markdown, span = project.hover(text, 6, 5)
    assert "`Views/Stat_View.tdl`" in markdown
    assert "`label` (required)" in markdown and "`unit`" in markdown
    assert (span.start.character, span.end.character) == (4, 8)
    assert project.definition(text, 6, 12) is None  # on the key, not the name
    assert project.definition(text, 4, 4) is None  # `Children` is not a view


def test_columns_are_utf16_after_a_wide_character(tmp_path):
    project = tree(tmp_path, Main="Container {\n  Children {\n    Main { }\n  }\n}\n")
    text = view('Container {\n  Name: "\U0001f600"\n  Children {\n    Main { }\n  }\n}\n')
    (found,) = project.diagnostics(tmp_path / "Views" / "Main_View.tdl", text)
    assert (found.range.start.line, found.range.start.character) == (7, 4)


@pytest.mark.parametrize("name", ["Main_View.tdl", "a/b/Main_View.tdl"])
def test_stem(name):
    assert stem(name) == "Main"


@pytest.mark.parametrize("name", ["_View.tdl", "Main_Shell.tdl", "Main_View.tdl.bak"])
def test_stem_of_a_file_that_is_not_a_view(name):
    assert stem(name) is None


def test_no_text_or_position_makes_the_project_calls_raise(tmp_path):
    from hypothesis import HealthCheck, given, settings
    from hypothesis import strategies as st

    project = tree(
        tmp_path, Main="Container {\n  Children {\n    Main { }\n  }\n}\n", Leaf="Container { }\n"
    )
    path = tmp_path / "Views" / "Main_View.tdl"
    pieces = st.sampled_from(
        [
            "Main",
            "Leaf",
            " { ",
            " }",
            "Children",
            "Params",
            ": ",
            "[",
            "]",
            "\n",
            "<|",
            "|>",
            "\U0001f600",
        ]
    )

    @settings(max_examples=150, deadline=None, suppress_health_check=list(HealthCheck))
    @given(st.lists(pieces, max_size=14), st.integers(-2, 12), st.integers(-2, 30))
    def run(parts, line, character):
        text = HEAD + "".join(parts)
        project.diagnostics(path, text, frozenset({"Container"}))
        project.definition(text, line, character)
        project.hover(text, line, character)

    run()
