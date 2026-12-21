"""The fields of an answer that take a value of a list which its schema does not hold.

A value that differs from an allowed one in its form only is written as the list writes it. Any
other value is a problem for the model to settle: code that guessed what the model meant would
change the answer without anybody knowing.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.shared.agents.validation_issues import InvalidOutputError
from khoailanggraph.shared.types.validation_issue import ValidationIssue

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from khoailanggraph.shared.types.vocabulary import Vocabulary


class NoneFits(StrEnum):
    """What becomes of a field for which the model finds no allowed value."""

    # The field is optional.
    LEAVE_EMPTY = "leave_empty"
    # The entry of the list that holds the field is left out.
    DROP_ENTRY = "drop_entry"
    # The model must choose; without a choice the whole answer is refused.
    REFUSE = "refuse"


@dataclass(frozen=True)
class ClosedField:
    """One such field: its path through the answer, lists included (`items.topic`), and its list.
    An empty list allows every value."""

    path: str
    vocabulary: Vocabulary
    none_fits: NoneFits = NoneFits.REFUSE
    # Kept, instead of refusing the answer, when the model never chose.
    last_resort: str | None = None


# For an answer whose schema already says everything that can be checked.
SCHEMA_SAYS_ALL: tuple[ClosedField, ...] = ()


@dataclass(frozen=True)
class _Way:
    """The way from the answer to a place in it."""

    path: str = ""
    # The innermost list on the way, and the entry of it that the way goes through.
    entries: list[object] | None = None
    entry: object = None


@dataclass(frozen=True)
class OpenValue:
    """A value that is not in the list of its field, and where it stands in the answer."""

    field: ClosedField
    issue: ValidationIssue
    way: _Way
    # The model and its field with the value; None when the value is itself an entry of a list.
    holder: tuple[BaseModel, str] | None = None

    def settle(self, value: str | None) -> bool:
        """Put the choice of the model in the answer, where None says that nothing fits. False
        when the value is still not an allowed one."""
        chosen = None if value is None else self.field.vocabulary.same_as(value)
        if chosen is not None:
            self._put(chosen)
            return True
        return value is None and self._leave_out()

    def give_up(self) -> None:
        """Settle the value without the model, as the field says; refuse the answer otherwise."""
        if self._leave_out():
            return
        if self.field.last_resort is None:
            raise InvalidOutputError([self.issue])
        self._put(self.field.last_resort)

    def _leave_out(self) -> bool:
        entries = self.way.entries
        if self.field.none_fits == NoneFits.LEAVE_EMPTY:
            self._put(None)
        elif self.field.none_fits == NoneFits.DROP_ENTRY and entries is not None:
            entries[:] = [entry for entry in entries if entry is not self.way.entry]
        else:
            return False
        return True

    def _put(self, value: str | None) -> None:
        if self.holder is not None:
            setattr(*self.holder, value)
        elif self.way.entries is not None:
            # By identity, since the positions move as other entries are left out.
            places = [at for at, entry in enumerate(self.way.entries) if entry is self.way.entry]
            for place in places[:1]:
                self.way.entries[place] = value


def open_values(answer: BaseModel, fields: Sequence[ClosedField]) -> list[OpenValue]:
    """The values of the fields that are not in their list, once every value that differs in its
    form only is written as the list writes it."""
    found = []
    for field in fields:
        if not field.vocabulary.values:
            continue
        for value in _values_at(field, answer, field.path.split("."), _Way()):
            given = value.issue.given or ""
            same = field.vocabulary.same_as(given)
            if same is None:
                found.append(value)
            elif same != given:
                value.settle(same)
    return found


def _values_at(
    field: ClosedField, node: BaseModel, names: Sequence[str], way: _Way
) -> Iterator[OpenValue]:
    name, *rest = names
    value = getattr(node, name)
    path = f"{way.path}.{name}".removeprefix(".")
    if isinstance(value, list):
        for index, entry in enumerate(value):
            inside = _Way(f"{path}[{index}]", value, entry)
            if rest:
                yield from _values_at(field, entry, rest, inside)
            else:
                yield OpenValue(field, _issue(field, entry, inside.path), inside)
        return
    here = replace(way, path=path)
    if rest:
        if isinstance(value, BaseModel):
            yield from _values_at(field, value, rest, here)
    elif value or field.none_fits == NoneFits.REFUSE:
        yield OpenValue(field, _issue(field, value, path), here, (node, name))


def _issue(field: ClosedField, value: object, path: str) -> ValidationIssue:
    given = "" if value is None else str(value)
    allowed = " | ".join(field.vocabulary.values)
    null = "" if field.none_fits == NoneFits.REFUSE else ", or null when none of them fits"
    closest = next(iter(field.vocabulary.closest_to(given)), None)
    return ValidationIssue(f"This must be one of: {allowed}{null}", path, given, closest)
