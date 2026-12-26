"""The key of a value of a named value list of the workflow definition: the definition lists the
values, and a field marked with the list takes one of their keys."""

from __future__ import annotations

from typing import NewType

ListedKey = NewType("ListedKey", str)
