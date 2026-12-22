# Install from the local Forgejo

!!! warning "Local installation, not for public users"
    This page is for the maintainer's workstation. The builds come from the local Forgejo server,
    which needs a login. Everyone else installs from PyPI (`pip install tesserae-dl`, see the
    [overview](index.md)). This is the one page that names the local server address.

Last checked: `tesserae-dl 0.2.2.dev10` with `tesserae-el 0.2.1.dev3` and `pygls 3.0.0` (dev build),
`tesserae-dl 0.2.1` (release), `uv 0.14`, Python 3.14.

## What this page is

Two kinds of builds of `tesserae-dl` (the TDL parser and language server) are on the server:

- **Tagged releases** (`v0.2.1`): the wheel and the sdist are files of the release on Forgejo.
- **Dev builds** (`0.2.2.devN`): published from `main` to the package registry of the Forgejo
  organization `tesserae`, together with the VS Code extension (`.vsix`). A dev build is not a
  release: nothing is tagged and nothing goes to PyPI.

In a browser the server is `http://forgejo.home.arpa`. For `uv` and `curl` use its address,
`192.168.4.202:3000`: the registry index links its files on that address, and a tool sends
credentials only to the host of the index URL, so the index must be given on the same address.
The index is `http://192.168.4.202:3000/api/packages/tesserae/pypi/simple/`.

Use `uv` for installs. (`pip` is not covered here.)

## One-time setup

**1. One token.** In Forgejo: *Settings → Applications → Generate New Token*. Give this **one**
token both scopes, **read:package** (the registry) **and read:repository** (the release files);
read-only is enough. Copy it once; it is not shown again.

**2. `~/.netrc`.** The file may be empty or missing today. Create it with one line, then restrict it:

```sh
printf 'machine 192.168.4.202 login YOUR_USER password YOUR_TOKEN\n' >> ~/.netrc
chmod 600 ~/.netrc
```

Type the real values in your own terminal. Never put the token in a page, a script, a file of a
project or a command you keep in the shell history (a leading space keeps a line out of the history
in most shells). `uv` and `curl --netrc` read this file.

**3. No stray `NETRC` variable.** `uv` takes the file named by the environment variable `NETRC`
instead of `~/.netrc`. Check:

```sh
echo "$NETRC"        # must print an empty line; if not: unset NETRC (and find where it is set)
```

**4. A virtual environment** at a fixed place, never `~/.venv` in the home directory root and never
the global Python:

```sh
uv venv --python 3.14+gil ~/tesserae-venv
```

`3.14+gil` is the normal build. A plain `--python 3.14` may pick the free-threaded build (`3.14t`)
when `uv` has it installed; the Tesserae packages that ship compiled code have no wheels for it.
The commands below install into that environment by path, so nothing has to be activated:

```sh
PY=~/tesserae-venv/bin/python
```

## Install a tagged release

Download the wheel of the release (the files are listed on
`http://forgejo.home.arpa/phil/tess-dl/releases`) and install the file:

```sh
curl -fLO --netrc http://192.168.4.202:3000/phil/tess-dl/releases/download/v0.2.1/tesserae_dl-0.2.1-py3-none-any.whl
uv pip install --python "$PY" ./tesserae_dl-0.2.1-py3-none-any.whl
```

## Install the latest dev build

One command with everything the package and its editor support need from the registry:

```sh
uv pip install --python "$PY" \
    --allow-insecure-host 192.168.4.202 \
    --prerelease allow \
    --index-strategy unsafe-best-match \
    --index tesserae=http://192.168.4.202:3000/api/packages/tesserae/pypi/simple/ \
    "tesserae-dl[lsp]" tesserae-el
```

- `tesserae-dl[lsp]` is the library and the language server (`pygls`, from PyPI). `tesserae-dl`
  alone has no dependencies.
- `tesserae-el` (the expression language, dev build from the same registry) is needed for
  completion, hover and checks inside `<| |>` slots; leave it out otherwise.
- A project that pins `tesserae-el` exactly (the toolkit does) needs an
  `uv pip install --override` file naming the dev version.

### The VS Code extension

The extension of a dev build is a file in the generic package registry:

```sh
curl -fLO --netrc http://192.168.4.202:3000/api/packages/tesserae/generic/tdl-vscode/0.2.2.dev10/tdl-0.2.2.dev10.vsix
code --install-extension tdl-0.2.2.dev10.vsix
```

Its version is `0.2.2-dev.10`. It starts `python -m tess_dl.lsp` from the interpreter in the
setting `tdl.languageServer.pythonPath` (set it to `~/tesserae-venv/bin/python`, written out in full).

## Check what you got

```sh
"$PY" -c "import importlib.metadata as m; print(m.version('tesserae-dl'), m.version('tesserae-el'))"
"$PY" -m tess_dl.lsp --status        # versions, and which schema file applies
```

The newest dev version on the registry (the number to expect after an upgrade):

```sh
curl -s --netrc http://192.168.4.202:3000/api/packages/tesserae/pypi/simple/tesserae-dl/ \
  | grep -o 'tesserae_dl-[0-9a-z.]*-py3' | sed 's/-py3//' | sort -V | tail -1
```

The same list is on the registry package page in a browser: `http://forgejo.home.arpa/phil/-/packages`.

## First run

```sh
"$PY" -c "import tess_dl; print(tess_dl.loads('---\nTDL: 0.2\nName: T\n---\nShell { }\n').root.type)"   # Shell
```

For the editor: install the extension above, open a `.tdl` file and look for `TDL` in the status
bar (click it for the report; views `*_View.tdl` need `tesserae schema --project` once, see
[editor support](index.md)).

## Upgrade

Run the dev-build command again with `--upgrade`, then check the version. A dev version is never
replaced: every new build has a new number (`dev10`, `dev11`, ...), so the same command picks it up.

```sh
uv pip install --python "$PY" --upgrade \
    --allow-insecure-host 192.168.4.202 --prerelease allow --index-strategy unsafe-best-match \
    --index tesserae=http://192.168.4.202:3000/api/packages/tesserae/pypi/simple/ \
    "tesserae-dl[lsp]" tesserae-el
```

## Go back to PyPI

A plain `--upgrade` does not go down from a dev build; name the release:

```sh
uv pip install --python "$PY" --reinstall tesserae-dl==0.2.1
uv pip uninstall --python "$PY" tesserae-el          # the dev build; PyPI's is a release
```

To remove everything, delete the environment by its absolute path:

```sh
ls -d "$HOME/tesserae-venv"          # check it is the one you mean
rm -rf "$HOME/tesserae-venv"
```

Always a full path (`$HOME/...`), never a relative one such as `rm -rf .venv`, and never a
variable that could be empty.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `uv` installs `0.2.1`, no error, though dev builds exist | No credentials reached the index (empty or missing `~/.netrc`, wrong host, or `NETRC` set): the index answered `401` and `uv` fell back to PyPI. Check `~/.netrc` and `echo "$NETRC"`. |
| `An index URL (http://192.168.4.202:3000/...) could not be queried due to a lack of valid authentication credentials (401 Unauthorized)` | Same cause when nothing else provides the package. Also: the token has only `read:repository` (a repository-only token gets `401` on the registry). |
| `403` on a release file; the downloaded file is 18 bytes named `scopedAccessCheck` | The token has only `read:package`. Create one token with `read:package` **and** `read:repository`. |
| `has no wheels with a free-threaded compatible ABI tag` / the venv is `3.14t` | `uv venv --python 3.14` picked the free-threaded build. Use `--python 3.14+gil`. |
| Only `0.2.1` is found, or dev versions are skipped | A dev version needs `--prerelease allow` (an unpinned install otherwise takes the PyPI release), and the package also exists on PyPI: use `--index-strategy unsafe-best-match` and the index by name (`--index tesserae=...`). |
| An `http://` index is refused or warned about | Add `--allow-insecure-host 192.168.4.202` (the registry is plain HTTP). |
| `pip` gets `401` from the index with the same `.netrc` | Not covered: use `uv`. |
| `401` on the wheel file only, with the index working | The index was given by hostname (`forgejo.home.arpa`), but its file links use `192.168.4.202:3000`: give the index in the IP form everywhere. |
| `git push` answers `403` and `uv` ignores `~/.netrc` | A stray `NETRC` variable: `echo "$NETRC"`, then `unset NETRC`. |
| `uv pip install` of a dev version says it exists but "was not found" after a new publish | A published dev version can never be overwritten: the next build has the next number (`dev11`). Install by that number, or just upgrade. |

## For maintainers: publish a dev build

A dev build is the next patch with `.devN` (`0.2.2.dev11`), with N one higher than the last one. The
Orchestrator approves it, and it is never a tag and never PyPI.

1. Start the workflows on `main` (*Actions → Run workflow*, field `version`; or with `fj`):
   `Dev publish` (the wheel) and `VS Code extension` (the `.vsix`), both with the same version.
2. Wait for both to be green (a run can sit in the queue behind CI for several minutes).
3. In a clean environment run the install command above with `tesserae-dl==0.2.2.dev11`, then
   `--status` and an import; fix this page's *Last checked* line with the versions you saw.
