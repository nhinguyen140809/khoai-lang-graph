"""What the user wrote, edited or deleted themselves.

The user edits a document in place. What they wrote stands: an agent that writes the document
again changes it only when a request of the user names it, and does not write again what the user
deleted. The code holds the agents to this; telling them is not enough.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from khoailanggraph.agents.requirements_engineering.decided import ISSUE_KINDS

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from khoailanggraph.agents.requirements_engineering.ports import ItemRecord


@dataclass(frozen=True)
class Held:
    """A draft that may not be written, and the item of the user that it would touch."""

    draft: Any
    item: ItemRecord
    deleted: bool


def _normal(text: object) -> str:
    return " ".join(str(text or "").split()).casefold()


def title_of(item: Mapping[str, Any]) -> str:
    content = item.get("content") or {}
    return " ".join(str(content.get("title") or content.get("name") or item.get("key")).split())


def own_items(items: Sequence[ItemRecord]) -> dict[str, ItemRecord]:
    """The standing items that the user wrote or edited, by key."""
    return {
        str(item["key"]): item
        for item in items
        if item.get("by_user") and item["review_status"] != "superseded"
    }


def _sources(item: Mapping[str, Any]) -> set[str]:
    return {
        str(target)
        for link in item.get("links", [])
        if link["link_type"] == "derived_from"
        for target in link["targets"]
    }


def _draft_sources(draft: Any) -> set[str]:
    return {
        str(getattr(entry, "item", entry)) for entry in getattr(draft, "derived_from", None) or []
    }


# The fields that say how far something has come, not what an item says: a run may set them on an
# item of the user, and it stays theirs.
LIFECYCLE_FIELDS = frozenset(
    {"status", "resolution", "disposition", "delivery_status", "interview_status", "covers"}
)


def _says_the_same(draft: Any, item: Mapping[str, Any]) -> bool:
    content = item.get("content") or {}
    said = draft.model_dump(mode="json")
    return all(
        content[name] == value
        for name, value in said.items()
        if name in content and name not in LIFECYCLE_FIELDS
    )


def _touched(
    draft: Any,
    items: Sequence[ItemRecord],
    own: Mapping[str, ItemRecord],
    deleted: Sequence[ItemRecord],
) -> tuple[ItemRecord, bool] | None:
    """The item of the user that writing `draft` would change or bring back, and whether it is one
    they deleted."""
    ref = str(draft.ref)
    standing = {str(item["key"]) for item in items}
    replaced = {str(key) for key in getattr(draft, "supersedes", None) or []}
    title = _normal(getattr(draft, "title", None) or getattr(draft, "name", None))
    for key, item in own.items():
        same_title = ref not in standing and title and title == _normal(title_of(item))
        if key == ref or key in replaced or same_title:
            return item, False
    if ref in standing:
        return None
    used = set().union(set(), *(_sources(item) for item in items))
    sources = _draft_sources(draft)
    for item in deleted:
        # The same title, or the same sources that no standing item still states: the deleted item
        # written again under another name.
        again = bool(sources) and sources == _sources(item) and not sources & used
        # An item that a pass took out is also itself under its old key.
        old = item["review_status"] == "superseded" and ref == str(item["key"])
        if old or (title and title == _normal(title_of(item))) or again:
            return item, True
    return None


def respect(
    drafts: Sequence[Any],
    items: Sequence[ItemRecord],
    deleted: Sequence[ItemRecord],
    asked: Collection[str] = (),
) -> tuple[list[Any], list[Held], list[str]]:
    """The drafts that may be written, those that may not, and what the user is told of the
    changes to their own items that a request of theirs allows.

    `items` are the standing items of the document, `deleted` the ones the user deleted, and
    `asked` the keys and refs that a request of the user is about."""
    own = own_items(items)
    kept: list[Any] = []
    held: list[Held] = []
    told: list[str] = []
    for draft in drafts:
        found = _touched(draft, items, own, deleted)
        if found is None:
            kept.append(draft)
            continue
        item, was_deleted = found
        title = title_of(item)
        same = _says_the_same(draft, item)
        if (
            not was_deleted
            and same
            and str(draft.ref) == str(item["key"])
            and not getattr(draft, "supersedes", None)
        ):
            kept.append(draft)  # nothing of the user changes
            continue
        taken_out = was_deleted and item["review_status"] == "superseded"
        if str(draft.ref) in asked or str(item["key"]) in asked:
            kept.append(draft)
            if not same:
                how = "which you had written, changed"
                if was_deleted:
                    how = "which you had deleted, was written again"
                if taken_out:
                    how = "which was taken out earlier, was written again"
                told.append(f"{title}, {how} for a request of yours.")
            continue
        held.append(Held(draft, item, was_deleted))
        if taken_out:
            told.append(f"{title} was taken out earlier, so it was not written again.")
        elif was_deleted:
            told.append(f"You deleted {title}, so it was not written again.")
        elif not same:
            told.append(f"{title} stays as you wrote it; the change to it was not written.")
    return kept, held, told


def newcomers(
    drafts: Sequence[Any], items: Sequence[ItemRecord], deleted: Sequence[ItemRecord]
) -> tuple[list[Any], list[str]]:
    """For a document that a new pass replaces instead of rewriting, whose drafts name no item of
    it: the drafts that do not repeat by name an item the user wrote, edited or deleted, and what
    the user is told."""
    own = {_normal(title_of(item)): item for item in own_items(items).values()}
    gone = {_normal(title_of(item)) for item in deleted}
    kept: list[Any] = []
    told = [f"{title_of(item)} stays, as you wrote it." for item in own.values()]
    for draft in drafts:
        name = _normal(getattr(draft, "title", None) or getattr(draft, "name", None))
        if name in gone:
            told.append(f"You deleted {getattr(draft, 'name', name)}, so it was not written again.")
        elif name not in own:
            kept.append(draft)
    return kept, told


def stands_on_the_user(item: Mapping[str, Any]) -> bool:
    """Whether an item stands on what the user did: they wrote or edited it, a pass wrote it to
    carry out their words, or they confirmed it, as they do an assumption. An open issue is a
    question and no decision, so it is none."""
    if item.get("kind") in ISSUE_KINDS:
        return False
    confirmed = (item.get("content") or {}).get("validation_status") == "confirmed"
    return bool(item.get("by_user") or item.get("from_answer")) or confirmed


_STORY_FIELDS = ("as_a", "i_want", "so_that", "acceptance_criteria")


def _stated(content: Mapping[str, Any]) -> str:
    """What an item, or a draft of one, states: its statement or description, the sentence and
    the criteria of a story, and for one with neither, such as an epic, its title."""
    if said := content.get("statement") or content.get("description"):
        return _normal(said)
    if any(content.get(name) for name in _STORY_FIELDS):
        story = [content.get(name) for name in _STORY_FIELDS]
        return _normal(json.dumps(story, ensure_ascii=False, sort_keys=True))
    return _normal(content.get("title") or content.get("name"))


def _words_of_draft(draft: Any) -> str:
    dump = getattr(draft, "model_dump", None)
    return _stated(dump(mode="json") if dump else vars(draft))


def _words_of_item(item: Mapping[str, Any]) -> str:
    return _stated(item.get("content") or {})


def keep_decided(
    drafts: Sequence[Any], items: Sequence[ItemRecord], reached: Collection[str]
) -> tuple[list[Any], list[str]]:
    """Hold the drafts of a pass to what stands on a decision of the user, and what they are told.

    Such an item says something else, or is replaced, only when its key is among `reached`: what a
    request of theirs, or a point being repaired, is about. A draft that would rewrite it is not
    written. A draft that would replace it by an item of another name is written beside it, so that
    nothing of the user is lost without them. The same words again change nothing.

    An assumption is a question to the user, so one that would take the place of a decided
    assumption, or says it again, is not written at all: beside it, they would be asked again."""
    held = {
        str(item["key"]): item
        for item in items
        if item["review_status"] != "superseded"
        and str(item["key"]) not in reached
        and stands_on_the_user(item)
    }
    kept: list[Any] = []
    told: list[str] = []
    for draft in drafts:
        words = _words_of_draft(draft)
        title = _normal(getattr(draft, "title", None) or getattr(draft, "name", None))
        same_item = held.get(str(draft.ref))
        replaced = [str(key) for key in getattr(draft, "supersedes", None) or []]
        if settled := _asked_again(draft, words, replaced, held):
            told.append(
                f"{settled['key']} {title_of(settled)} stands on what you decided, so "
                f'"{getattr(draft, "title", draft.ref)}" was not written in its place or beside '
                "it. To change it, ask for changes and say how."
            )
            continue
        guarded = [key for key in replaced if key in held and _words_of_item(held[key]) != words]
        rewritten = (
            same_item
            if same_item is not None and _words_of_item(same_item) != words
            else next((held[key] for key in guarded if title == _normal(title_of(held[key]))), None)
        )
        if rewritten is not None:
            told.append(
                f"{rewritten['key']} {title_of(rewritten)} stands on what you decided, and no "
                "request of yours asks to change it: the change was not written."
            )
            continue
        if guarded:
            draft.supersedes = [key for key in draft.supersedes if str(key) not in guarded]
            told += [
                f"{key} {title_of(held[key])} stands on what you decided, so it was not "
                f'replaced; "{getattr(draft, "title", draft.ref)}" was written beside it. Say '
                "which one holds if they disagree."
                for key in guarded
            ]
        kept.append(draft)
    return kept, told


def _asked_again(
    draft: Any, words: str, replaced: Sequence[str], held: Mapping[str, ItemRecord]
) -> ItemRecord | None:
    """The decided assumption that a draft under another key would put to the user again."""
    ref = str(draft.ref)
    for key, item in held.items():
        if item.get("kind") != "assumption" or key == ref:
            continue
        if key in replaced or _words_of_item(item) == words:
            return item
    return None


def listing(items: Sequence[ItemRecord], deleted: Sequence[ItemRecord]) -> str:
    """What an agent that writes a document is told of the user's own work, empty when none."""
    parts: list[str] = []
    own = own_items(items)
    if own:
        parts.append(
            "The user wrote or edited these themselves. Keep each as it stands; change one only "
            "when a request of the user asks for that change:"
        )
        parts.extend(f"- {key} {title_of(item)}" for key, item in sorted(own.items()))
    for heading, found in (
        (
            "The user deleted these.",
            [item for item in deleted if item["review_status"] != "superseded"],
        ),
        (
            "These were taken out earlier.",
            [item for item in deleted if item["review_status"] == "superseded"],
        ),
    ):
        if not found:
            continue
        parts.append(
            f"{heading} Write none of them again, also not under another title, unless the user "
            "asks for it:"
        )
        parts.extend(f"- {title_of(item)}" for item in found)
    return "\n".join(parts)


__all__ = [
    "LIFECYCLE_FIELDS",
    "Held",
    "keep_decided",
    "listing",
    "newcomers",
    "own_items",
    "respect",
    "stands_on_the_user",
    "title_of",
]
