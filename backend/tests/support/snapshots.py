"""Texts kept in files, so that a change of them shows in the diff of the commit that makes it."""

from __future__ import annotations

from difflib import unified_diff
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

UPDATE_OPTION = "--update-snapshots"
SUFFIX = ".txt"
# Enough of a difference to see what it is about; the file holds the rest.
LINES_SHOWN = 20


def differences(folder: Path, texts: Mapping[str, str]) -> list[str]:
    """What differs between the files of a folder and the texts, by name: the start of the
    difference of each, and the files that no text has any more."""
    stored = {path.stem: path.read_text("utf-8") for path in folder.glob(f"*{SUFFIX}")}
    found = [f"{name}: no longer made" for name in sorted(stored.keys() - texts.keys())]
    for name, text in sorted(texts.items()):
        lines = unified_diff(stored.get(name, "").splitlines(), text.splitlines(), lineterm="")
        if changed := list(lines)[2 : LINES_SHOWN + 2]:
            found.append("\n".join([f"{name}:", *changed]))
    return found


def write(folder: Path, texts: Mapping[str, str]) -> None:
    """Make the files of a folder hold the texts and nothing else."""
    folder.mkdir(parents=True, exist_ok=True)
    for path in folder.glob(f"*{SUFFIX}"):
        if path.stem not in texts:
            path.unlink()
    for name, text in texts.items():
        (folder / f"{name}{SUFFIX}").write_text(text, "utf-8")
