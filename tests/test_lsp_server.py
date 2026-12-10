"""The language server over stdio, with a minimal JSON-RPC client (needs the `lsp` extra)."""

import json
import queue
import subprocess
import sys
import threading

import pytest

pytest.importorskip("pygls")

from layouts import HEAD  # noqa: E402

URI = "file:///work/Main.tdl"
BROKEN = HEAD + 'Shell {\n  Monitor {\n    Name: Main\n    A: "open\n  }\n}\n'


class Client:
    def __init__(self, *args: str) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-m", "tess_dl.lsp", *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self.messages: queue.Queue[dict] = queue.Queue()
        self.next_id = 0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        out = self.process.stdout
        while True:
            length = 0
            while True:
                line = out.readline()
                if not line:
                    return
                if line in (b"\r\n", b"\n"):
                    break
                if line.lower().startswith(b"content-length:"):
                    length = int(line.split(b":")[1])
            self.messages.put(json.loads(out.read(length)))

    def send(self, message: dict) -> None:
        body = json.dumps({"jsonrpc": "2.0", **message}).encode()
        self.process.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.process.stdin.flush()

    def request(self, method: str, params: dict) -> object:
        self.next_id += 1
        self.send({"id": self.next_id, "method": method, "params": params})
        return self.wait(lambda m: m.get("id") == self.next_id)["result"]

    def notify(self, method: str, params: dict) -> None:
        self.send({"method": method, "params": params})

    def wait(self, wanted) -> dict:
        while True:
            message = self.messages.get(timeout=20)
            if wanted(message):
                return message

    def close(self) -> None:
        try:
            self.request("shutdown", None)
            self.notify("exit", None)
            self.process.wait(timeout=10)
        finally:
            self.process.kill()


def start(*args: str) -> Client:
    c = Client(*args)
    result = c.request("initialize", {"processId": None, "rootUri": None, "capabilities": {}})
    c.notify("initialized", {})
    c.capabilities = result["capabilities"]
    return c


@pytest.fixture
def client():
    c = start()
    yield c
    c.close()


@pytest.fixture
def project(tmp_path):
    """A project folder with the widget schema where `tesserae schema --project` writes it."""
    from test_lsp_completion import UI_SCHEMA

    (tmp_path / ".tesserae").mkdir()
    (tmp_path / ".tesserae" / "tess-ui-widget-schema.json").write_text(json.dumps(UI_SCHEMA))
    return tmp_path


def open_document(client: Client, text: str) -> None:
    client.notify(
        "textDocument/didOpen",
        {"textDocument": {"uri": URI, "languageId": "tdl", "version": 1, "text": text}},
    )


def test_the_server_offers_diagnostics_outline_folding_and_formatting(client):
    caps = client.capabilities
    assert caps["documentSymbolProvider"]
    assert caps["foldingRangeProvider"]
    assert caps["documentFormattingProvider"]


def test_opening_a_broken_file_publishes_its_errors(client):
    open_document(client, BROKEN)
    message = client.wait(lambda m: m.get("method") == "textDocument/publishDiagnostics")
    found = message["params"]["diagnostics"]
    assert message["params"]["uri"] == URI
    assert [d["code"] for d in found] == ["tdl-unclosed-string"]
    assert found[0]["range"]["start"] == {"line": 7, "character": 7}
    assert found[0]["source"] == "tess_dl"


def test_changing_the_text_clears_the_errors(client):
    open_document(client, BROKEN)
    client.wait(lambda m: m.get("method") == "textDocument/publishDiagnostics")
    client.notify(
        "textDocument/didChange",
        {
            "textDocument": {"uri": URI, "version": 2},
            "contentChanges": [{"text": HEAD + "Shell { }\n"}],
        },
    )
    message = client.wait(lambda m: m.get("method") == "textDocument/publishDiagnostics")
    assert message["params"]["diagnostics"] == []


def test_the_outline_and_the_folds_come_over_the_wire(client):
    open_document(client, BROKEN)
    symbols = client.request("textDocument/documentSymbol", {"textDocument": {"uri": URI}})
    assert [s["name"] for s in symbols] == ["Shell"]
    assert [(c["name"], c["detail"]) for c in symbols[0]["children"]] == [("Monitor", "Main")]
    folds = client.request("textDocument/foldingRange", {"textDocument": {"uri": URI}})
    assert {"startLine": 4, "endLine": 8, "kind": "region"} in folds


def test_formatting_returns_the_whole_document_edit(client):
    open_document(client, HEAD + "Shell {   Width: 1 }\n")
    edits = client.request(
        "textDocument/formatting",
        {"textDocument": {"uri": URI}, "options": {"tabSize": 2, "insertSpaces": True}},
    )
    assert edits[0]["newText"] == HEAD + "Shell {\n  Width: 1\n}\n"


def uri_of(path) -> str:
    return path.as_uri()


def position_of(text: str, marker: str = "|") -> tuple[str, dict]:
    index = text.index(marker)
    before = text[:index]
    where = {"line": before.count("\n"), "character": len(before.rsplit("\n", 1)[-1])}
    return text.replace(marker, "", 1), where


def test_a_view_is_completed_and_documented_from_the_projects_schema(project):
    file = project / "Views" / "Main_View.tdl"
    text, where = position_of(HEAD + "Container {\n  Style {\n    Corn|\n  }\n}\n")
    c = start("--root", str(project))
    try:
        c.notify(
            "textDocument/didOpen",
            {
                "textDocument": {
                    "uri": uri_of(file),
                    "languageId": "tdl",
                    "version": 1,
                    "text": text,
                }
            },
        )
        items = c.request(
            "textDocument/completion", {"textDocument": {"uri": uri_of(file)}, "position": where}
        )
        listed = items["items"] if isinstance(items, dict) else items
        assert [i["label"] for i in listed] == ["Corner_Radius"]
        assert listed[0]["documentation"]["value"] == "How round the corners are."
        hover_at = {"line": 4, "character": 1}  # on `Container` in the text without the marker
        found = c.request(
            "textDocument/hover", {"textDocument": {"uri": uri_of(file)}, "position": hover_at}
        )
        assert found["contents"]["value"] == "**Container**"  # the schema has no doc for it
    finally:
        c.close()


def test_a_file_with_no_schema_gets_no_completion_and_a_setting_maps_one(project):
    other = project / "Shell_Main.tdl"
    text, where = position_of(HEAD + "Button {\n  Vari|\n}\n")
    params = {"textDocument": {"uri": uri_of(other)}, "position": where}
    opened = {
        "textDocument": {"uri": uri_of(other), "languageId": "tdl", "version": 1, "text": text}
    }
    c = start("--root", str(project))
    try:
        c.notify("textDocument/didOpen", opened)
        assert c.request("textDocument/completion", params) in (
            None,
            [],
            {"isIncomplete": False, "items": []},
        )
    finally:
        c.close()
    mapped = start(
        "--root",
        str(project),
        "--schema",
        "Shell_*.tdl=.tesserae/tess-ui-widget-schema.json",
    )
    try:
        mapped.notify("textDocument/didOpen", opened)
        items = mapped.request("textDocument/completion", params)
        listed = items["items"] if isinstance(items, dict) else items
        assert [i["label"] for i in listed] == ["Variant"]
    finally:
        mapped.close()


def test_views_know_each_other_over_the_wire(tmp_path):
    views = tmp_path / "Views"
    views.mkdir()
    a, b = views / "A_View.tdl", views / "B_View.tdl"
    a.write_text(HEAD + "Container {\n  Children {\n    B { }\n  }\n}\n")
    b.write_text(HEAD + "Container { }\n")
    c = start("--root", str(tmp_path))
    try:
        assert c.capabilities["definitionProvider"]
        c.notify(
            "textDocument/didOpen",
            {
                "textDocument": {
                    "uri": uri_of(a),
                    "languageId": "tdl",
                    "version": 1,
                    "text": a.read_text(),
                }
            },
        )
        first = c.wait(lambda m: m.get("method") == "textDocument/publishDiagnostics")
        assert first["params"]["diagnostics"] == []
        on_b = {"textDocument": {"uri": uri_of(a)}, "position": {"line": 6, "character": 5}}
        found = c.request("textDocument/definition", on_b)
        assert found["uri"] == uri_of(b)
        shown = c.request("textDocument/hover", on_b)
        assert "`Views/B_View.tdl`" in shown["contents"]["value"]
        b.write_text(HEAD + "Container {\n  Children {\n    A { }\n  }\n}\n")  # B now calls A
        c.notify("textDocument/didSave", {"textDocument": {"uri": uri_of(b)}})
        again = c.wait(lambda m: m.get("method") == "textDocument/publishDiagnostics")
        (cycle,) = again["params"]["diagnostics"]
        assert cycle["message"] == "view A includes itself (A -> B -> A)"
        assert cycle["range"]["start"] == {"line": 6, "character": 4}
    finally:
        c.close()
