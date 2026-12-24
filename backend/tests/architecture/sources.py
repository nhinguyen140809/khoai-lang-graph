"""The Python files of the application, read once for all the rules."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from functools import cache, cached_property
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
SRC = BACKEND / "src"
PYPROJECT = BACKEND / "pyproject.toml"
PACKAGE = "khoailanggraph"


def short(dotted: str) -> str:
    """The module name without the package prefix, as the baselines write it."""
    return dotted.removeprefix(f"{PACKAGE}.")


@dataclass(frozen=True)
class SourceFile:
    """A Python file of the application and its dotted module name."""

    path: Path
    module: str

    @cached_property
    def text(self) -> str:
        return self.path.read_text(encoding="utf-8")

    @cached_property
    def tree(self) -> ast.Module:
        return ast.parse(self.text)

    @property
    def name(self) -> str:
        """The module name as the baselines write it."""
        return short(self.module)

    def is_in(self, package: str) -> bool:
        return self.module == package or self.module.startswith(f"{package}.")


@cache
def source_files() -> tuple[SourceFile, ...]:
    """Every module of the package, in path order."""
    files = []
    for path in sorted((SRC / PACKAGE).rglob("*.py")):
        parts = path.relative_to(SRC).with_suffix("").parts
        files.append(SourceFile(path, ".".join(parts).removesuffix(".__init__")))
    return tuple(files)


def is_module(dotted: str) -> bool:
    """True when the dotted name is a module or a package of the source tree. The names are
    compared as written, also on a file system that ignores case, so that a class (`Watcher`) is
    not taken for the module beside it (`watcher.py`)."""
    *parents, last = dotted.split(".")
    folder = SRC.joinpath(*parents)
    names = {path.name for path in folder.iterdir()} if folder.is_dir() else set()
    return f"{last}.py" in names or (last in names and folder.joinpath(last).is_dir())
