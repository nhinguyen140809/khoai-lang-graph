"""How what an agent writes in a round of rework meets the items that a document already has.

An agent names an item that it writes again, or says which items a new one replaces. Whether a
change keeps the item or makes a new one is a rule of the change set, not of the agents.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from khoailanggraph.modules.artifacts.domain.errors import StaleItemError
from khoailanggraph.modules.artifacts.domain.links import SUPERSEDES
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
from khoailanggraph.modules.workflow.application.ports import RunLimitError
from khoailanggraph.modules.workflow.requirements_engineering.state import ItemRef
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Iterable, MutableMapping, Sequence

    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.modules.workflow.requirements_engineering.step_changes import StepChanges
    from khoailanggraph.shared.types.workflow_kinds import ItemKind

logger = structlog.get_logger(__name__)

# The reason of the new version of an item in a round of rework.


class DraftWriter:
    """Writes the drafts of an agent into one document.

    `known` gives the item for each key and each name that the agent uses. It follows the writes:
    the key of an item that was replaced leads to the item that took its place, so that what is
    written later is linked to what counts now.
    """

    def __init__(
        self,
        changes: StepChanges,
        artifact_id: str,
        current: Iterable[ItemRecord],
        known: MutableMapping[str, ItemRef],
    ) -> None:
        self._changes = changes
        self._artifact_id = artifact_id
        self._current = {item["key"]: item for item in current}
        self._known = known
        for key, item in self._current.items():
            known[key] = ItemRef(
                item_id=item["item_id"], kind=item["kind"], key=key, version=item["version"]
            )

    def written_again(
        self, kind: ItemKind, ref: str, title: object, supersedes: Sequence[str] = ()
    ) -> ItemRecord | None:
        """The item of the document that a draft writes again, or None for a new item.

        A draft names the item by its key, or carries the same title: writing it as a new item is
        how one requirement ends up in the document twice, saying two things. An item that the draft
        says it replaces is not found by its title.
        """
        named = self._current.get(ref)
        if named is not None and named["kind"] == kind:
            return named
        wanted = _comparable(title)
        same_title = (
            item
            for item in self._current.values()
            if item["kind"] == kind
            and item["key"] not in supersedes
            and _comparable(item["content"].get("title")) == wanted
        )
        return next(same_title, None) if wanted else None

    def write(
        self,
        kind: ItemKind,
        content: dict[str, object],
        *,
        ref: str,
        supersedes: Sequence[str] = (),
    ) -> ItemRef:
        """Write a draft: the item that it writes again, or a new one."""
        existing = self.written_again(kind, ref, content.get("title"), supersedes)
        if existing is None:
            return self.add(kind, content, ref=ref, supersedes=supersedes)
        key = existing["key"]
        if self._known[key]["item_id"] != existing["item_id"]:
            # An earlier draft took its place already: this one is another part of a split.
            return self.add(kind, content, ref=ref, supersedes=[*supersedes, key])
        try:
            item = self._changes.rewrite_item(
                existing["item_id"],
                content,
                reason=ChangeReason.REWORK,
                expected_version=existing["version"],
            )
        except StaleItemError as exc:
            raise RunLimitError(ErrorCode.ITEM_CONFLICT, str(exc)) from exc
        self._known[key] = item
        self._supersede(item, [other for other in supersedes if other != key])
        return self._know(item, ref)

    def add(
        self,
        kind: ItemKind,
        content: dict[str, object],
        *,
        ref: str,
        supersedes: Sequence[str] = (),
    ) -> ItemRef:
        """Write a draft as a new item, which stands where the first item that it replaces stood."""
        replaced = (self._current[key]["item_id"] for key in supersedes if key in self._current)
        item = self._changes.add_item(
            self._artifact_id, kind, content, in_place_of=next(replaced, None)
        )
        self._supersede(item, supersedes)
        return self._know(item, ref)

    def _know(self, item: ItemRef, ref: str) -> ItemRef:
        self._known[ref] = self._known[item["key"]] = item
        return item

    def _supersede(self, item: ItemRef, keys: Sequence[str]) -> None:
        """Say that an item takes the place of others.

        A key that is not in the document is left alone: it was replaced in an earlier round, or the
        model named it from nowhere, and neither is worth failing a step for.
        """
        for key in dict.fromkeys(keys):
            replaced = self._current.get(key)
            if replaced is None:
                logger.warning("supersedes a key that is not in the artifact", key=key)
                continue
            self._changes.add_link(
                source_id=item["item_id"], target_id=replaced["item_id"], link_type=SUPERSEDES
            )
            if self._known[key]["item_id"] == replaced["item_id"]:
                self._known[key] = item


def _comparable(title: object) -> str:
    """A title as a value to compare: case and spacing do not make another item."""
    return " ".join(str(title or "").split()).casefold()


__all__ = ["DraftWriter"]
