"""The id of a model, as the model registry names it: the value that a setting, a project or a run
chooses for an agent role, and that a call records."""

from __future__ import annotations

from typing import NewType

ModelId = NewType("ModelId", str)
