"""The words that the app shows, with what each one means, gathered from where they are defined.

Nothing is written here: a field, a kind, a fixed value and an agent role are explained by the
content schemas and the workflow definition, and the concepts behind them by a page of the guide.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, TypedDict

from khoailanggraph.modules.workflow import latest_definition

from .guide import concepts_page

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from khoailanggraph.shared.kernel.workflow_kinds import EntryKind

# A concept is a heading of the page and the text under it, up to the next heading.
_CONCEPT = re.compile(r"^## (?P<title>.+)\n+(?P<text>(?:(?!## ).*\n?)+)", re.MULTILINE)
# A value that a concept lists: its label, its key and its meaning.
_LISTED_VALUE = re.compile(
    r"^- \*\*(?P<title>.+?)\*\* \(`(?P<key>\w+)`\): (?P<meaning>.+)$", re.MULTILINE
)


class _Value(TypedDict):
    """What a schema or a value list says about one allowed value."""

    title: str
    description: str


# The part of a field of a content schema that explains it.
_Field = TypedDict(
    "_Field",
    {
        "title": str,
        "description": str,
        "properties": "dict[str, _Field]",
        "items": "_Field",
        "x-value-list": str,
        "x-ui-values": dict[str, _Value],
    },
    total=False,
)


@dataclass(frozen=True)
class Word:
    """One word of the app: the title that the user sees, the key that the data holds, what it
    belongs to when the same word is used in several places, and what it means."""

    title: str
    key: str
    meaning: str
    owner: str | None = None

    def line(self) -> str:
        """The word as a reader needs it: where it is used, then its meaning."""
        place = f" ({self.owner})" if self.owner else ""
        return f"{self.title}{place}: {self.meaning}"


def normal(name: str) -> str:
    """A name as it is compared: without regard to case, hyphens, underscores and spacing."""
    return " ".join(name.casefold().replace("-", " ").replace("_", " ").split())


def _concepts() -> Iterator[Word]:
    for concept in _CONCEPT.finditer(concepts_page()):
        title, text = concept["title"], concept["text"].strip()
        yield Word(title, title, text)
        for value in _LISTED_VALUE.finditer(text):
            yield Word(value["title"], value["key"], value["meaning"], title)


def _fields(fields: Mapping[str, _Field], owner: str) -> Iterator[Word]:
    """The given fields with their fixed values, those of the entries of a list included."""
    for key, field in fields.items():
        listed = latest_definition().documents.value_lists().get(field.get("x-value-list", ""), [])
        values = {
            str(value["key"]): _Value(title=value["title"], description=value["description"])
            for value in listed
        }
        values |= field.get("x-ui-values", {})
        title = field.get("title", key)
        labels = "; ".join(
            f"{value['title']} - {value['description']}" for value in values.values()
        )
        meaning = field.get("description", "")
        yield Word(title, key, f"{meaning} Values: {labels}" if labels else meaning, owner)
        for value_key, value in values.items():
            yield Word(value["title"], value_key, value["description"], f"{title} of {owner}")
        yield from _fields(field.get("properties", {}), owner)
        yield from _fields(field.get("items", {}).get("properties", {}), owner)


def _entry_kinds() -> list[EntryKind]:
    """The artifact kinds and the item kinds of the definition that a new run uses."""
    documents = latest_definition().documents
    return [*documents.artifact_kinds(), *documents.item_kinds()]


def _words() -> Iterator[Word]:
    yield from _concepts()
    for kind in _entry_kinds():
        schema = latest_definition().documents.content_schema(kind)
        yield Word(schema["title"], kind, schema["description"])
        yield from _fields(schema["properties"], schema["title"])
    for key, role in latest_definition().roles.agent_roles().items():
        yield Word(role["label"], key, role["description"], "the agents")


@lru_cache(maxsize=1)
def vocabulary() -> Mapping[str, tuple[Word, ...]]:
    """Every word of the app by each of its names: its title, its key, and either one with the
    thing it belongs to, such as `status of conflict`. A word used in several places has several
    entries."""
    found: dict[str, dict[Word, None]] = defaultdict(dict)
    documents = latest_definition().documents
    owners = {documents.content_schema(kind)["title"]: kind for kind in _entry_kinds()}
    for word in _words():
        for name in (word.title, word.key):
            found[normal(name)][word] = None
            if word.owner is not None:
                for owner in (word.owner, owners.get(word.owner, word.owner)):
                    found[normal(f"{name} of {owner}")][word] = None
    return {name: tuple(words) for name, words in found.items()}


def singular(name: str) -> str:
    """A plural name as the app would write one of them, such as `user story` for `user stories`."""
    return re.sub(r"(?<=\w)s$", "", re.sub(r"ies$", "y", name))
