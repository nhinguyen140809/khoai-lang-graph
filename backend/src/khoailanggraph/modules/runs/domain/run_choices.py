"""What the sender of a message chose for a run that the message may start."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.run_defaults import RunDefaults
    from khoailanggraph.shared.types.model_id import ModelId


@dataclass(frozen=True, kw_only=True)
class RunChoices:
    """The settings and the models that the sender chose; None means not chosen."""

    run_defaults: RunDefaults | None = None
    models: Mapping[AgentRole, ModelId] | None = None

    def is_empty(self) -> bool:
        """Whether the sender chose nothing."""
        return self.run_defaults is None and not self.models
