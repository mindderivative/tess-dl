# Install from the local Forgejo

!!! warning "Local installation, not for public users"
    This page is for the maintainer's workstation. The builds come from the local Forgejo server,
    which needs a login. Everyone else installs from PyPI (`pip install tesserae-dl`, see the
    [overview](index.md)).

There are two kinds of builds:

- **Tagged releases** (`v0.2.1`): the wheel and the sdist are files of the release on Forgejo.
- **Dev builds** (`0.2.2.devN`): published from `main` to the package registry of the Forgejo
  organization `tesserae`, together with the VS Code extension (`.vsix`). A dev build is not a
  release: nothing is tagged and nothing goes to PyPI.

The server is `forgejo.home.arpa` in a browser. For `uv`, `pip` and `curl` use its address,
`192.168.4.202:3000`: the registry index links its files on that address, and a tool sends
credentials only to the host of the index URL, so the index must be given on the same address.
The registry index is `http://192.168.4.202:3000/api/packages/tesserae/pypi/simple/`.

## One-time setup: a token and `~/.netrc`

1. In Forgejo (`http://forgejo.home.arpa`): *Settings → Applications → Generate New Token*. Give it
   the scopes **read:package** (the registry) **and read:repository** (the release files);
   read-only is enough. A token with only `read:package` gets `403` on release downloads.
2. Put it in `~/.netrc` (mode `600`), never in a command line, a script or a file of a project:

    ```text
    machine 192.168.4.202 login YOUR_USER password YOUR_TOKEN
    ```

    `uv`, `pip` and `curl --netrc` read this file. That is the only entry needed.

## A tagged release

Download the wheel of the release (the files are listed on
`http://192.168.4.202:3000/phil/tess-dl/releases`) and install the file:

```sh
curl -fLO --netrc http://192.168.4.202:3000/phil/tess-dl/releases/download/v0.2.1/tesserae_dl-0.2.1-py3-none-any.whl
uv pip install ./tesserae_dl-0.2.1-py3-none-any.whl
```

## The latest dev build

`uv` needs `--allow-insecure-host` for the plain-HTTP host and `--prerelease allow` for `.devN`
versions:

```sh
uv pip install --allow-insecure-host 192.168.4.202 --prerelease allow \
    --index tesserae=http://192.168.4.202:3000/api/packages/tesserae/pypi/simple/ \
    "tesserae-dl[lsp]" tesserae-el
```

- `tesserae-dl[lsp]` is the library and the language server (`pygls`, from PyPI). `tesserae-dl`
  alone has no dependencies.
- `tesserae-el` (the expression language) is only needed for completion, hover and checks inside
  `<| |>` slots; leave it out otherwise. Its latest dev build is on the same index.
- With `pip`: `pip install --pre --trusted-host 192.168.4.202 --extra-index-url
  http://192.168.4.202:3000/api/packages/tesserae/pypi/simple/ "tesserae-dl[lsp]" tesserae-el`.
- A project that pins `tesserae-el` exactly (the toolkit does) needs a `uv pip install --override`
  file with the dev version.

Installed when this page was written: `tesserae-dl 0.2.2.dev10`, `tesserae-el 0.2.1.dev3`.

### The VS Code extension

The extension of a dev build is a file in the generic package registry; the versions are on the
package page of the organization (`http://forgejo.home.arpa/org/tesserae/packages`, in a browser):

```sh
curl -fLO --netrc http://192.168.4.202:3000/api/packages/tesserae/generic/tdl-vscode/0.2.2.dev10/tdl-0.2.2.dev10.vsix
code --install-extension tdl-0.2.2.dev10.vsix
```

Its version is `0.2.2-dev.10`. It starts `python -m tess_dl.lsp` from the interpreter in the
setting `tdl.languageServer.pythonPath`, so install `tesserae-dl[lsp]` into that one
([editor support](index.md)).

## Check, upgrade, go back

```sh
python -c "import importlib.metadata as m; print(m.version('tesserae-dl'))"   # 0.2.2.dev10
python -m tess_dl.lsp --status                                                # versions and schema
```

- **Upgrade:** run the dev-build command again with `--upgrade`.
  A new dev build of the same version number never replaces an old one: the number grows
  (`dev10`, `dev11`, ...).
- **Back to PyPI:** `uv pip install --reinstall tesserae-dl==0.2.1` (a release number: the
  newest on PyPI; a plain `--upgrade` does not go down from a dev build).
