"""The fields that the documents of a run carry beyond the first version of their schemas."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from khoailanggraph.agents.requirements_engineering import definition as wf
from test_workflow import _finished_run

if TYPE_CHECKING:
    from support.in_memory_sinks import InMemoryArtifactSink


def _contents(sink: InMemoryArtifactSink, kind: str) -> list[dict[str, Any]]:
    return [entry["content"] for entry in sink.items if entry["kind"] == kind]


def _artifacts(sink: InMemoryArtifactSink, kind: str) -> list[dict[str, Any]]:
    return [entry["content"] for entry in sink.artifacts if entry["kind"] == kind]


def _keys(list_name: str) -> set[str]:
    entry = next(entry for entry in wf.DEFINITION["value_lists"] if entry["key"] == list_name)
    return {str(value["key"]) for value in entry["values"]}


def test_an_assumption_says_how_much_it_matters_and_how_to_check_it() -> None:
    assumptions = _contents(_finished_run(), "assumption")

    assert assumptions
    for assumption in assumptions:
        assert 1 <= assumption["impact"] <= 5
        assert assumption["validation_plan"].strip()


def test_an_ambiguity_lists_the_readings_that_the_user_can_choose_from() -> None:
    issues = _contents(_finished_run(), "ambiguity_issue")

    assert issues
    assert all(len(issue["interpretations"]) >= 2 for issue in issues)


def test_an_open_conflict_has_no_strategy_yet() -> None:
    conflicts = _contents(_finished_run(), "conflict")

    assert conflicts
    assert all(
        conflict["resolution_strategy"] is None
        for conflict in conflicts
        if conflict["status"] == "open"
    )


def test_a_source_says_what_kind_of_document_it_is() -> None:
    sources = _contents(_finished_run(), "source_document")

    assert sources
    assert {source["source_type"] for source in sources} <= _keys("source_type")


def test_the_backlog_says_what_done_means_and_the_report_what_was_checked() -> None:
    sink = _finished_run()

    (backlog,) = _artifacts(sink, "product_backlog")
    reports = _artifacts(sink, "validation_report")
    assert backlog["definition_of_done"]
    assert reports
    for report in reports:
        assert report["checks"]
        assert {check["result"] for check in report["checks"]} <= _keys("check_result")


def test_the_value_lists_have_the_new_kinds_of_ambiguity_and_conflict() -> None:
    assert {"pragmatic", "referential"} <= _keys("ambiguity_type")
    assert "organizational" in _keys("conflict_type")


def test_a_persona_carries_the_face_the_generator_picked() -> None:
    personas = _contents(_finished_run(), "persona")

    assert len(personas) == 3
    by_type = {str(persona["stakeholder_type"]): persona for persona in personas}
    # The student's face named a hairstyle the catalog does not hold: dropped,
    # so the seed of the item draws that part, and the rest stays as picked.
    student = by_type["Student"]
    assert "hair" not in student["face"]["parts"]
    assert student["face"]["palette"] == "medium-black-brown"
    assert student["face"]["parts"]["glasses"] == "rectangular"
    mentor = by_type["Mentor"]
    assert mentor["face"]["palette"] == "deep-brown-brown"
    assert mentor["face"]["colors"] == {"mouth": "brick"}
    admin = by_type["Administrator"]
    assert admin["face"]["parts"]["beard"] == "pointed"
    assert admin["face"]["parts"]["head"] == "wide"
