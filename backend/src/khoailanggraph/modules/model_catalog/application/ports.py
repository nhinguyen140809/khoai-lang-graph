"""What the catalog needs from outside the module: the models that the app serves and the agent
roles of the workflow in use."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.modules.model_catalog.domain.offered_model import OfferedModel

# The models that the app serves, in any order.
type OfferedModels = Callable[[], Sequence[OfferedModel]]
# The names of the agent roles of the workflow in use.
type WorkflowRoleNames = Callable[[], Sequence[str]]
