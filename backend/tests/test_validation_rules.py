"""The validation pass as a rule of the code: a fixed checklist, the checks the code makes itself,
issues that are settled from one pass to the next, and the bookkeeping of the trace.

A validator that chose its own checks looked at different things in every pass, closed no issue,
and re-counted the ones it found again; a story kept pointing at a requirement that another had
replaced. These tests hold the rules that keep a report honest from one pass to the next.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import nodes
from khoailanggraph.agents.requirements_engineering import validation as checks
from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from khoailanggraph.agents.requirements_engineering.outputs import ValidatorOutput
from khoailanggraph.llm import reset_model_cache
from support.fake_data import _CHECKS_PASSED, DemoData
from support.in_memory_sinks import InMemoryArtifactSink, InMemoryDirectiveSink
from test_workflow import fake_config, run_state

if TYPE_CHECKING:
    from khoailanggraph.agents.requirements_engineering.ports import ItemRecord


def _run(data: DemoData) -> tuple[InMemoryArtifactSink, dict[str, Any]]:
    reset_model_cache()
    sink = InMemoryArtifactSink()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        final = build_re_graph().invoke(
            run_state(), config=fake_config(sink, InMemoryDirectiveSink())
        )
    reset_model_cache()
    return sink, cast("dict[str, Any]", final)


def _reports(sink: InMemoryArtifactSink) -> list[dict[str, Any]]:
    return [entry for entry in sink.artifacts if entry["kind"] == "validation_report"]


def _issues_of(sink: InMemoryArtifactSink, report: dict[str, Any]) -> list[dict[str, Any]]:
    return [entry for entry in sink.items if entry["artifact_id"] == report["artifact_id"]]


class _SilentValidator(DemoData):
    """A validator that says `pass` and judges only half of the checklist."""

    ValidatorOutput = staticmethod(
        lambda system, user, call_number: {
            "status": "pass",
            "checks": _CHECKS_PASSED[:5],
            "issues": [],
        }
    )


def test_a_check_the_model_leaves_out_is_failed_and_the_report_does_not_pass() -> None:
    sink, _final = _run(_SilentValidator())

    first = _reports(sink)[0]
    rows = first["content"]["checks"]
    assert [row["check"] for row in rows] == [check.text for check in checks.ALL_CHECKS]
    left_out = {row["check"]: row["result"] for row in rows}[checks.MODEL_CHECKS[5].text]
    assert left_out == "failed"
    assert first["content"]["status"] == "fail"


def test_every_pass_judges_the_same_checks_in_the_same_order() -> None:
    sink, final = _run(DemoData())

    assert final["status"] == "succeeded"
    lists = [[row["check"] for row in report["content"]["checks"]] for report in _reports(sink)]
    assert len(lists) == 2
    assert lists[0] == lists[1] == [check.text for check in checks.ALL_CHECKS]


class _ForgetfulValidator(DemoData):
    """A validator that finds a problem once and says nothing about it in the next pass."""

    @staticmethod
    def ValidatorOutput(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        if call_number <= 1:
            return {
                "status": "fail",
                "checks": _CHECKS_PASSED,
                "issues": [
                    {
                        "ref": "V1",
                        "title": "The booking window is not defined",
                        "category": "specification",
                        "severity": "medium",
                        "description": "No requirement says how far ahead a booking may be made.",
                        "suggestion": "Name the window in days.",
                        "flags": [],
                    }
                ],
            }
        return {"status": "pass", "checks": _CHECKS_PASSED, "issues": []}


def test_an_issue_the_next_pass_does_not_settle_is_carried_into_its_report() -> None:
    sink, _final = _run(_ForgetfulValidator())

    first, second = _reports(sink)[:2]
    old = next(
        entry
        for entry in _issues_of(sink, first)
        if entry["content"]["title"] == "The booking window is not defined"
    )
    carried = [
        entry
        for entry in _issues_of(sink, second)
        if entry["content"]["title"] == "The booking window is not defined"
    ]
    assert len(carried) == 1
    assert carried[0]["content"]["status"] == "open"
    assert old["content"]["status"] == "open"
    assert any(
        link["link_type"] == "supersedes"
        and link["source_id"] == carried[0]["item_id"]
        and link["target_id"] == old["item_id"]
        for link in sink.links
    )
    # A forgotten problem is not a pass: the report that carries it fails.
    assert second["content"]["status"] == "fail"


def test_an_issue_the_next_pass_settles_as_fixed_is_closed_and_not_counted_again() -> None:
    sink, final = _run(DemoData())

    assert final["status"] == "succeeded"
    first, second = _reports(sink)
    assert _issues_of(sink, first)
    assert {entry["content"]["status"] for entry in _issues_of(sink, first)} == {"fixed"}
    assert _issues_of(sink, second) == []
    assert second["content"]["status"] == "pass"


def _item(key: str, kind: str, links: list[tuple[str, list[str]]], **content: Any) -> ItemRecord:
    return cast(
        "ItemRecord",
        {
            "item_id": f"id-{key}",
            "kind": kind,
            "key": key,
            "version": 1,
            "review_status": "approved",
            "content": {"title": key, **content},
            "links": [
                {"link_type": link_type, "targets": targets, "quotes": {}}
                for link_type, targets in links
            ],
        },
    )


def test_the_checks_of_the_trace_find_each_missing_link() -> None:
    spec = [
        _item("REQ-001", "spec_requirement", [("derived_from", ["AR-001"])]),
        _item("REQ-002", "spec_requirement", [("depends_on", ["REQ-001"])]),
    ]
    backlog = [
        _item("US-001", "backlog_item", [("derived_from", ["REQ-001"])]),
        _item("US-002", "backlog_item", [("derived_from", ["REQ-009"])]),
    ]

    found = {(f.check, f.key) for f in checks.trace_findings(spec, backlog, {"AR-001"})}

    assert found == {
        ("T01", "REQ-002"),  # no story implements it
        ("T03", "REQ-002"),  # it comes only from another requirement
        ("T04", "US-002"),  # its requirement is not in the specification
        ("T02", "US-002"),  # so it implements none
    }


def test_an_issue_found_by_the_code_is_known_as_one() -> None:
    titles = [
        f.title
        for f in checks.trace_findings(
            [_item("REQ-001", "spec_requirement", [])],
            [_item("US-001", "backlog_item", [("derived_from", ["REQ-009"])])],
            set(),
        )
    ]
    assert titles
    assert all(checks.is_code_title(title) for title in titles)
    assert checks.is_code_title("REQ-004 cannot be tested")
    assert not checks.is_code_title("The booking window is not defined")


def _draft(status: str, severity: str) -> ValidatorOutput:
    return ValidatorOutput.model_validate(
        {
            "notes": [{"kind": "doing", "text": "Checking the documents."}],
            "report": "A report.",
            "status": status,
            "checks": [],
            "issues": [
                {
                    "ref": "I1",
                    "title": "A problem",
                    "category": "specification",
                    "severity": severity,
                    "description": "Something is wrong.",
                    "suggestion": None,
                    "flags": [],
                }
            ],
        }
    )


def test_the_decision_layer_cannot_pass_a_report_with_a_high_issue() -> None:
    draft = _draft("fail", "high")
    applied = SimpleNamespace(action="auto", needs_human=False, chosen=True)
    result = SimpleNamespace(value=lambda _name: True, provider="jev")
    with (
        patch.object(nodes, "run_decision", lambda *_a: result),
        patch.object(nodes, "apply_confidence_policy", lambda *_a: applied),
        patch.object(nodes, "_log_decision", lambda *_a: None),
    ):
        verdict = nodes._reviewed_status("fail", draft.issues, [], (1, 1, 1))
    assert verdict == "fail"


def test_a_low_remark_alone_does_not_fail_a_report_the_model_passes() -> None:
    draft = _draft("pass", "low")
    rows = [{"check": "x", "result": "passed", "note": ""}]
    assert nodes._final_status(draft, draft.issues, rows) == "pass"
    assert nodes._final_status(_draft("pass", "medium"), _draft("pass", "medium").issues, rows) == (
        "fail"
    )


def _asking(*questions: str) -> Any:
    return SimpleNamespace(review=SimpleNamespace(questions=list(questions)))


def test_the_engineer_sent_back_by_the_validation_may_ask_a_new_question() -> None:
    """A rework after a failed validation can meet a decision no one asked yet; its question
    reaches the user. The step that comes back from the answers asks nothing again."""
    answered = {"node": "ask_spec", "option": "", "feedback": "Two minutes.", "automatic": False}
    reviewed = {"node": "checkpoint_spec", "option": "ok", "feedback": "", "automatic": False}

    back_from_the_answers = _asking("How fast?")
    nodes._ask_once_a_round(
        back_from_the_answers,
        cast("Any", {"checkpoint_outcomes": [answered], "iteration_count": 0}),
        "ask_spec",
    )
    sent_back_by_the_validation = _asking("Where does the renewal status come from?")
    nodes._ask_once_a_round(
        sent_back_by_the_validation,
        cast("Any", {"checkpoint_outcomes": [answered, reviewed], "iteration_count": 1}),
        "ask_spec",
    )

    assert back_from_the_answers.review.questions == []
    assert sent_back_by_the_validation.review.questions == [
        "Where does the renewal status come from?"
    ]


class _Notes:
    def __init__(self) -> None:
        self.notes: list[dict[str, str]] = []

    def add_notes(self, notes: list[dict[str, str]]) -> None:
        self.notes.extend(notes)


def _issue(key: str, *flags: str) -> Any:
    return {
        "item_id": key,
        "kind": "validation_issue",
        "key": key,
        "version": 1,
        "review_status": "draft",
        "content": {"status": "open", "severity": "high"},
        "links": [{"link_type": "flags", "targets": list(flags), "quotes": {}}],
    }


def _requirement(ref: str, *supersedes: str) -> Any:
    return SimpleNamespace(ref=ref, supersedes=list(supersedes))


def _question(key: str) -> Any:
    return SimpleNamespace(key=key)


def _answer(issue: str, action: str, *items: str) -> Any:
    return SimpleNamespace(issue=issue, action=action, items=list(items), note="")


def test_a_rework_answers_each_issue_and_asks_the_decisions_first() -> None:
    """A rework that left an issue unanswered, claimed a change it did not write, or claimed a
    question it did not ask is said in the step; the question that decides an issue goes first in
    the review, which has room for few."""
    issues = [
        _issue("VAL-001", "REQ-001"),
        _issue("VAL-002", "REQ-002"),
        _issue("VAL-003", "REQ-003", "REQ-004"),
        _issue("VAL-004", "REQ-005"),
        _issue("VAL-005", "REQ-006"),
    ]
    draft = SimpleNamespace(
        requirements=[_requirement("R1", "REQ-001")],
        review=SimpleNamespace(questions=[_question("speed"), _question("mood_source")]),
        answers=[
            _answer("VAL-001", "changed", "REQ-001"),
            _answer("VAL-002", "changed", "REQ-002"),  # claims a change it did not write
            _answer("VAL-003", "asked", "mood_source"),
            _answer("VAL-004", "asked", "colour"),  # no such question
        ],  # VAL-005 is not answered
    )
    sink = _Notes()

    nodes._check_the_answers(cast("Any", sink), draft, issues)

    said = " ".join(note["text"] for note in sink.notes)
    assert "VAL-002" in said
    assert "VAL-004" in said
    assert "did not answer the issue VAL-005" in said
    assert "VAL-001" not in said
    assert "VAL-003" not in said
    assert len(sink.notes) == 3
    assert [q.key for q in draft.review.questions] == ["mood_source", "speed"]


class _Spec:
    """A requirement draft as the engineer returns it."""

    def __init__(self, ref: str, statement: str, *supersedes: str) -> None:
        self.ref = ref
        self.statement = statement
        self.supersedes = list(supersedes)

    def model_dump(self, **_kwargs: Any) -> dict[str, Any]:
        return {"statement": self.statement}


def test_the_rework_of_a_failed_validation_writes_only_what_the_issues_flag() -> None:
    """Run Q6: the rework added 'podcasts' to a requirement no issue named, and the next pass
    failed on it. A change to an unflagged requirement is not written; the flagged one, a
    requirement that stays the same and a new one are."""
    current = {
        "REQ-001": {"key": "REQ-001", "content": {"statement": "Video, music, news, games."}},
        "REQ-002": {"key": "REQ-002", "content": {"statement": "The mood list."}},
        "REQ-003": {"key": "REQ-003", "content": {"statement": "Ten minutes."}},
    }
    draft = SimpleNamespace(
        requirements=[
            _Spec("REQ-001", "Video, music, news, podcasts, games."),  # unflagged change
            _Spec("REQ-002", "The mood list: calm, happy, tired."),  # flagged
            _Spec("REQ-003", "Ten minutes."),  # the same words
            _Spec("R1", "Podcasts too.", "REQ-001"),  # replaces an unflagged one
            _Spec("R2", "A new rule."),  # new
        ]
    )
    sink = _Notes()

    nodes._hold_to_the_flagged(
        cast("Any", sink), draft, [_issue("VAL-001", "REQ-002")], cast("Any", current)
    )

    assert [entry.ref for entry in draft.requirements] == ["REQ-002", "REQ-003", "R2"]
    assert len(sink.notes) == 2
    assert all("REQ-001" in note["text"] for note in sink.notes)


def test_only_the_rework_a_validation_sent_back_is_held_to_its_issues() -> None:
    issues = [_issue("VAL-001", "REQ-001")]
    passed = {"node": "checkpoint_spec", "option": "ok", "feedback": "", "automatic": True}
    asked_for_changes = {
        "node": "checkpoint_spec",
        "option": "not_ok",
        "feedback": "Add podcasts.",
        "automatic": False,
    }
    answered = {"node": "ask_spec", "option": "", "feedback": "x", "automatic": False}

    assert nodes._a_rework_of_the_validation({"checkpoint_outcomes": [passed]}, issues)
    assert nodes._a_rework_of_the_validation({"checkpoint_outcomes": [passed, answered]}, issues)
    assert not nodes._a_rework_of_the_validation(
        {"checkpoint_outcomes": [passed, asked_for_changes]}, issues
    )
    assert not nodes._a_rework_of_the_validation({"checkpoint_outcomes": [passed]}, [])


def test_the_same_words_written_again_are_no_new_version() -> None:
    class _Sink:
        updated = False

        def update_item_content(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            self.updated = True
            return {}

    sink = _Sink()
    entry = {
        "item_id": "i1",
        "kind": "spec_requirement",
        "key": "REQ-001",
        "version": 3,
        "content": {"title": "T", "statement": "S"},
    }

    item = nodes.write_or_update(
        cast("Any", sink),
        "a1",
        "spec_requirement",
        {"title": "T", "statement": "S"},
        ref="REQ-001",
        current={"REQ-001": entry},
    )

    assert not sink.updated
    assert item["version"] == 3
