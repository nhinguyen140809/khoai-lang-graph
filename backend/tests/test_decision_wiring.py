"""The decision-layer wiring: the three gate points of the workflow call it,
and its graded answers replace the LLM's only when the confidence policy
allows (decisions.py: Jev or mock, as the decision settings of the run name it, off by default)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

from khoailanggraph.agents.requirements_engineering import nodes
from khoailanggraph.agents.requirements_engineering.decisions import (
    DecisionAnswer,
    DecisionResult,
    DecisionSpec,
)
from khoailanggraph.agents.requirements_engineering.definition import agent_roles
from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from khoailanggraph.agents.requirements_engineering.state import REState, make_initial_state
from khoailanggraph.llm import reset_model_cache
from khoailanggraph.settings import DecisionProvider, DecisionSettings
from support.fake_data import DEMO_INTENT
from support.in_memory_sinks import InMemoryArtifactSink
from support.run_context import fake_run_context

if TYPE_CHECKING:
    from collections.abc import Generator

    from khoailanggraph.llm import ModelClients


ROLES = sorted(agent_roles())


def _state() -> REState:
    return make_initial_state(
        "project-1",
        DEMO_INTENT,
        {
            "models": dict.fromkeys(ROLES, "fake:demo"),
            "review_checkpoints": [],
            "output_language": "en",
            "max_steps": 200,
            "max_cost_usd": None,
            "parameters": {
                "target_sources_num": 3,
                "target_personas_num": 3,
                "max_personas": 3,
                "max_turns": 6,
                "max_iterations": 2,
            },
        },
        first_run=True,
    )


@pytest.fixture(autouse=True)
def _fresh_models() -> Generator[None]:
    reset_model_cache()
    yield
    reset_model_cache()


def _result(
    decision_id: str,
    specs: list[DecisionSpec],
    confidence: float,
    override: dict[str, Any] | None = None,
) -> DecisionResult:
    """A calibrated provider that echoes every default unless overridden."""
    answers = {}
    for spec in specs:
        value = (override or {}).get(spec.name, spec.default)
        answers[spec.name] = DecisionAnswer(name=spec.name, value=value, confidence=confidence)
    return DecisionResult(
        decision_id=decision_id,
        provider="wiring-test",
        calibrated=True,
        answers=answers,
        latency_ms=1.0,
    )


def test_gate_points_call_the_decision_layer() -> None:
    """interview_turn_policy, spec_type_priority_review, validation_status_review
    all reach the layer; an echoing high-confidence answer changes nothing."""
    calls: list[str] = []

    def _run(
        _settings: DecisionSettings,
        _clients: ModelClients,
        decision_id: str,
        context: dict[str, Any],
        specs: list[DecisionSpec],
    ) -> DecisionResult:
        calls.append(decision_id)
        return _result(decision_id, specs, 0.95)

    sink = InMemoryArtifactSink()
    with patch.object(nodes, "run_decision", _run):
        final = build_re_graph().invoke(_state(), context=fake_run_context(sink))

    assert final["status"] == "succeeded", final.get("error")
    assert set(calls) >= {
        "interview_turn_policy",
        "spec_type_priority_review",
        "validation_status_review",
    }
    # The echo leaves the scripted flow exactly as it is.
    messages = [e for e in sink.items if e["kind"] == "interview_message"]
    assert len(messages) == 18


def test_high_confidence_priority_overrides_the_engineer() -> None:
    """Auto-graded answers replace the engineer's type/priority values."""

    def _run(
        _settings: DecisionSettings,
        _clients: ModelClients,
        decision_id: str,
        context: dict[str, Any],
        specs: list[DecisionSpec],
    ) -> DecisionResult:
        override = {s.name: "could" for s in specs if s.name.endswith("_priority")}
        return _result(decision_id, specs, 0.95, override)

    sink = InMemoryArtifactSink()
    with patch.object(nodes, "run_decision", _run):
        final = build_re_graph().invoke(_state(), context=fake_run_context(sink))

    assert final["status"] == "succeeded", final.get("error")
    specs_written = [e for e in sink.items if e["kind"] == "spec_requirement"]
    assert specs_written
    assert all(str(e["content"].get("priority")) == "could" for e in specs_written)


def test_low_confidence_keeps_the_llm_values() -> None:
    """Between the two thresholds the engineer's own values stay."""

    def _run(
        _settings: DecisionSettings,
        _clients: ModelClients,
        decision_id: str,
        context: dict[str, Any],
        specs: list[DecisionSpec],
    ) -> DecisionResult:
        override = {s.name: "could" for s in specs if s.name.endswith("_priority")}
        return _result(decision_id, specs, 0.5, override)

    sink = InMemoryArtifactSink()
    with patch.object(nodes, "run_decision", _run):
        final = build_re_graph().invoke(_state(), context=fake_run_context(sink))

    assert final["status"] == "succeeded", final.get("error")
    specs_written = [e for e in sink.items if e["kind"] == "spec_requirement"]
    assert specs_written
    assert all(str(e["content"].get("priority")) != "could" for e in specs_written)


def test_the_mock_provider_flows_through_the_real_path() -> None:
    """The mock provider (unpatched) drives the whole workflow through run_decision; mock echoes
    the LLM defaults, so the scripted flow stays identical."""
    sink = InMemoryArtifactSink()
    mock = DecisionSettings(decision_provider=DecisionProvider.MOCK)
    final = build_re_graph().invoke(_state(), context=fake_run_context(sink, decisions=mock))

    assert final["status"] == "succeeded", final.get("error")
    messages = [e for e in sink.items if e["kind"] == "interview_message"]
    assert len(messages) == 18
    specs_written = [e for e in sink.items if e["kind"] == "spec_requirement"]
    assert all(str(e["content"].get("priority")) != "could" for e in specs_written)
