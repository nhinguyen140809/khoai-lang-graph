"""An agent that writes a value outside its list chooses it again, in a whole run."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from khoailanggraph.llm import reset_model_cache
from support.fake_data import DemoData
from support.in_memory_sinks import InMemoryArtifactSink, InMemoryDirectiveSink
from support.run_context import fake_run_context
from support.scripted_run import run_state

if TYPE_CHECKING:
    from collections.abc import Iterator

WRONG = {
    "raw_requirements": ("topic", "Finding people to learn from"),
    "checks": ("result", "no idea at all"),
    "sources": ("source_type", "blog"),
    "personas": ("stakeholder_type", "Parent"),
}


class _Careless(DemoData):
    """The scripted model, whose first entry of each list has a wrong value. Asked to choose again,
    it gives `chosen` for the field, or fails when there is none."""

    def __init__(self, chosen: dict[str, str | None]) -> None:
        super().__init__()
        self.chosen = chosen
        self.asked: list[str] = []

    def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        return _spoiled(DemoData.AnalystOutput(system, user, call_number), "raw_requirements")

    def ValidatorOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        return _spoiled(DemoData.ValidatorOutput(system, user, call_number), "checks")

    def CorpusBuilderOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        return _spoiled(DemoData.CorpusBuilderOutput(system, user, call_number), "sources")

    def GeneratorOutputV2(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        return _spoiled(DemoData.GeneratorOutputV2(system, user, call_number), "personas")

    def Choices(self, _system: str, user: str, _call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.asked.append(user)
        fields = re.findall(r"^(\d+)\. `[^`]*\.(\w+)`", user, re.MULTILINE)
        return {
            "choices": [
                {"number": int(number), "value": self.chosen[field]}
                for number, field in fields
                if field in self.chosen
            ]
        }


def _spoiled(answer: dict[str, Any], entries: str) -> dict[str, Any]:
    field, value = WRONG[entries]
    first, *others = answer[entries]
    return {**answer, entries: [{**first, field: value}, *others]}


@pytest.fixture(autouse=True)
def fresh_models() -> Iterator[None]:
    reset_model_cache()
    yield
    reset_model_cache()


def _run(model: _Careless) -> tuple[dict[str, Any], InMemoryArtifactSink]:
    sink = InMemoryArtifactSink()
    with patch.object(llm_factory, "make_demo_data", lambda _name: model):
        final = build_re_graph().invoke(
            run_state(), context=fake_run_context(sink, InMemoryDirectiveSink())
        )
    return final, sink


def _values(sink: InMemoryArtifactSink, kind: str, field: str) -> list[object]:
    return [item["content"].get(field) for item in sink.items if item["kind"] == kind]


def _check_results(sink: InMemoryArtifactSink) -> list[str]:
    reports = [entry for entry in sink.artifacts if entry["kind"] == "validation_report"]
    return [check["result"] for check in reports[-1]["content"]["checks"]]


def test_the_values_that_the_agents_choose_again_are_kept() -> None:
    model = _Careless(
        {
            "topic": "mentor discovery and search",
            "result": "passed",
            "source_type": "forum_thread",
            "stakeholder_type": "Student",
        }
    )

    final, sink = _run(model)

    assert final["status"] == "succeeded", final.get("error")
    assert _values(sink, "raw_requirement", "topic")[0] == "mentor discovery and search"
    assert _values(sink, "source_document", "source_type")[0] == "forum_thread"
    assert _values(sink, "persona", "stakeholder_type")[0] == "Student"
    assert _check_results(sink)[0] == "passed"
    for _, value in WRONG.values():
        assert any(value in request for request in model.asked)


def test_what_fits_nothing_is_left_out_and_an_unread_check_did_not_pass() -> None:
    model = _Careless({"topic": None, "stakeholder_type": None, "source_type": "other"})

    final, sink = _run(model)

    assert final["status"] == "succeeded", final.get("error")
    assert _values(sink, "raw_requirement", "topic")[0] is None
    assert "Parent" not in _values(sink, "persona", "stakeholder_type")
    assert _check_results(sink)[0] == "failed"


def test_a_value_the_agent_never_settles_stops_the_run_and_says_which() -> None:
    final, _ = _run(_Careless({"stakeholder_type": "Student"}))

    assert final["status"] == "failed"
    assert final["error"]["code"] == "output_invalid"
    assert "sources[0].source_type" in final["error"]["message"]
