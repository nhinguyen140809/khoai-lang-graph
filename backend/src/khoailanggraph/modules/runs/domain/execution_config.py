"""The limits of a run that its execution reads from the frozen config of the run."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.run_defaults import DEFAULT_MAX_STEPS
from khoailanggraph.shared.types.model_id import ModelId


class ExecutionConfig(BaseModel):
    """The part of the config of a run that its execution reads, the same for every workflow; the
    parameters belong to the workflow, which reads them."""

    model_config = ConfigDict(extra="ignore")

    models: dict[AgentRole, ModelId] = Field(default_factory=dict)
    max_steps: int = Field(default=DEFAULT_MAX_STEPS, ge=1)
    max_cost_usd: float | None = None
