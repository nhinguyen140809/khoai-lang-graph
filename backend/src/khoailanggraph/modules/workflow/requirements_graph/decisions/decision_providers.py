"""The providers of decisions that the workflow does not build itself: the run gives each one, so
that the workflow imports no library of a provider."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_model import (
        DecisionModel,
    )
    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_settings import (
        DecisionSettings,
    )

# Builds the decision model of the settings; raises `DecisionProviderError` when its library is
# not installed.
type DecisionModelFactory = Callable[[DecisionSettings], DecisionModel]


@dataclass(frozen=True)
class DecisionProviders:
    """The factories of the decision models that a run may use besides the built-in ones."""

    jev: DecisionModelFactory | None = None
