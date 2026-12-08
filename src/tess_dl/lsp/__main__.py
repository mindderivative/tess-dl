"""`python -m tess_dl.lsp` starts the language server; with `--status` it reports instead."""

import sys

if "--status" in sys.argv[1:]:
    from .status import main as status

    status(sys.argv[1:])
    sys.exit(0)

try:
    from .server import main
except ImportError as error:
    sys.exit(str(error))

main()
