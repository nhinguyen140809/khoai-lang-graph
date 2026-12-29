"""The frozen per-run configuration and its parameters (DATA_SHAPE: RunConfig).

The executor resolves a `RunConfig` field by field when a run starts, and it
never changes again: `models` is a map for every agent role of the workflow
definition version, `parameters` are the limits of the workflow. Storing it
as a plain JSON object in the run row and validating it here gives both the
run record and the graph the same, typed view of the frozen copy.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.run_defaults import DEFAULT_MAX_STEPS
from khoailanggraph.shared.texts.language import Language
from khoailanggraph.shared.types.model_id import ModelId

# Parameters that a run stored before their removal still carries. They are dropped on read, so
# that such a run can still be resumed or retried; nothing reads their value.
RETIRED_PARAMETERS = frozenset({"max_personas"})


class RunParameters(BaseModel):
    """The parameter set of workflow definition version 2, resolved per run."""

    model_config = ConfigDict(extra="forbid")

    target_sources_num: int = Field(default=3, ge=1, le=10)
    target_personas_num: int = Field(default=3, ge=1, le=10)
    max_turns: int = Field(default=6, ge=1, le=20)
    max_iterations: int = Field(default=2, ge=0, le=5)
    max_reinterviews: int = Field(default=2, ge=0, le=5)
    corpus_builder_max_turns: int = Field(default=26, ge=1, le=70)
    corpus_builder_max_tool_calls: int = Field(default=16, ge=1, le=60)
    planner_max_turns: int = Field(default=22, ge=1, le=50)
    planner_max_tool_calls: int = Field(default=12, ge=1, le=40)
    interviewer_max_turns: int = Field(default=22, ge=1, le=50)
    interviewer_max_tool_calls: int = Field(default=12, ge=1, le=40)
    intent_router_max_turns: int = Field(default=30, ge=1, le=50)
    intent_router_max_tool_calls: int = Field(default=20, ge=1, le=40)
    persona_generator_max_turns: int = Field(default=40, ge=1, le=70)
    persona_generator_max_tool_calls: int = Field(default=30, ge=1, le=60)
    stakeholder_miner_max_turns: int = Field(default=50, ge=1, le=110)
    stakeholder_miner_max_tool_calls: int = Field(default=40, ge=1, le=100)
    validator_max_turns: int = Field(default=50, ge=1, le=110)
    validator_max_tool_calls: int = Field(default=40, ge=1, le=100)
    analyst_max_turns: int = Field(default=50, ge=1, le=110)
    analyst_max_tool_calls: int = Field(default=40, ge=1, le=100)
    requirement_engineer_max_turns: int = Field(default=50, ge=1, le=110)
    requirement_engineer_max_tool_calls: int = Field(default=40, ge=1, le=100)
    backlog_manager_max_turns: int = Field(default=70, ge=1, le=160)
    backlog_manager_max_tool_calls: int = Field(default=60, ge=1, le=150)

    @model_validator(mode="before")
    @classmethod
    def _drop_retired(cls, value: object) -> object:
        """A run config written before a parameter was removed still parses."""
        if not isinstance(value, dict):
            return value
        return {name: item for name, item in value.items() if name not in RETIRED_PARAMETERS}


class RunConfig(BaseModel):
    """The frozen operating parameters of one run (docs/DATA_SHAPE §6)."""

    model_config = ConfigDict(extra="forbid")

    models: dict[AgentRole, ModelId]
    review_checkpoints: list[str]
    output_language: Language = Language.EN
    max_steps: int = Field(default=DEFAULT_MAX_STEPS, ge=1)
    max_cost_usd: float | None = None
    parameters: RunParameters = Field(default_factory=RunParameters)
