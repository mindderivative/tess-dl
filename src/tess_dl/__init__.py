"""TDL, the Tesserae Data Language: reads a TDL file into a tree that keeps everything in it.

import tess_dl

doc = tess_dl.loads(text, path="Main_Shell.tdl")   # raises TDLSyntaxError on the first mistake
doc.root.type                                   # the root block's head word
"""

from ._format import format_block
from ._format import format_document as format
from ._io import dump, dumps, load
from ._parser import LANGUAGE_VERSION, loads, parse
from ._tokens import Token, TokenKind, fold_ranges, tokenize
from .errors import TDLError, TDLSyntaxError
from .limits import Limits
from .origin import Origin
from .tree import (
    Block,
    Call,
    Comment,
    Document,
    Entry,
    For,
    If,
    List,
    Metadata,
    Number,
    ParseResult,
    Percent,
    Property,
    Slot,
    String,
    Template,
    Value,
    Word,
)

__version__ = "0.2.0"

__all__ = [
    "LANGUAGE_VERSION",
    "Block",
    "Call",
    "Comment",
    "Document",
    "Entry",
    "For",
    "If",
    "Limits",
    "List",
    "Metadata",
    "Number",
    "Origin",
    "ParseResult",
    "Percent",
    "Property",
    "Slot",
    "String",
    "TDLError",
    "TDLSyntaxError",
    "Template",
    "Token",
    "TokenKind",
    "Value",
    "Word",
    "__version__",
    "dump",
    "dumps",
    "fold_ranges",
    "format",
    "format_block",
    "load",
    "loads",
    "parse",
    "tokenize",
]
