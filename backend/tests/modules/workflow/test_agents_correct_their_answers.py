"""An agent that writes a value outside its list chooses it again, in a whole run."""

from __future__ import annotations

import re
from typing import Any
from unittest.mock import patch

from structlog.testing import capture_logs

import khoailanggraph.modules.model_access.infrastructure.factory as llm_factory
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import NO_STAGE
from support.compiled_graphs import compiled_requirements_graph
from support.fake_data import DemoData
from support.in_memory_sinks import InMemoryDirectiveSink, InMemoryStepResults
from support.run_context import fake_run_context
from support.scripted_run import run_state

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


def _run(model: DemoData) -> tuple[dict[str, Any], InMemoryStepResults]:
    sink = InMemoryStepResults()
    with patch.object(llm_factory, "make_demo_data", lambda _name: model):
        final = compiled_requirements_graph().invoke(
            run_state(), context=fake_run_context(sink, InMemoryDirectiveSink())
        )
    return final, sink


def _values(sink: InMemoryStepResults, kind: str, field: str) -> list[object]:
    return [item["content"].get(field) for item in sink.items if item["kind"] == kind]


def _check_results(sink: InMemoryStepResults) -> list[str]:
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


class _KindForStage(DemoData):
    """The scripted model, which files the issue of the validation under a kind of problem instead
    of a stage of the work, and does it again when it is asked to choose."""

    def __init__(self) -> None:
        super().__init__()
        self.asked = 0

    def ValidatorOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        answer = dict(DemoData.ValidatorOutput(system, user, call_number))
        return {
            **answer,
            "issues": [{**issue, "category": "open_issue"} for issue in answer["issues"]],
        }

    def Choices(self, _system: str, user: str, _call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.asked += 1
        numbers = re.findall(r"^(\d+)\. `[^`]*\.category`", user, re.MULTILINE)
        return {"choices": [{"number": int(number), "value": "open_issue"} for number in numbers]}


def test_an_issue_under_no_stage_of_the_work_is_kept_under_the_value_for_none() -> None:
    model = _KindForStage()

    with capture_logs() as logs:
        final, sink = _run(model)

    assert final["status"] == "succeeded", final.get("error")
    assert model.asked, "the model was asked to choose again first"
    # The first issue is the model's; the code adds one of its own after it.
    assert _values(sink, "validation_issue", "category")[0] == NO_STAGE
    settled = [entry for entry in logs if entry["event"] == "answer settled without the model"]
    assert [entry["given"] for entry in settled] == ["open_issue"]


def test_a_category_of_the_list_is_kept_as_the_model_wrote_it() -> None:
    final, sink = _run(DemoData())

    assert final["status"] == "succeeded", final.get("error")
    assert _values(sink, "validation_issue", "category")[0] == "backlog"
