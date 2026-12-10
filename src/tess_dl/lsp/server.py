"""The TDL language server (needs the `lsp` extra: `pip install "tesserae-dl[lsp]"`).

A thin layer: it keeps the open documents (full sync), calls `tess_dl.lsp.service` and turns its
plain results into protocol messages. Start it with `tdl-language-server` or
`python -m tess_dl.lsp`; it speaks the language server protocol on stdin and stdout.
"""

import argparse
from pathlib import Path

from .. import __version__
from . import completion, discovery, project, service
from .schema import Schema

try:
    from lsprotocol import types
    from pygls.lsp.server import LanguageServer
    from pygls.uris import from_fs_path, to_fs_path
except ImportError as error:  # the extra is not installed
    raise ImportError(
        'The TDL language server needs pygls: pip install "tesserae-dl[lsp]"'
    ) from error

server = LanguageServer(
    "tdl-language-server",
    __version__,
    text_document_sync_kind=types.TextDocumentSyncKind.Full,
)
schemas = discovery.Schemas()  # which schema completes which file; set from the command line
views = project.Project()  # the views of the project folder (`--root`), for the calls between them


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


def _known_widgets(uri: str) -> frozenset[str] | None:
    """The node names the schema of a view file knows (its widgets, and `Slot`); `None` without a
    schema, so that no name is called unknown when nothing says what is known."""
    path = to_fs_path(uri)
    found = _schema_for(uri) if path and project.stem(path) else None
    return frozenset((*found.roots, "Slot")) if found is not None and found.roots else None


def _publish(uri: str) -> None:
    text = _text(uri)
    path = to_fs_path(uri)
    found = service.diagnostics(text, path)
    try:
        found += views.diagnostics(path, text, _known_widgets(uri))
    except Exception as error:  # a project of views must not stop the file's own diagnostics
        _log_failure("project diagnostics", error)
    server.text_document_publish_diagnostics(
        types.PublishDiagnosticsParams(uri=uri, diagnostics=[_diagnostic(uri, d) for d in found])
    )


@server.feature(types.TEXT_DOCUMENT_DID_OPEN)
def did_open(ls: LanguageServer, params: types.DidOpenTextDocumentParams) -> None:
    _publish(params.text_document.uri)


@server.feature(types.TEXT_DOCUMENT_DID_CHANGE)
def did_change(ls: LanguageServer, params: types.DidChangeTextDocumentParams) -> None:
    _publish(params.text_document.uri)


@server.feature(types.TEXT_DOCUMENT_DID_SAVE)
def did_save(ls: LanguageServer, params: types.DidSaveTextDocumentParams) -> None:
    """A view that was saved changes what the other open views are told about calls to it."""
    views.refresh()
    for uri in list(ls.workspace.text_documents):
        _publish(uri)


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


_ITEM_KINDS = {
    completion.KEY: "Property",
    completion.BLOCK: "Struct",
    completion.VALUE: "EnumMember",
}


def _schema_for(uri: str) -> Schema | None:
    path = to_fs_path(uri)
    found = schemas.for_file(path) if path else None
    while schemas.errors:
        server.window_log_message(
            types.LogMessageParams(type=types.MessageType.Warning, message=schemas.errors.pop(0))
        )
    return found


def _item(item: completion.Completion) -> types.CompletionItem:
    is_block = item.kind == completion.BLOCK
    return types.CompletionItem(
        label=item.label,
        kind=types.CompletionItemKind[_ITEM_KINDS[item.kind]],
        detail=item.detail or None,
        documentation=(
            types.MarkupContent(kind=types.MarkupKind.Markdown, value=item.documentation)
            if item.documentation
            else None
        ),
        insert_text=f"{item.label} {{\n\t$0\n}}" if is_block else item.insert_text,
        insert_text_format=types.InsertTextFormat.Snippet
        if is_block
        else types.InsertTextFormat.PlainText,
    )


def _log_failure(what: str, error: Exception) -> None:
    server.window_log_message(
        types.LogMessageParams(type=types.MessageType.Error, message=f"{what} failed: {error!r}")
    )


@server.feature(
    types.TEXT_DOCUMENT_COMPLETION, types.CompletionOptions(trigger_characters=[":", " "])
)
def completion_request(ls: LanguageServer, params: types.CompletionParams) -> types.CompletionList:
    uri = params.text_document.uri
    found = _schema_for(uri)
    position = params.position
    items: list[completion.Completion] = []
    if found is not None:
        try:
            items = completion.completions(_text(uri), position.line, position.character, found)
        except Exception as error:  # a schema of an unexpected shape must not stop the server
            _log_failure("completion", error)
    return types.CompletionList(is_incomplete=False, items=[_item(i) for i in items])


@server.feature(types.TEXT_DOCUMENT_HOVER)
def hover_request(ls: LanguageServer, params: types.HoverParams) -> types.Hover | None:
    uri = params.text_document.uri
    position = params.position
    try:
        called = views.hover(_text(uri), position.line, position.character)
    except Exception as error:  # the project's files must not stop a hover
        _log_failure("view hover", error)
        called = None
    if called is not None:
        return types.Hover(
            contents=types.MarkupContent(kind=types.MarkupKind.Markdown, value=called[0]),
            range=_range(called[1]),
        )
    found = _schema_for(uri)
    if found is None:
        return None
    try:
        result = completion.hover(_text(uri), position.line, position.character, found)
    except Exception as error:  # a schema of an unexpected shape must not stop the server
        _log_failure("hover", error)
        return None
    if result is None:
        return None
    return types.Hover(
        contents=types.MarkupContent(kind=types.MarkupKind.Markdown, value=result.markdown),
        range=_range(result.range),
    )


@server.feature(types.TEXT_DOCUMENT_DEFINITION)
def definition(ls: LanguageServer, params: types.DefinitionParams) -> types.Location | None:
    """From a node that calls a view of the project to that view's file."""
    position = params.position
    try:
        found = views.definition(_text(params.text_document.uri), position.line, position.character)
    except Exception as error:  # the project's files must not stop the request
        _log_failure("definition", error)
        return None
    if found is None:
        return None
    return types.Location(uri=from_fs_path(str(found[0])), range=_range(found[1]))


def main(argv: list[str] | None = None) -> None:
    """Runs the server on stdin and stdout. `--root DIR` is the project's folder and each
    `--schema GLOB=FILE` says which schema export completes the files that match."""
    parser = argparse.ArgumentParser(prog="tdl-language-server")
    parser.add_argument("--root", help="the project folder (schema paths are relative to it)")
    parser.add_argument("--schema", action="append", default=[], metavar="GLOB=FILE")
    args = parser.parse_args(argv)
    schemas.root = Path(args.root) if args.root else None
    views.root = schemas.root
    for entry in args.schema:
        glob, _, name = entry.partition("=")
        if glob and name:
            schemas.mapping[glob] = name
    server.start_io()


if __name__ == "__main__":
    main()
