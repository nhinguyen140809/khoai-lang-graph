"""The experiments: which cases run, how often, and in which variants of the configuration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import Field

from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph_evals.model import DataModel, digest_of, load_yaml

if TYPE_CHECKING:
    from pathlib import Path

CONFIG_FILE = "config.yaml"


class Variant(DataModel):
    """One configuration. A field left out keeps the value of the experiment or of the product."""

    # The model of every agent role, then the roles that use another one.
    model: str | None = None
    models: dict[AgentRole, str] = Field(default_factory=dict)
    # The parameters of a run, such as the number of interviewees.
    parameters: dict[str, Any] = Field(default_factory=dict)
    # Settings of the backend by the name of their environment variable (config/app.yaml).
    settings: dict[str, str | int | float] = Field(default_factory=dict)

    def over(self, base: Variant) -> Variant:
        """This variant with what it leaves out taken from `base`."""
        return Variant(
            model=self.model or base.model,
            models={**base.models, **self.models},
            parameters={**base.parameters, **self.parameters},
            settings={**base.settings, **self.settings},
        )

    @property
    def digest(self) -> str:
        """The digest of the configuration."""
        return digest_of(self.model_dump(mode="json"))


class Experiment(DataModel):
    """The `config.yaml` of a folder of `experiments/`."""

    # What the experiment is to find out.
    question: str
    # Sets of cases or single cases, by name.
    cases: tuple[str, ...] = Field(min_length=1)
    repeats: int = Field(ge=1)
    concurrency: int = Field(default=1, ge=1)
    max_steps: int = Field(ge=1)
    run_timeout_minutes: int = Field(ge=1)
    # Of each run of the workflow; a case with messages has one run more for each.
    max_run_cost_usd: float = Field(gt=0)
    # Of all recorded runs together: no run starts that could pass it.
    max_total_cost_usd: float = Field(gt=0)
    shared: Variant = Field(default_factory=Variant)
    variants: dict[str, Variant] = Field(min_length=1)

    def variant(self, name: str) -> Variant:
        """The whole configuration of a variant."""
        return self.variants[name].over(self.shared)


def load_experiment(folder: Path) -> Experiment:
    """The experiment of a folder."""
    return load_yaml(Experiment, folder / CONFIG_FILE)
