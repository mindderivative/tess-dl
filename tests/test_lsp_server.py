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
    def __init__(self) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-m", "tess_dl.lsp"],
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


@pytest.fixture
def client():
    c = Client()
    result = c.request("initialize", {"processId": None, "rootUri": None, "capabilities": {}})
    c.notify("initialized", {})
    c.capabilities = result["capabilities"]
    yield c
    c.close()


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
