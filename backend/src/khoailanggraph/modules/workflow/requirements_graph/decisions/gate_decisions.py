"""Bounded AI decisions for workflow gate points — "prod, not god".

The LangGraph workflow owns the control flow; this module calls a cheap,
calibrated decision model (Jev via typesafe_sdk, an LLM, or a mock) at the
three gate points the source proto names: should the interview stop, does
the spec have the right type/priority, and did validation pass.  When the
model's confidence is high the decision is applied automatically; between
the two thresholds the LLM's own value is kept; below the low threshold
the run pushes a human review instead.

The module never changes the graph's topology: the three gate nodes keep
their edges, only the value they write into the state can come from the
decision layer instead of a static default (decisions.py of the source,
ported to khoai-lang-graph).
"""

from __future__ import annotations

from typing import (
    TYPE_CHECKING,
    assert_never,
)

from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_model import (
    DecisionModel,
    DecisionProviderError,
    DecisionResult,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_providers import (
    DecisionProviders,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_settings import (
    DecisionFallback,
    DecisionProvider,
    DecisionSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.llm_decision_model import (
    LLMDecisionModel,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.mock_decision_model import (
    MockDecisionModel,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.workflow.application.ports import RunModelClients
    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
        DecisionSpec,
    )


def get_decision_model(
    settings: DecisionSettings,
    clients: RunModelClients,
    providers: DecisionProviders | None = None,
) -> DecisionModel | None:
    """The decision model that the settings name; None when off. Raises `DecisionProviderError`
    for a provider that the run did not give."""
    match settings.decision_provider:
        case DecisionProvider.OFF:
            return None
        case DecisionProvider.MOCK:
            return MockDecisionModel()
        case DecisionProvider.LLM:
            return LLMDecisionModel(settings, clients)
        case DecisionProvider.JEV:
            factory = (providers or DecisionProviders()).jev
            if factory is None:
                msg = "the jev provider of decisions is not given to this run"
                raise DecisionProviderError(msg)
            return factory(settings)
        case unknown:
            assert_never(unknown)


def run_decision(  # noqa: PLR0913 - each argument is one input of a decision
    settings: DecisionSettings,
    clients: RunModelClients,
    decision_id: str,
    context: Mapping[str, object],
    specs: list[DecisionSpec],
    *,
    providers: DecisionProviders | None = None,
) -> DecisionResult | None:
    """Call the provider that the settings name; on error, fall back (mock by default)."""
    try:
        model = get_decision_model(settings, clients, providers)
        if model is None:
            return None
        return model.decide(decision_id, context, specs)
    except DecisionProviderError:
        if settings.decision_fallback != DecisionFallback.MOCK:
            return None
        fallback_model: DecisionModel = MockDecisionModel()
        result = fallback_model.decide(decision_id, context, specs)
        result.fallback_used = True
        return result
