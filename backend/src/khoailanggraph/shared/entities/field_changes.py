"""A partial change of an object: the fields that a request names, with their new values."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True, slots=True, kw_only=True)
class FieldChanges[Field: StrEnum]:
    """The fields that `given` names take the value of the attribute of the same name; the others
    keep their value, whatever the attribute holds. A subclass declares one attribute per member
    of `Field`, named by the value of the member."""

    given: frozenset[Field] = frozenset()

    def values(self) -> dict[Field, object]:
        """The new value of each field that `given` names."""
        return {field: getattr(self, field) for field in self.given}
