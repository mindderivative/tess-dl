"""Which schema a file is completed against: by the project's convention, or by an explicit setting.

Nothing is guessed from a file's content. A setting maps a glob (matched against the path relative
to the project root, and against the file name) to a schema export; the first match wins. With no
setting that matches, one project convention applies: a view, `*_View.tdl`, uses the widget schema
that `tesserae schema --project` writes to `.tesserae/tess-ui-widget-schema.json`. Anything else has
no schema, so nothing is offered.
"""

from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

from . import schema

VIEW_SCHEMA = Path(".tesserae") / "tess-ui-widget-schema.json"


@dataclass
class Schemas:
    root: Path | None = None
    mapping: dict[str, str] = field(default_factory=dict)  # glob -> schema path
    errors: list[str] = field(default_factory=list)  # what could not be read, for the log
    _cache: dict[Path, tuple[int, schema.Schema]] = field(default_factory=dict)

    def _path(self, name: str) -> Path:
        path = Path(name).expanduser()
        return path if path.is_absolute() or self.root is None else self.root / path

    def _matches(self, glob: str, path: Path) -> bool:
        names = [path.name, path.as_posix()]
        if self.root is not None:
            try:
                names.append(path.relative_to(self.root).as_posix())
            except ValueError:
                pass
        return any(fnmatch(name, glob) for name in names)

    def target(self, file: str | Path) -> Path | None:
        """The schema file that applies to `file`, or `None`."""
        path = Path(file)
        for glob, name in self.mapping.items():
            if self._matches(glob, path):
                return self._path(name)
        if path.name.endswith("_View.tdl") and self.root is not None:
            conventional = self.root / VIEW_SCHEMA
            return conventional if conventional.is_file() else None
        return None

    def for_file(self, file: str | Path) -> schema.Schema | None:
        """The schema for `file`, read again when its file changed. A schema that cannot be read is
        `None`, and what went wrong is added to `errors` once."""
        target = self.target(file)
        if target is None:
            return None
        try:
            stamp = target.stat().st_mtime_ns
            cached = self._cache.get(target)
            if cached is not None and cached[0] == stamp:
                return cached[1]
            loaded = schema.load(target)
        except (OSError, ValueError) as error:
            message = f"schema {target}: {error}"
            if message not in self.errors:
                self.errors.append(message)
            return None
        self._cache[target] = (stamp, loaded)
        return loaded

    def report(self, file: str | Path | None) -> dict[str, object]:
        """Why `file` is or is not completed, for the editor's status command: the schema file that
        applies (or what to do to get one), whether it can be read, and what it is."""
        if file is None:
            return {"schema": None, "why": "no file is open"}
        target = self.target(file)
        if target is None:
            if Path(file).name.endswith("_View.tdl"):
                how = f"{VIEW_SCHEMA.as_posix()} is missing: run `tesserae schema --project`"
            else:
                how = f"no schema: add a `tdl.schemas` entry for {Path(file).name}"
            return {"schema": None, "why": how}
        loaded = self.for_file(file)
        if loaded is None:
            problem = self.errors[-1] if self.errors else f"{target} does not exist"
            return {"schema": str(target), "why": f"the schema cannot be read: {problem}"}
        return {
            "schema": str(target),
            "why": "",
            "name": loaded.name,
            "blocks": len(loaded.blocks),
            "tokens": len(loaded.tokens),
            "global_names": len(loaded.global_names),
        }
