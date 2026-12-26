"""The Jev provider of decisions: bounded, calibrated judgments through `typesafe_sdk`."""

from __future__ import annotations

from typing import (
    TYPE_CHECKING,
    SupportsFloat,
)

from khoailanggraph.modules.workflow.requirements_engineering.decision_model import (
    DecisionAnswer,
    DecisionModel,
    DecisionProviderError,
    DecisionResult,
    now_ms,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.workflow.requirements_engineering.decision_settings import (
        DecisionSettings,
    )
    from khoailanggraph.modules.workflow.requirements_engineering.decision_spec import DecisionSpec


_DEFAULT_NOUL_SPLIT = 0.5


def _as_float(value: object) -> float | None:
    if not isinstance(value, (SupportsFloat, str)):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _jev_answer(spec: DecisionSpec, raw: object) -> DecisionAnswer:
    """One parsed jev answer: a noul probability or a choice + confidence."""
    if spec.kind == "noul":  # noqa: PLR2004 - older than the rule
        probability = _as_float(
            getattr(raw, "noul", None) if not isinstance(raw, dict) else raw.get("noul")
        )
        if probability is None:
            raise DecisionProviderError(f"jev noul answer missing for '{spec.name}'")  # noqa: EM102, TRY003 - older than the rule
        return DecisionAnswer(
            name=spec.name,
            value=probability >= _DEFAULT_NOUL_SPLIT,
            probability=probability,
            confidence=max(probability, 1.0 - probability),
        )
    choice = getattr(raw, "choice", None) if not isinstance(raw, dict) else raw.get("choice")
    confidence = _as_float(
        getattr(raw, "confidence", None) if not isinstance(raw, dict) else raw.get("confidence")
    )
    if choice is None:
        raise DecisionProviderError(f"jev choice answer missing for '{spec.name}'")  # noqa: EM102, TRY003 - older than the rule
    return DecisionAnswer(
        name=spec.name, value=str(choice), probability=None, confidence=confidence
    )


class JevDecisionModel(DecisionModel):  # noqa: D101 - older than the rule
    provider_name = "jev"
    calibrated = True

    def __init__(self, settings: DecisionSettings) -> None:
        self._settings = settings

    def decide(  # noqa: D102 - older than the rule
        self, decision_id: str, context: Mapping[str, object], specs: list[DecisionSpec]
    ) -> DecisionResult:
        start = now_ms()
        try:
            from typesafe_sdk import TypeSafeClient  # noqa: PLC0415 - optional jev group
        except ImportError as exc:
            raise DecisionProviderError(f"typesafe_sdk not installed: {exc}") from exc  # noqa: EM102, TRY003 - older than the rule

        # typesafe-sdk 0.7.5 question shapes: a noul describes its yes/no
        # outcomes as a criteria OBJECT; a choice maps every label to its
        # description (no options list — the proto was written for an older
        # SDK and the request died on normalize_questions validation).
        questions: dict[str, dict[str, object]] = {}
        for spec in specs:
            if spec.kind == "noul":  # noqa: PLR2004 - older than the rule
                questions[spec.name] = {
                    "type": "noul",
                    "criteria": {"true": spec.criteria or spec.name},
                }
            else:
                questions[spec.name] = {
                    "type": "choice",
                    "criteria": {
                        option["value"]: option.get("what", "") for option in spec.options or []
                    },
                }

        settings = self._settings
        api_key = settings.typesafe_api_key
        base_url = settings.typesafe_base_url
        credentials: dict[str, str] = {}
        if api_key:
            credentials["api_key"] = api_key
        if base_url:
            credentials["base_url"] = base_url

        try:
            with TypeSafeClient(**credentials) as client:
                response = client.system_one(state=context, questions=questions)
            raw_answers = getattr(response, "answers", None) or {}
        except Exception as exc:
            raise DecisionProviderError(f"jev system_one call failed: {exc}") from exc  # noqa: EM102, TRY003 - older than the rule

        answers: dict[str, DecisionAnswer] = {}
        for spec in specs:
            raw = raw_answers.get(spec.name)
            if raw is None:
                raise DecisionProviderError(f"jev returned no answer for '{spec.name}'")  # noqa: EM102, TRY003 - older than the rule
            answers[spec.name] = _jev_answer(spec, raw)
        return DecisionResult(
            decision_id=decision_id,
            provider=self.provider_name,
            calibrated=True,
            answers=answers,
            latency_ms=now_ms() - start,
        )
