"""The TDL language server (needs the `lsp` extra: `pip install "tesserae-dl[lsp]"`).

A thin layer: it keeps the open documents (full sync), calls `tess_dl.lsp.service` and turns its
plain results into protocol messages. Start it with `tdl-language-server` or
`python -m tess_dl.lsp`; it speaks the language server protocol on stdin and stdout.
"""

from .. import __version__
from . import service

try:
    from lsprotocol import types
    from pygls.lsp.server import LanguageServer
except ImportError as error:  # the extra is not installed
    raise ImportError(
        'The TDL language server needs pygls: pip install "tesserae-dl[lsp]"'
    ) from error

server = LanguageServer(
    "tdl-language-server",
    __version__,
    text_document_sync_kind=types.TextDocumentSyncKind.Full,
)


def _range(r: service.Range) -> types.Range:
    return types.Range(
        start=types.Position(line=r.start.line, character=r.start.character),
        end=types.Position(line=r.end.line, character=r.end.character),
    )


def _diagnostic(uri: str, d: service.Diagnostic) -> types.Diagnostic:
    related = [
        types.DiagnosticRelatedInformation(
            location=types.Location(uri=uri, range=_range(r.range)), message=r.message
        )
        for r in d.related
    ]
    return types.Diagnostic(
        range=_range(d.range),
        message=d.message,
        severity=types.DiagnosticSeverity(d.severity),
        code=d.code,
        source=d.source,
        related_information=related or None,
    )


def _symbol(s: service.Symbol) -> types.DocumentSymbol:
    return types.DocumentSymbol(
        name=s.name,
        detail=s.detail or None,
        kind=types.SymbolKind(s.kind),
        range=_range(s.range),
        selection_range=_range(s.selection_range),
        children=[_symbol(child) for child in s.children] or None,
    )


def _text(uri: str) -> str:
    return server.workspace.get_text_document(uri).source


def _publish(uri: str) -> None:
    found = service.diagnostics(_text(uri))
    server.text_document_publish_diagnostics(
        types.PublishDiagnosticsParams(uri=uri, diagnostics=[_diagnostic(uri, d) for d in found])
    )


@server.feature(types.TEXT_DOCUMENT_DID_OPEN)
def did_open(ls: LanguageServer, params: types.DidOpenTextDocumentParams) -> None:
    _publish(params.text_document.uri)


@server.feature(types.TEXT_DOCUMENT_DID_CHANGE)
def did_change(ls: LanguageServer, params: types.DidChangeTextDocumentParams) -> None:
    _publish(params.text_document.uri)


@server.feature(types.TEXT_DOCUMENT_DID_CLOSE)
def did_close(ls: LanguageServer, params: types.DidCloseTextDocumentParams) -> None:
    ls.text_document_publish_diagnostics(
        types.PublishDiagnosticsParams(uri=params.text_document.uri, diagnostics=[])
    )


@server.feature(types.TEXT_DOCUMENT_DOCUMENT_SYMBOL)
def document_symbol(
    ls: LanguageServer, params: types.DocumentSymbolParams
) -> list[types.DocumentSymbol]:
    return [_symbol(s) for s in service.document_symbols(_text(params.text_document.uri))]


@server.feature(types.TEXT_DOCUMENT_FOLDING_RANGE)
def folding_range(ls: LanguageServer, params: types.FoldingRangeParams) -> list[types.FoldingRange]:
    return [
        types.FoldingRange(start_line=start, end_line=end, kind=types.FoldingRangeKind.Region)
        for start, end in service.folding_ranges(_text(params.text_document.uri))
    ]


@server.feature(types.TEXT_DOCUMENT_FORMATTING)
def formatting(ls: LanguageServer, params: types.DocumentFormattingParams) -> list[types.TextEdit]:
    return [
        types.TextEdit(range=_range(edit.range), new_text=edit.new_text)
        for edit in service.format_edits(_text(params.text_document.uri))
    ]


def main() -> None:
    """Runs the server on stdin and stdout."""
    server.start_io()


if __name__ == "__main__":
    main()
