"""The validation pass as a rule of the code: a fixed checklist, the checks the code makes itself,
issues that are settled from one pass to the next, and the bookkeeping of the trace.

A validator that chose its own checks looked at different things in every pass, closed no issue,
and re-counted the ones it found again; a story kept pointing at a requirement that another had
replaced. These tests hold the rules that keep a report honest from one pass to the next.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import nodes, review, rounds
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


def _validations(sink: InMemoryArtifactSink) -> list[dict[str, Any]]:
    """The reports of the validations of both documents, without the checks of the specification."""
    return [entry for entry in _reports(sink) if entry["title"] != checks.SPEC_CHECK_TITLE]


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

    first = _validations(sink)[0]
    rows = first["content"]["checks"]
    assert [row["check"] for row in rows] == [check.text for check in checks.ALL_CHECKS]
    left_out = {row["check"]: row["result"] for row in rows}[checks.MODEL_CHECKS[5].text]
    assert left_out == "failed"
    assert first["content"]["status"] == "fail"


def test_every_pass_judges_the_same_checks_in_the_same_order() -> None:
    sink, final = _run(DemoData())

    assert final["status"] == "succeeded"
    lists = [[row["check"] for row in report["content"]["checks"]] for report in _validations(sink)]
    assert len(lists) == 2
    assert lists[0] == lists[1] == [check.text for check in checks.ALL_CHECKS]
    spec_only = [
        [row["check"] for row in report["content"]["checks"]]
        for report in _reports(sink)
        if report["title"] == checks.SPEC_CHECK_TITLE
    ]
    expected = [check.text for check in checks.checks_of(checks.ALL_CHECKS, backlog=False)]
    assert spec_only == [expected, expected]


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
    *earlier, last = _reports(sink)
    found = [entry for report in earlier for entry in _issues_of(sink, report)]
    assert found
    assert {entry["content"]["status"] for entry in found} == {"fixed"}
    assert _issues_of(sink, last) == []
    assert last["content"]["status"] == "pass"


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
    """The verdict follows the points that block, not the word of the model."""
    full = rounds.Look(final=False, full_spec=True, full_backlog=False)

    assert not rounds.blocks(rounds.Point("low"), full)
    assert rounds.blocks(rounds.Point("medium"), full)
    assert rounds.verdict([]) == "pass"
    assert rounds.verdict([_draft("pass", "medium").issues[0]]) == "fail"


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


def _answer(issue: str, action: str, *items: str, question: str | None = None) -> Any:
    return SimpleNamespace(
        issue=issue, action=action, items=list(items), question=question, note=""
    )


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
            _answer("VAL-003", "asked", "REQ-003", question="mood_source"),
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


def test_only_the_repair_a_check_sent_back_is_held_to_its_issues() -> None:
    issues = [_issue("VAL-001", "REQ-001")]
    answered = {"node": "ask_spec", "option": "", "feedback": "x", "automatic": False}
    held = nodes._a_rework_of_the_validation
    repair = {"repairing": "specification", "repair_fresh": True, "checkpoint_outcomes": []}
    later = {"repairing": "specification", "repair_fresh": False, "checkpoint_outcomes": []}

    assert held(repair, issues, "specification")
    # A repair that follows the answered questions of the same round is still held.
    assert held({**repair, "checkpoint_outcomes": [answered]}, issues, "specification")
    # The pass that writes the answers to the repair's own questions is not.
    assert not held({**later, "checkpoint_outcomes": [answered]}, issues, "specification")
    assert not held(repair, issues, "backlog"), "a repair is of one document"
    assert not held({**repair, "repairing": ""}, issues, "specification"), "no check sent it back"
    assert not held(repair, [], "specification")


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


def test_the_validator_reads_what_the_user_answered() -> None:
    """Run Q8: the user picked "at least 95 of 100 requests" at a question of the review, and the
    validator, which read only the idea, sent the number back as one no source gave. It now reads
    every answer of the run; an answer the run took by itself is no answer of the user."""
    seen: list[str] = []

    class _ReadingValidator(DemoData):
        @staticmethod
        def ValidatorOutput(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            seen.append(user)
            return {"status": "pass", "checks": _CHECKS_PASSED, "issues": []}

    _run(_ReadingValidator())

    assert seen
    assert all("<decisions>" in user for user in seen)
    picked = {
        "node": "ask_spec",
        "option": "",
        "feedback": "What the user decided at the review:\n- What share must be fast? At least 95",
        "automatic": False,
    }
    taken = {**picked, "feedback": "- Taken by itself? Yes", "automatic": True}
    decisions = nodes._user_decisions({"checkpoint_outcomes": [picked, taken, picked]})
    assert decisions == "- What share must be fast? At least 95"


def test_the_review_of_a_validation_rework_has_room_for_six_questions() -> None:
    """Run Q9: eight decisions to ask and room for three, so the rest failed the next
    validation. Only the review of a validation rework has the larger room."""
    asked = [{"key": f"q{n}", "kind": "free_text", "prompt": f"Question {n}?"} for n in range(1, 9)]
    spec = {"prompt": "", "options": [], "questions": [], "agent_questions": True}

    usual = review.checkpoint_review(spec, {"questions": asked})
    rework = review.checkpoint_review(spec, {"questions": asked, "validation_rework": True})

    assert [q["key"] for q in usual["questions"]] == ["q1", "q2", "q3"]
    assert [q["key"] for q in rework["questions"]] == ["q1", "q2", "q3", "q4", "q5", "q6"]


def test_the_questions_of_the_most_severe_issues_go_first() -> None:
    low = _issue("VAL-001", "REQ-001")
    low["content"]["severity"] = "medium"
    issues = [low, _issue("VAL-002", "REQ-002")]
    draft = SimpleNamespace(
        requirements=[],
        review=SimpleNamespace(
            questions=[_question("other"), _question("medium"), _question("high")]
        ),
        answers=[
            _answer("VAL-001", "asked", question="medium"),
            _answer("VAL-002", "asked", question="high"),
        ],
    )

    nodes._check_the_answers(cast("Any", _Notes()), draft, issues)

    assert [q.key for q in draft.review.questions] == ["high", "medium", "other"]


class _AskingEngineer(DemoData):
    """The usual engineer, with a review that asks one question on every pass."""

    def EngineerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        output = dict(DemoData.EngineerOutput(system, user, call_number))
        output["review"] = {
            "prompt": "Please review.",
            "questions": [{"key": f"q{call_number}", "kind": "free_text", "prompt": "Which?"}],
        }
        return output


def test_only_the_review_the_validation_rework_wrote_is_marked() -> None:
    passes: list[bool] = []
    real = nodes._spec_review

    def spy(state: Any, draft: Any, rework: bool) -> dict[str, Any]:
        passes.append(rework)
        return real(state, draft, rework)

    with patch.object(nodes, "_spec_review", spy):
        _sink, final = _run(_AskingEngineer())

    assert passes[0] is False
    assert passes[-1] is True
    assert final["review_briefs"]["checkpoint_spec"]["validation_rework"] is True


class _CoveringBacklog(DemoData):
    """The usual backlog, whose follow-up call writes the missing story, rewrites a story of the
    first answer and adds one that covers nothing missing."""

    def BacklogOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        if "Return only those items, and keep the frame of the backlog" not in user:
            return dict(DemoData.BacklogOutput(system, user, call_number))
        base = dict(DemoData.BacklogOutput(system, "", 1))
        story = base["items"][0]
        return {
            **base,
            "product_goal": "Another goal.",
            "items": [
                {**story, "ref": "US-001", "title": "Rewritten", "derived_from": ["REQ-006"]},
                {**story, "ref": "N1", "title": "Missing", "derived_from": ["REQ-006"]},
                {**story, "ref": "N2", "title": "Covers nothing", "derived_from": ["REQ-001"]},
            ],
        }


def _stories(sink: InMemoryArtifactSink) -> dict[str, dict[str, Any]]:
    return {
        str(item["content"]["title"]): item for item in sink.items if item["kind"] == "backlog_item"
    }


def test_a_requirement_with_no_story_is_asked_for_before_the_validation() -> None:
    """Run Q10: the first backlog call wrote one epic and no story, and the validator spent a
    whole round saying eighteen requirements had none. The node asks once more for them and
    writes only the new items that implement them."""
    sink, final = _run(_CoveringBacklog())

    assert final["status"] == "succeeded"
    first = _issues_of(sink, _validations(sink)[0])
    assert not [i for i in first if str(i["content"]["title"]).startswith("No story implements")]
    stories = _stories(sink)
    assert "Missing" in stories
    assert "Covers nothing" not in stories
    assert "Rewritten" not in stories
    assert stories["Search mentors by skill"]["version"] == 1


def test_a_requirement_still_without_a_story_is_said_and_left_to_the_validator() -> None:
    sink, _final = _run(DemoData())

    first = _issues_of(sink, _validations(sink)[0])
    assert [i for i in first if str(i["content"]["title"]).startswith("No story implements")]
    # Once, in the first pass: the rework replaces that requirement, and a replaced one is not
    # asked for again (run Q11 asked for twelve of them).
    said = [n for n in sink.notes if "also after asking for it again" in str(n.get("text"))]
    assert len(said) == 1


class _FlaggedStory(_CoveringBacklog):
    """A validator that finds one story weak, and a backlog manager that writes it again only
    when asked for it by key, together with a story nobody asked for."""

    @staticmethod
    def ValidatorOutput(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        if "The specification alone" in user or "<iteration>\n1\n</iteration>" not in user:
            return {"status": "pass", "checks": _CHECKS_PASSED, "issues": []}
        return {
            "status": "fail",
            "checks": _CHECKS_PASSED,
            "issues": [
                {
                    "ref": "V1",
                    "title": "The search story is weak",
                    "category": "backlog",
                    "severity": "medium",
                    "description": "Its criteria do not say what a skill is.",
                    "suggestion": "Name the skills.",
                    "flags": ["US-001"],
                }
            ],
        }

    def BacklogOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        if "still as it read" not in user:
            return dict(DemoData.BacklogOutput(system, user, call_number))
        base = dict(DemoData.BacklogOutput(system, "", 1))
        weak, other = base["items"][0], base["items"][1]
        return {
            **base,
            "items": [
                {**weak, "ref": "US-001", "title": "Search by a named skill"},
                {**other, "ref": "US-002", "title": "Not asked for"},
            ],
        }


def test_a_story_a_validation_issue_flags_and_the_rework_leaves_is_asked_for_again() -> None:
    """Run Q11: the rework of the backlog left the flagged story as it was, and the next
    validation reported it again, with no round left."""
    sink, _final = _run(_FlaggedStory())

    stories = _stories(sink)
    assert stories["Search by a named skill"]["key"] == "US-001"
    assert stories["Search by a named skill"]["version"] == 2
    assert "Not asked for" not in stories


def test_a_flagged_item_that_was_written_again_is_not_asked_for() -> None:
    before = [_story("US-001", 1), _story("US-002", 1), _story("US-003", 1)]
    now = [_story("US-001", 2), _story("US-002", 1)]  # US-003 was replaced
    low = _issue("VAL-002", "US-002")
    low["content"]["severity"] = "low"
    blocking = _issue("VAL-001", "US-001", "US-002", "US-003")

    left = nodes._left_as_found([blocking, low], before, now)

    assert {key: [i["key"] for i in found] for key, found in left.items()} == {
        "US-002": ["VAL-001"]
    }


def _story(key: str, version: int) -> Any:
    return {"key": key, "version": version}


def test_the_rework_may_change_what_a_remark_flags() -> None:
    """A remark the rework is told of is one it is held to: its items may be written again."""
    sink = InMemoryArtifactSink()
    report = sink.create_artifact(
        "p1",
        "validation_report",
        title="Validation report",
        content={"iteration": 1, "status": "fail", "checks": []},
    )
    for severity in ("medium", "low"):
        sink.add_item(
            report["artifact_id"],
            "validation_issue",
            {
                "title": severity,
                "category": "specification",
                "severity": severity,
                "description": "Described.",
                "suggestion": None,
                "status": "open",
            },
            ref=severity,
        )

    issues = nodes._issues_of_the_rework(sink, {"validation_report": report})

    assert [issue["content"]["severity"] for issue in issues] == ["medium", "low"]


def test_the_validator_reads_what_the_replaced_requirements_required() -> None:
    """Run Q11: a replacement dropped a behaviour of the idea, and the validator saw only the
    requirement that stood. It reads the replaced ones, with what replaced them."""
    seen: list[str] = []

    class _ReadingValidator(DemoData):
        @staticmethod
        def ValidatorOutput(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            seen.append(user.split("<replaced>", 1)[-1].split("</replaced>", 1)[0])
            return dict(DemoData.ValidatorOutput(system, user, call_number))

    _run(_ReadingValidator())

    # Two checks of the specification and two validations.
    assert len(seen) == 4
    assert seen[0].strip() == "(none)"
    assert '"key": "REQ-004"' in seen[1]
    assert '"replaced_by": "REQ-006"' in seen[1]
    assert '"statement": ' in seen[1]
    assert "C11" in checks.checklist_lines()


class _RewritingEngineer(DemoData):
    """A rework that changes the flagged requirement under its own key, and a validator whose
    reading of the earlier wording is kept."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[str] = []

    def EngineerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        draft = dict(DemoData.EngineerOutput(system, user, call_number))
        if call_number > 1:
            draft["requirements"] = [
                {**draft["requirements"][0], "ref": "REQ-004", "supersedes": []}
            ]
        return draft

    def ValidatorOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.seen.append(user.split("<replaced>", 1)[-1].split("</replaced>", 1)[0].strip())
        return dict(DemoData.ValidatorOutput(system, user, call_number))


def test_the_validator_reads_what_a_rewritten_requirement_said_before() -> None:
    """Run Q12: a rework dropped a condition of a requirement it changed under its own key. The
    next pass reads the earlier wording; a pass after it does not read it again."""
    data = _RewritingEngineer()

    _sink, final = _run(data)

    assert data.seen[0] == "(none)"
    line = json.loads(data.seen[1])
    assert line["key"] == "REQ-004"
    assert line["rewritten"] is True
    assert line["statement"] == (
        "The user interface of the platform shall be simple and fast to use."
    )
    assert final["earlier_wording"] == {}


def test_only_a_change_of_what_is_asked_counts_as_rewritten() -> None:
    kept = _item("REQ-001", "spec_requirement", [], statement="Old words.", rationale="A.")
    before = {"REQ-001": nodes._wording(kept)}
    same = _item("REQ-001", "spec_requirement", [], statement="Old words.", rationale="B.")
    changed = _item("REQ-001", "spec_requirement", [], statement="New words.", rationale="A.")

    assert nodes._rewritten(before, [same]) == {}
    assert nodes._rewritten(before, [changed]) == before
