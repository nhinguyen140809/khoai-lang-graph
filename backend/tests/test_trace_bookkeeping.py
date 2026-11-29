"""The bookkeeping of the trace: links follow a requirement that another replaced, a link may
depend on a requirement the round left alone, and the words of a link stand on the side whose item
holds them.

These were the issues a validation found in every rework although no document was wrong in them:
a story still derived from the requirement its replacement had taken over, and quotes dropped
because the model had put the words of one end on the other.
"""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import nodes
from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from khoailanggraph.llm import reset_model_cache
from support.fake_data import DemoData
from support.in_memory_sinks import InMemoryArtifactSink, InMemoryDirectiveSink
from test_workflow import fake_config, run_state

if TYPE_CHECKING:
    from khoailanggraph.agents.requirements_engineering.ports import ArtifactSink


def _run(data: DemoData) -> tuple[InMemoryArtifactSink, dict[str, Any]]:
    reset_model_cache()
    sink = InMemoryArtifactSink()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        final = build_re_graph().invoke(
            run_state(), config=fake_config(sink, InMemoryDirectiveSink())
        )
    reset_model_cache()
    return sink, cast("dict[str, Any]", final)


def test_no_story_points_at_a_requirement_that_was_replaced() -> None:
    """The demo rework replaces REQ-004; the backlog written after it names the old key. The trace
    points at the requirement that stands."""
    sink, final = _run(DemoData())

    assert final["status"] == "succeeded"
    by_id = {entry["item_id"]: entry for entry in sink.items}
    replaced = {entry["item_id"] for entry in sink.items if entry["review_status"] == "superseded"}
    assert any(by_id[item_id]["kind"] == "spec_requirement" for item_id in replaced)
    stale = [
        link
        for link in sink.links
        if link["link_type"] == "derived_from"
        and by_id[link["source_id"]]["kind"] == "backlog_item"
        and by_id[link["source_id"]]["review_status"] != "superseded"
        and link["target_id"] in replaced
    ]
    assert stale == []


class _QuoteSink:
    """Two items, as the quote rules read them."""

    def __init__(self) -> None:
        self.records = {
            "issue": {"kind": "validation_issue", "key": "VAL-001", "content": {"title": "T"}},
            "req": {
                "kind": "spec_requirement",
                "key": "REQ-001",
                "content": {"statement": "The list opens within two seconds."},
            },
        }

    def read_item(self, item_id: str) -> dict[str, Any]:
        return self.records[item_id]


def test_words_of_the_flagged_item_given_as_the_issue_side_are_moved_to_the_item() -> None:
    sink = cast("ArtifactSink", _QuoteSink())

    moved = nodes._sided_quotes(sink, "flags", "issue", "req", ("within two seconds", None))
    kept = nodes._sided_quotes(sink, "flags", "issue", "req", ("not in either item", None))

    assert moved == (None, "within two seconds")
    assert kept == ("not in either item", None)


class _NotesSink:
    def __init__(self) -> None:
        self.notes: list[dict[str, str]] = []

    def add_notes(self, notes: list[dict[str, str]]) -> None:
        self.notes.extend(notes)


def test_a_need_of_the_idea_stands_on_its_words_and_a_need_from_nothing_is_left_out() -> None:
    """A part of the idea no interviewee spoke about is a latent need without a message: its
    reasoning quotes the idea, and the code checks the words are the idea's."""
    idea = "I want one app to watch videos, read news, and play minigames when I have time."
    from_idea = SimpleNamespace(
        ref="L1",
        title="Minigames",
        reasoning='The idea asks to "play minigames"; no interviewee spoke about games.',
        evidenced_by=[],
    )
    invented = SimpleNamespace(
        ref="L2",
        title="Leaderboards",
        reasoning='Players like "global leaderboards" in games.',
        evidenced_by=[],
    )
    current = SimpleNamespace(ref="LAT-001", title="Kept", reasoning="", evidenced_by=[])
    sink = _NotesSink()

    kept = nodes._grounded_latent_needs(
        cast("ArtifactSink", sink), [from_idea, invented, current], idea, {"LAT-001": {}}
    )

    assert [entry.ref for entry in kept] == ["L1", "LAT-001"]
    assert len(sink.notes) == 1
    assert "Leaderboards" in sink.notes[0]["text"]


def test_the_same_words_on_both_sides_of_a_flag_are_one_quote_kept_on_the_item() -> None:
    sink = cast("ArtifactSink", _QuoteSink())

    doubled = ("within two seconds", "within two seconds")

    assert nodes._sided_quotes(sink, "flags", "issue", "req", doubled) == (
        None,
        "within two seconds",
    )


def _spec_draft(ref: str, *derived_from: str) -> Any:
    return SimpleNamespace(ref=ref, derived_from=list(derived_from))


def test_a_requirement_built_on_a_promoted_need_traces_to_the_analyzed_requirement() -> None:
    """The engineer reads the latent needs and cites one; the trace runs through the analyzed
    requirement made from it. A need that no analyzed requirement carries leaves no link, and the
    step says so instead of hiding it in the log."""
    known: dict[str, Any] = {
        "AR-001": {"kind": "analyzed_requirement", "item_id": "a1", "key": "AR-001"},
        "LN-001": {"kind": "latent_need", "item_id": "l1", "key": "LN-001"},
        "LN-002": {"kind": "latent_need", "item_id": "l2", "key": "LN-002"},
    }
    analysis = [
        {
            "item_id": "a1",
            "kind": "analyzed_requirement",
            "key": "AR-001",
            "version": 1,
            "review_status": "approved",
            "content": {},
            "links": [{"link_type": "derived_from", "targets": ["LN-001"], "quotes": {}}],
        }
    ]
    draft = SimpleNamespace(
        requirements=[
            _spec_draft("R1", "LN-001"),
            _spec_draft("R2", "AR-001", "LN-001"),
            _spec_draft("R3", "LN-002"),
        ]
    )
    sink = _NotesSink()

    nodes._normalize_engineer_derived_from(
        cast("ArtifactSink", sink), cast("Any", draft), cast("Any", known), cast("Any", analysis)
    )

    assert [r.derived_from for r in draft.requirements] == [["AR-001"], ["AR-001"], []]
    assert len(sink.notes) == 1
    assert "LN-002" in sink.notes[0]["text"]


class _PromotesOnPaper(DemoData):
    """An analyst that writes a need of the idea, marks it promoted and derives nothing from it;
    asked again for that need by key, it writes the analyzed requirement when `answers`."""

    answers = True

    def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        if "These needs of the idea" not in user:
            output = DemoData.AnalystOutput(system, user, call_number)
            output["latent_needs"].append(
                {
                    "ref": "LN9",
                    "title": "Find a mentor",
                    "description": "The student finds a mentor on the platform.",
                    "reasoning": 'The idea says "find mentors"; no interviewee spoke about it.',
                    "confidence": "high",
                    "disposition": "promoted",
                    "evidenced_by": [],
                    "involves": [],
                }
            )
            return output
        key = re.search(r"- (LN-\d+):", user)
        assert key is not None
        follow = DemoData.AnalystOutput(system, user, 1)
        for part in (
            "raw_requirements",
            "latent_needs",
            "assumptions",
            "ambiguity_issues",
            "conflicts",
        ):
            follow[part] = []
        follow["analyzed_requirements"] = (
            [
                {
                    "ref": "AN1",
                    "title": "Find a mentor",
                    "statement": "A student can find a mentor on the platform.",
                    "type": "functional",
                    "quality_category": None,
                    "priority": "must",
                    "rationale": "The idea asks for it.",
                    "derived_from": [key.group(1)],
                    "involves": [],
                }
            ]
            if self.answers
            else []
        )
        return follow


def _need(sink: InMemoryArtifactSink, title: str) -> dict[str, Any]:
    return next(
        entry
        for entry in sink.items
        if entry["kind"] == "latent_need" and entry["content"].get("title") == title
    )


def test_a_need_of_the_idea_marked_promoted_with_nothing_derived_is_asked_for_by_key() -> None:
    """The analyst marked a need of the idea promoted and wrote no analyzed requirement for it,
    so the specification could not trace a requirement to it. The node asks once more, naming
    the need, and the analyzed requirement it writes is derived from it."""
    sink, final = _run(_PromotesOnPaper())

    assert final["status"] == "succeeded"
    need = _need(sink, "Find a mentor")
    assert any(
        link["link_type"] == "derived_from" and link["target_id"] == need["item_id"]
        for link in sink.links
    )


def test_a_need_of_the_idea_still_carried_by_nothing_is_open_and_said() -> None:
    data = _PromotesOnPaper()
    data.answers = False
    sink, _final = _run(data)

    assert _need(sink, "Find a mentor")["content"]["disposition"] == "open"
    assert any("Find a mentor" in note["text"] for note in sink.notes)


def test_a_requirement_resting_on_an_assumption_traces_to_what_the_assumption_concerns() -> None:
    known: dict[str, Any] = {
        "AR-001": {"kind": "analyzed_requirement", "item_id": "a1", "key": "AR-001"},
        "ASM-001": {"kind": "assumption", "item_id": "s1", "key": "ASM-001"},
        "ASM-002": {"kind": "assumption", "item_id": "s2", "key": "ASM-002"},
    }

    def _record(key: str, kind: str, links: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "item_id": key,
            "kind": kind,
            "key": key,
            "version": 1,
            "review_status": "approved",
            "content": {},
            "links": links,
        }

    analysis = [
        _record("AR-001", "analyzed_requirement", []),
        _record(
            "ASM-001",
            "assumption",
            [{"link_type": "concerns", "targets": ["AR-001"], "quotes": {}}],
        ),
        _record("ASM-002", "assumption", []),
    ]
    draft = SimpleNamespace(
        requirements=[_spec_draft("R1", "ASM-001"), _spec_draft("R2", "ASM-002")]
    )
    sink = _NotesSink()

    nodes._normalize_engineer_derived_from(
        cast("ArtifactSink", sink), cast("Any", draft), cast("Any", known), cast("Any", analysis)
    )

    assert [r.derived_from for r in draft.requirements] == [["AR-001"], []]
    assert ["ASM-002" in note["text"] for note in sink.notes] == [True]
