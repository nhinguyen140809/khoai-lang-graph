"""The LLM provider of decisions: a model of the run answers the bounded questions."""

from __future__ import annotations

from typing import (
    TYPE_CHECKING,
    Literal,
)

from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_model import (
    DecisionAnswer,
    DecisionModel,
    DecisionResult,
    now_ms,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_prompt import (
    messages_of,
)
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.workflow.application.ports import RunModelClients
    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_settings import (
        DecisionSettings,
    )
    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
        DecisionSpec,
    )
    from khoailanggraph.shared.types.open_types import ModelFields


class LLMDecisionModel(DecisionModel):
    """The gateway LLM answering the bounded questions (DECISION_PROVIDER=llm).

    Uncalibrated by design: the answers carry no confidence, so the policy
    applies them as-is ("applied_unrated") — the questions themselves are
    the bound (declared options, no free prose).
    """

    provider_name = "llm"
    calibrated = False

    def __init__(self, settings: DecisionSettings, clients: RunModelClients) -> None:
        self._settings = settings
        self._clients = clients

    def decide(  # noqa: D102 - older than the rule
        self, decision_id: str, context: Mapping[str, object], specs: list[DecisionSpec]
    ) -> DecisionResult:
        start = now_ms()
        from pydantic import create_model  # noqa: PLC0415 - a schema per batch

        fields: ModelFields = {}
        for spec in specs:
            if spec.kind == "noul":  # noqa: PLR2004 - older than the rule
                fields[spec.name] = (bool, spec.default if spec.default is not None else False)
            else:
                option_values = [option["value"] for option in spec.options or []]
                if not option_values:
                    option_values = [str(spec.default)]
                fields[spec.name] = (
                    Literal[tuple(option_values)],
                    str(spec.default) if spec.default is not None else option_values[0],
                )
        prompt_schema = create_model(f"Decision_{decision_id.replace('-', '_')}", **fields)

        chosen = (self._settings.decision_model or "").strip()
        client = self._clients.client_of_model(ModelId(chosen) if chosen else None)
        outcome = client.structured(
            messages_of(context, specs, self._settings.decision_max_input_chars),
            prompt_schema,
            SCHEMA_SAYS_ALL,
        )
        answers: dict[str, DecisionAnswer] = {}
        for spec in specs:
            value = getattr(outcome, spec.name, None)
            answers[spec.name] = DecisionAnswer(name=spec.name, value=value)
        return DecisionResult(
            decision_id=decision_id,
            provider=self.provider_name,
            calibrated=False,
            answers=answers,
            latency_ms=now_ms() - start,
        )
