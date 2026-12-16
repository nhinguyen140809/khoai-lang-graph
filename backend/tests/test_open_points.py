"""The open points of a review, answered one by one: how they are asked, how the answers read to
the agents, and which step takes them up after the last check."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from khoailanggraph.agents.requirements_engineering import ledger, nodes, points, review
from khoailanggraph.agents.requirements_engineering.outputs import (
    PreviousIssueVerdict,
    ValidationIssueDraft,
)
from khoailanggraph.features.runs import executor, resume

_SUGGESTION = "Say that the app asks the four inputs the first time only, and reuses them " * 4


def _issue(key: str, severity: str, category: str, suggestion: str | None) -> dict[str, Any]:
    return {
        "key": key,
        "content": {
            "title": f"Issue {key}",
            "category": category,
            "severity": severity,
            "description": "Two requirements disagree.",
            "suggestion": suggestion,
            "status": "open",
        },
        "links": [
            {"link_type": "flags", "targets": ["REQ-001", "REQ-002"]},
            {"link_type": "supersedes", "targets": ["VAL-000"]},
        ],
    }


def test_each_issue_is_a_question_the_most_severe_first() -> None:
    found = points.report_points(
        [
            _issue("VAL-002", "medium", "specification", None),
            _issue("VAL-001", "high", "specification", "Pick one."),
        ],
        "en",
    )

    assert [entry["about"]["key"] for entry in found] == ["VAL-001", "VAL-002"]
    assert [[choice["key"] for choice in entry["choices"]] for entry in found] == [
        ["suggested", "other", "dismiss"],
        ["other", "dismiss"],
    ]
    assert found[0]["about"]["items"] == ["REQ-001", "REQ-002"], "not what it replaces"
    assert all(entry["default_answer"] is None and not entry["required"] for entry in found)


def test_following_a_suggestion_sends_all_of_it_with_where_it_is() -> None:
    (question,) = points.report_points(
        [_issue("VAL-001", "high", "specification", _SUGGESTION)], "en"
    )

    said = review.describe_answers([question], {question["key"]: {"choice_keys": ["suggested"]}})

    assert _SUGGESTION.strip() in said, "never cut, whatever the choice shows"
    assert said.endswith("(point VAL-001, in REQ-001, REQ-002)")


def test_a_point_left_empty_says_nothing() -> None:
    (question,) = points.report_points([_issue("VAL-001", "high", "specification", "x")], "vi")
    nothing: dict[str, Any] = {"choice_keys": [], "text": "  ", "number": None}
    empty = {question["key"]: nothing}

    assert points.changes([question], empty) == []
    assert review.describe_answers([question], empty) == ""
    assert question["choices"][0]["label"] == "Làm theo gợi ý"


def test_an_option_takes_notes_for_its_feedback_and_an_approval_takes_none() -> None:
    options = [
        {"key": "ok", "approves": True, "requires_feedback": False},
        {"key": "not_ok", "approves": False, "requires_feedback": True},
    ]

    assert resume.option_problems(options, "not_ok", None, noted=1) == []
    assert resume.option_problems(options, "not_ok", None)[0]["field"] == "feedback"
    assert resume.option_problems(options, "ok", None) == []
    assert resume.option_problems(options, "ok", None, noted=2)[0]["field"] == "option"


def _after_the_check(answers: dict[str, Any]) -> dict[str, Any]:
    asked = [
        *points.report_points(
            [
                _issue("VAL-001", "high", "specification", None),
                _issue("VAL-002", "high", "backlog", None),
            ],
            "en",
        ),
        points.other_changes("en"),
    ]
    outcome: Any = {"node": "ask_open_issues", "option": "", "feedback": "", "automatic": False}
    executor._keep_the_points(outcome, asked, answers, "")
    return dict(outcome)


def test_after_the_last_check_the_answers_name_the_step_that_fixes_them() -> None:
    words = {"text": "Change it."}

    assert _after_the_check({})["revise"] == ""
    assert _after_the_check({"open_val_002": words})["revise"] == "backlog_manager"
    assert _after_the_check({"open_val_001": words})["revise"] == "requirement_engineer"
    both = _after_the_check({"open_val_001": words, "open_val_002": words})
    assert both["revise"] == "requirement_engineer"
    assert both["points"] == ["VAL-001", "VAL-002"]
    general = _after_the_check({"open_val_002": words, "other_changes": words})
    assert general["revise"] == "requirement_engineer", "general words may touch anything"


def test_a_decision_the_check_waits_for_offers_its_answers_and_no_suggestion() -> None:
    (question,) = points.report_points(
        [_issue("VAL-001", "high", "specification", "Ask the user how many ratings are needed.")],
        "en",
        {"VAL-001": ["One rating is enough", "Three ratings are needed"]},
    )

    assert [choice["key"] for choice in question["choices"]] == [
        "choice_1",
        "choice_2",
        "other",
        "dismiss",
    ]
    said = review.describe_answers([question], {question["key"]: {"choice_keys": ["choice_2"]}})
    assert "My decision: Three ratings are needed" in said


def test_saying_a_point_is_none_asks_for_no_change() -> None:
    (question,) = points.report_points([_issue("VAL-001", "high", "specification", "x")], "en")
    answers = {question["key"]: {"choice_keys": ["dismiss"]}}
    outcome: Any = {"node": "ask_open_issues", "option": "", "feedback": "", "automatic": False}

    executor._keep_the_points(outcome, [question], answers, "")

    assert points.changes([question], answers) == []
    assert points.kept([question], answers) == [question]
    assert outcome["revise"] == "", "nothing to fix, so the run ends"
    assert "points" not in outcome
    said = review.describe_answers([question], answers).splitlines()[1]
    assert outcome["no_change"] == [said]
    asked = {**outcome, "feedback": f"{review.ANSWERS_HEADING}\n{said}", "node": "checkpoint_spec"}
    assert ledger.requests_of([asked], []) == [], "no step is asked to work on it"


def test_a_point_left_empty_is_held_back_only_when_the_user_did_not_speak_for_all() -> None:
    asked = points.report_points(
        [
            _issue("VAL-001", "high", "specification", None),
            _issue("VAL-002", "medium", "specification", None),
        ],
        "en",
    )
    first = {"open_val_001": {"choice_keys": ["other"], "text": "Change it."}}

    def entry(key: str) -> dict[str, Any]:
        return {"title": f"Issue {key}", "items": ["REQ-001", "REQ-002"]}

    held = {"VAL-002": entry("VAL-002")}
    assert points.left_after({}, asked, first, approved=False, general=True) == held
    assert points.left_after({}, asked, {}, approved=True, general=False) == {
        "VAL-001": entry("VAL-001"),
        **held,
    }
    assert points.left_after({}, asked, {}, approved=False, general=True) == {}
    answered = {"open_val_002": {"choice_keys": ["other"], "text": "Now this one."}}
    after = points.left_after(held, asked, answered, approved=False, general=False)
    assert "VAL-002" not in after, "what they answer is no longer left"


def test_an_assumption_is_kept_or_corrected() -> None:
    items = [
        {
            "kind": "assumption",
            "key": key,
            "content": {
                "title": "Taste is learned from saves",
                "statement": "The app learns taste from saved dishes.",
                "validation_status": status,
            },
            "links": [],
        }
        for key, status in (("ASM-001", "unverified"), ("ASM-002", "confirmed"))
    ]

    (question,) = points.assumption_points(items, "en")

    assert question["about"]["key"] == "ASM-001", "a confirmed one is not asked again"
    assert question["about"]["description"] == "The app learns taste from saved dishes."
    assert points.changes([question], {question["key"]: {"choice_keys": ["keep"]}}) == []
    wrong = {question["key"]: {"choice_keys": ["other"], "text": "It asks the diner."}}
    assert points.changes([question], wrong) == [question]


def test_a_long_text_is_cut_after_a_sentence_never_inside_a_word() -> None:
    sentence = "I made six interviewees for the food discovery app. "
    long = sentence * 20

    cut = review._text(long, review.PROMPT_LENGTH)
    one = review._text("unbroken words " * 80, 100)

    assert len(cut) <= review.PROMPT_LENGTH
    assert cut.endswith("app.")
    assert one.endswith("…")
    assert one.removesuffix("…").split()[-1] in {"unbroken", "words"}


def _check_item(key: str, description: str) -> dict[str, Any]:
    return {"key": key, "content": {"title": f"Issue {key}", "description": description}}


def _verdicts(status: str, quote: str | None) -> list[Any]:
    return [PreviousIssueVerdict(issue="VAL-001", status=status, note="n", quote=quote)]


def test_an_issue_whose_items_changed_has_to_be_described_again() -> None:
    previous: Any = [_check_item("VAL-001", "The number of ratings is not chosen.")]
    changed = {"VAL-001": ["REQ-001"]}
    texts = ["The app learns taste once a diner has rated one dish."]

    def repeated(status: str, description: str | None, quote: str | None) -> list[str]:
        issues = []
        if description is not None:
            issues.append(
                ValidationIssueDraft(
                    ref="V1",
                    title="Issue VAL-001",
                    category="specification",
                    severity="high",
                    description=description,
                    suggestion=None,
                    flags=[],
                    carries="VAL-001",
                )
            )
        draft: Any = SimpleNamespace(issues=issues, previous=_verdicts(status, quote))
        return nodes._repeated(draft, previous, changed, texts)

    quote = "rated one dish"
    assert repeated("fixed", None, None) == []
    assert repeated("still_open", None, quote) == ["VAL-001"], "kept without a description"
    assert repeated("still_open", "The number of ratings is not chosen.", quote) == ["VAL-001"]
    assert repeated("still_open", "One rating may be too few.", "no such words here") == ["VAL-001"]
    assert repeated("still_open", "One rating may be too few.", quote) == []


def test_a_point_the_user_left_is_known_by_its_title_only_about_the_same_items() -> None:
    kept = {"VAL-001": {"title": "The time is not said", "items": ["REQ-001"]}}

    def known(key: str, title: str, items: list[str]) -> bool:
        return points.is_held(kept, key, title, items)

    assert known("VAL-001", "Other words", ["REQ-009"]), "by its key"
    assert known("VAL-007", "the time is not said", ["REQ-001", "REQ-002"])
    assert known("VAL-007", "The time is not said", []), "no item to tell them apart"
    assert not known("VAL-007", "The time is not said", ["REQ-002"]), "another problem"
    assert not known("VAL-007", "Another title", ["REQ-001"])
