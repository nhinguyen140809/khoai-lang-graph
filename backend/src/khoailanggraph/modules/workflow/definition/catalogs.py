"""The schema and the catalogs that every workflow definition refers to.

They are copies of the files of `docs/workflow/` (`scripts/sync_from_docs.py` writes them), and
belong to no workflow: a definition names acts of the act catalog in its stages and its tools, and
the commands of the command catalog are what the app may ask a client to run after an answer.
"""

from __future__ import annotations

import json
from enum import StrEnum
from importlib import resources
from typing import TYPE_CHECKING, TypedDict

from pydantic import TypeAdapter

if TYPE_CHECKING:
    from khoailanggraph.shared.types.open_types import JsonSchema

# The package of what every workflow shares: the catalogs, the guide and the common prompts.
DEFINITION_PACKAGE = __package__
# The folder of this package that holds the pages of the guide.
_GUIDE_FOLDER = "guide"


def _read(name: str) -> JsonSchema:
    return dict(
        json.loads((resources.files(DEFINITION_PACKAGE) / name).read_text(encoding="utf-8"))
    )


def definition_schema() -> JsonSchema:
    """The JSON Schema that every workflow definition is valid against."""
    return _read("definition.schema.json")


class ActEntry(TypedDict):
    """An act that a client may show around the face of an agent while it works."""

    key: str
    title: str
    description: str


class CommandNeed(StrEnum):
    """What is checked before a command leaves: nothing, a document or an item of the project, or a
    review that waits for the user."""

    NONE = "none"
    ARTIFACT = "artifact"
    ITEM = "item"
    REVIEW = "review"


class CommandEntry(TypedDict):
    """A command that the app may ask a client to run, and what is checked before it leaves."""

    key: str
    title: str
    description: str
    needs: CommandNeed


_ACTS = TypeAdapter(list[ActEntry])
_COMMANDS = TypeAdapter(list[CommandEntry])


def act_catalog() -> dict[str, ActEntry]:
    """The acts a client may show, keyed by act: the keys that `acts` of a stage or tool name."""
    return {
        entry["key"]: entry for entry in _ACTS.validate_python(_read("acts.catalog.json")["acts"])
    }


def command_catalog() -> dict[str, CommandEntry]:
    """The commands the app may ask a client to run, keyed by command.

    `needs` says what is checked before a command leaves: `none`, a document (`artifact`) or an item
    (`item`) of the project, or a `review` that waits for the user.
    """
    commands = _COMMANDS.validate_python(_read("commands.catalog.json")["commands"])
    return {entry["key"]: entry for entry in commands}


def guide_page(name: str) -> str:
    """One page of the guide for the users of the app, in Markdown, such as `concepts`."""
    return (resources.files(DEFINITION_PACKAGE) / _GUIDE_FOLDER / f"{name}.md").read_text(
        encoding="utf-8"
    )


def guide_pages() -> tuple[str, ...]:
    """The names of the pages of the guide, in alphabetical order."""
    files = (resources.files(DEFINITION_PACKAGE) / _GUIDE_FOLDER).iterdir()
    return tuple(sorted(file.name.removesuffix(".md") for file in files))
