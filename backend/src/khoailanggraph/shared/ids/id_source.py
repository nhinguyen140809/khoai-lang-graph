"""Where the application layer of a module takes new ids from, so a test can choose them."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

# A new random id.
type IdSource = Callable[[], UUID]
