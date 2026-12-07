"""`python -m tess_dl.lsp` starts the language server."""

import sys

try:
    from .server import main
except ImportError as error:
    sys.exit(str(error))

main()
