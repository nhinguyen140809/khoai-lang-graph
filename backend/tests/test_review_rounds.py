"""The review loop ends, and the user's decisions count: a first full review, then checks that
verify what is open and what changed; a point blocks only by the rules of the server; a point is
repaired a limited number of times before the user decides it; and the documents pass when no open
point blocks them.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import decided, ledger, rounds
from support.fake_data import _CHECKS_PASSED, DemoData
from test_api_executor import API, _pending, _resume, _send, _thread, app, client

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

__all__ = ["app", "client"]

_RECHECKED = "A full review"
_VERIFIED = "A verification"


def _block(prompt: str, tag: str) -> str:
    found = re.findall(rf"<{tag}>\n(.*?)\n?</{tag}>", prompt, flags=re.DOTALL)
    return str(found[-1]) if found else ""


def _lines(block: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in re.findall(r"^\{.*\}$", block, re.MULTILINE)]


def _issue(title: str, severity: str, *flags: str, category: str = "specification") -> Any:
    return {
        "title": title,
        "severity": severity,
        "category": category,
        "flags": list(flags),
    }


@dataclass
class _Check:
    """What the validator says in one check: the points it finds, the titles of the earlier ones
    it calls fixed, and its verdict on the requests of the user."""

    found: list[dict[str, Any]] = field(default_factory=list)
    fixed: tuple[str, ...] = ()
    requests: str | None = None


class _Scripted(DemoData):
    """An engineer that writes the same specification on every pass but for what a test changes,
    and a validator that says in each check what the test scripts."""

    def __init__(self) -> None:
        super().__init__()
        self.checks: list[_Check] = []
        self.read: list[str] = []
        self.directives: list[str] = []
        self.last: dict[str, Any] = {}
        # By the number of the engineer's pass: the keys it writes in new words.
        self.change: dict[int, tuple[str, ...]] = {}
        # By pass: what it adds to its answer.
        self.extra: dict[int, dict[str, Any]] = {}
        self.new_requirements: dict[int, int] = {}
        self.request_action = "declined"

    def EngineerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        directive = _block(user, "directive")
        self.directives.append(directive)
        number = len(self.directives)
        draft = dict(DemoData.EngineerOutput(system, user, 1))
        requirements = [dict(entry) for entry in draft["requirements"]]
        if number > 1:
            keys = {
                str(entry["ref"]): f"REQ-{position:03d}"
                for position, entry in enumerate(requirements, start=1)
            }
            for entry in requirements:
                entry["ref"] = keys[str(entry["ref"])]
                entry["depends_on"] = [keys.get(str(k), k) for k in entry.get("depends_on", [])]
        for entry in requirements:
            # Every requirement can be tested, so that the code finds nothing of its own.
            entry["acceptance_criteria"] = entry.get("acceptance_criteria") or ["It is met."]
            if entry.get("type") == "non_functional":
                entry["fit_criterion"] = entry.get("fit_criterion") or "Within 2 seconds."
            changed_in = [
                p for p, named in self.change.items() if p <= number and entry["ref"] in named
            ]
            if changed_in:
                entry["statement"] = f"{entry['statement']} Revised in pass {max(changed_in)}."
        for added in range(self.new_requirements.get(number, 0)):
            requirements.append(
                {
                    **requirements[0],
                    "ref": f"N{added}",
                    "title": f"A further rule {added}",
                    "statement": f"The system shall keep further rule {added}.",
                    "depends_on": [],
                }
            )
        draft["requirements"] = requirements
        draft["resolutions"] = []
        listed = re.findall(r"^\[([A-Z]-[\d-]+)\]", directive, re.MULTILINE)
        draft["requests"] = [
            {"request": key, "action": self.request_action, "items": [], "note": "Not now."}
            for key in listed
        ]
        draft.update(self.extra.get(number, {}))
        return draft

    def ValidatorOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        if "open without describing" in user:
            return self.last
        number = len(self.read)
        self.read.append(user)
        check = self.checks[number] if number < len(self.checks) else _Check()
        earlier = _lines(_block(user, "previous_issues"))
        verdicts = [
            {"issue": str(entry["key"]), "status": "fixed", "note": "It is said now."}
            for entry in earlier
            if str(entry["title"]) in check.fixed
        ]
        if check.requests:
            verdicts += [
                {"issue": str(entry["id"]), "status": check.requests, "note": "Not in it."}
                for entry in _lines(_block(user, "requests"))
            ]
        self.last = {
            "status": "fail" if check.found else "pass",
            "checks": _CHECKS_PASSED,
            "issues": [
                {
                    "ref": f"V{number}-{position}",
                    "title": entry["title"],
                    "category": entry["category"],
                    "severity": entry["severity"],
                    "description": f"{entry['title']}.",
                    "suggestion": "Say it.",
                    "flags": entry["flags"],
                    **{
                        name: entry[name]
                        for name in ("pass_condition", "user_choices", "carries")
                        if name in entry
                    },
                }
                for position, entry in enumerate(check.found)
            ],
            "previous": verdicts,
        }
        return self.last


@pytest.fixture
def model() -> Iterator[_Scripted]:
    data = _Scripted()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


async def _start(client: AsyncClient) -> str:
    thread_id = await _thread(client)
    return str((await _send(client, thread_id, ["checkpoint_spec"]))["run"]["id"])


async def _next(client: AsyncClient, run_id: str) -> dict[str, Any]:
    """The next review the run waits at, past the questions of the engineer left as they are."""
    waiting = await _pending(client, run_id)
    while waiting["node"] == "ask_spec":
        assert (await _resume(client, run_id, waiting)).status_code == 202
        waiting = await _pending(client, run_id)
    return waiting


async def _answer(client: AsyncClient, run_id: str, waiting: dict[str, Any], **body: Any) -> None:
    sent = await _resume(client, run_id, waiting, **body)
    assert sent.status_code == 202, sent.text


async def _run_of(client: AsyncClient, run_id: str) -> dict[str, Any]:
    return dict((await client.get(f"{API}/runs/{run_id}")).json())


async def _notes(client: AsyncClient, run_id: str) -> str:
    steps = (await client.get(f"{API}/runs/{run_id}/steps", params={"limit": 200})).json()
    return "\n".join(str(n["text"]) for step in steps["items"] for n in step.get("notes", []))


def _points(waiting: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(entry["about"]["title"]): entry
        for entry in waiting["questions"]
        if entry.get("about") and entry["about"]["kind"] == "check"
    }


def _pick(waiting: dict[str, Any], choice: str, *titles: str) -> dict[str, Any]:
    found = _points(waiting)
    return {found[title]["key"]: {"choice_keys": [choice]} for title in titles}


def _is_remark(point: dict[str, Any]) -> bool:
    return "does not stop the documents from passing" in point["about"]["description"]


_SPEED = "The speed has no number"
_BOOKING = "The booking time is not said"
_LATE = "A wording could be clearer"


async def test_answered_points_end_although_a_later_check_adds_points_on_old_words(
    client: AsyncClient, model: _Scripted
) -> None:
    """Criterion 1: everything answered, the check only adds medium points on words that did not
    change: the user approves, and the run passes."""
    model.change = {3: ("REQ-001", "REQ-002")}
    model.checks = [
        _Check([_issue(_SPEED, "high", "REQ-001"), _issue(_BOOKING, "high", "REQ-002")]),
        _Check(),  # after the repair the check made by itself
        _Check([_issue(_LATE, "medium", "REQ-003")], fixed=(_SPEED, _BOOKING)),
    ]
    run_id = await _start(client)
    first = await _next(client, run_id)
    passes = len(model.directives)

    await _answer(
        client,
        run_id,
        first,
        option="not_ok",
        answers=_pick(first, "suggested", _SPEED, _BOOKING),
    )
    again = await _next(client, run_id)

    assert len(model.directives) == passes + 1, "a remark sends nothing back to be repaired"
    assert "The check of the specification passed." in again["prompt"]
    assert list(_points(again)) == [_LATE]
    assert _is_remark(_points(again)[_LATE])
    assert _VERIFIED in model.read[-1]
    assert "REQ-001" in _block(model.read[-1], "review")

    await _answer(client, run_id, again, option="ok")
    run = await _run_of(client, run_id)
    assert (run["status"], run["validation_status"]) == ("succeeded", "pass")


async def test_a_serious_point_in_what_changed_blocks(
    client: AsyncClient, model: _Scripted
) -> None:
    """Criterion 2: a repair that contradicts a decision of the user is found where it was made,
    and blocks until it is fixed or the user decides."""
    contradiction = "The new words go against your decision"
    model.change = {3: ("REQ-001",)}
    model.checks = [
        _Check([_issue(_SPEED, "high", "REQ-001")]),
        _Check(),
        _Check([_issue(contradiction, "high", "REQ-001")], fixed=(_SPEED,)),
    ]
    run_id = await _start(client)
    first = await _next(client, run_id)
    passes = len(model.directives)

    await _answer(client, run_id, first, option="not_ok", answers=_pick(first, "suggested", _SPEED))
    again = await _next(client, run_id)

    assert contradiction in model.directives[passes + 1], "it goes back to be repaired"
    assert "left 1 point(s) open" in again["prompt"]
    assert not _is_remark(_points(again)[contradiction])


async def test_a_point_repaired_twice_is_the_users_to_accept(
    client: AsyncClient, model: _Scripted
) -> None:
    """Criterion 3: two repairs leave the point open; no third one runs by itself, the user is
    offered to accept it, and accepting it lets the run pass."""
    model.change = {2: ("REQ-001",), 3: ("REQ-001",)}
    model.checks = [_Check([_issue(_SPEED, "high", "REQ-001")])]
    run_id = await _start(client)
    first = await _next(client, run_id)  # one repair has run by itself
    passes = len(model.directives)
    offered = _points(first)[_SPEED]["choices"][-1]
    assert offered["label"] == "Not a problem, close it"

    await _answer(client, run_id, first, option="not_ok", answers=_pick(first, "suggested", _SPEED))
    second = await _next(client, run_id)

    assert len(model.directives) == passes + 1, "no further repair by itself"
    point = _points(second)[_SPEED]
    assert point["choices"][-1]["label"] == "Accept it as it is"
    assert "Repaired 2 times" in point["about"]["description"]

    await _answer(client, run_id, second, option="ok", answers=_pick(second, "dismiss", _SPEED))
    run = await _run_of(client, run_id)
    assert (run["status"], run["validation_status"]) == ("succeeded", "pass")


async def test_the_user_may_still_ask_for_another_repair(
    client: AsyncClient, model: _Scripted
) -> None:
    model.change = {2: ("REQ-001",), 3: ("REQ-001",), 4: ("REQ-001",)}
    model.checks = [_Check([_issue(_SPEED, "high", "REQ-001")])]
    run_id = await _start(client)
    first = await _next(client, run_id)
    await _answer(client, run_id, first, option="not_ok", answers=_pick(first, "suggested", _SPEED))
    second = await _next(client, run_id)
    passes = len(model.directives)

    await _answer(
        client, run_id, second, option="not_ok", answers=_pick(second, "suggested", _SPEED)
    )
    await _next(client, run_id)

    assert _SPEED in model.directives[passes], "the point the user chose is repaired again"


async def test_closing_every_point_of_the_final_check_passes_the_documents(
    client: AsyncClient, model: _Scripted
) -> None:
    """Criterion 4: with every point closed the report passes; nothing else is checked again."""
    gap = "The backlog misses an order"
    model.checks = [_Check(), _Check([_issue(gap, "high", "REQ-001")])]
    run_id = await _start(client)
    first = await _next(client, run_id)
    await _answer(client, run_id, first, option="ok")
    asked = await _next(client, run_id)
    assert asked["node"] == "ask_open_issues"
    checked = len(model.read)

    every = {entry["key"]: {"choice_keys": ["dismiss"]} for entry in _points(asked).values()}
    await _answer(client, run_id, asked, answers=every)

    run = await _run_of(client, run_id)
    assert (run["status"], run["validation_status"]) == ("succeeded", "pass")
    assert len(model.read) == checked


async def test_a_point_left_empty_at_the_final_check_still_fails_the_documents(
    client: AsyncClient, model: _Scripted
) -> None:
    gap = "The backlog misses an order"
    model.checks = [_Check(), _Check([_issue(gap, "high", "REQ-001")])]
    run_id = await _start(client)
    await _answer(client, run_id, await _next(client, run_id), option="ok")
    asked = await _next(client, run_id)

    await _answer(client, run_id, asked)

    run = await _run_of(client, run_id)
    assert (run["status"], run["validation_status"]) == ("succeeded", "fail")


async def test_the_final_check_does_not_open_the_approved_specification_for_a_lesser_point(
    client: AsyncClient, model: _Scripted
) -> None:
    model.checks = [_Check(), _Check([_issue(_LATE, "medium", "REQ-001")])]
    run_id = await _start(client)

    await _answer(client, run_id, await _next(client, run_id), option="ok")

    run = await _run_of(client, run_id)
    assert (run["status"], run["validation_status"]) == ("succeeded", "pass")
    assert "report a new problem of it only when" in _block(model.read[-1], "review")


async def test_an_approval_accepts_the_lesser_points_left_open(
    client: AsyncClient, model: _Scripted
) -> None:
    """The user saw the point and approved: the final check neither asks nor fails over it."""
    model.checks = [
        _Check([_issue(_LATE, "medium", "REQ-001")]),
        _Check(),
    ]
    run_id = await _start(client)

    await _answer(client, run_id, await _next(client, run_id), option="ok")

    run = await _run_of(client, run_id)
    assert (run["status"], run["validation_status"]) == ("succeeded", "pass")


async def test_a_request_of_the_user_that_is_not_done_is_a_point_they_decide(
    client: AsyncClient, model: _Scripted
) -> None:
    """A change the user asks for in their own words is verified; the step declines it, so it is
    listed, no repair takes it by itself, and the user accepts it or asks again."""
    asks = "Add a dark mode."
    run_id = await _start(client)
    first = await _next(client, run_id)
    passes = len(model.directives)

    await _answer(client, run_id, first, option="not_ok", feedback=asks)
    again = await _next(client, run_id)

    assert len(model.directives) == passes + 1, "whether to insist is the user's to say"
    title = f"Not done yet: {asks}"
    point = _points(again)[title]
    assert asks in point["about"]["description"]
    assert "Not now." in point["about"]["description"]
    assert "left 1 point(s) open" in again["prompt"]

    await _answer(client, run_id, again, option="ok", answers=_pick(again, "dismiss", title))

    run = await _run_of(client, run_id)
    assert (run["status"], run["validation_status"]) == ("succeeded", "pass")


async def test_a_request_that_the_check_finds_done_is_no_point(
    client: AsyncClient, model: _Scripted
) -> None:
    model.checks = [_Check(), _Check(requests="fixed")]
    run_id = await _start(client)
    first = await _next(client, run_id)

    await _answer(client, run_id, first, option="not_ok", feedback="Add a dark mode.")
    again = await _next(client, run_id)

    assert _points(again) == {}
    assert "Add a dark mode." in _block(model.read[-1], "requests")


async def test_a_repair_writes_what_goes_with_a_point_and_nothing_else(
    client: AsyncClient, model: _Scripted
) -> None:
    """Another requirement that uses the same term is changed when the answer to the point names
    it; a change that nothing names is not written."""
    model.change = {3: ("REQ-001", "REQ-002", "REQ-003")}
    model.checks = [_Check([_issue(_SPEED, "high", "REQ-001")]), _Check()]
    run_id = await _start(client)
    first = await _next(client, run_id)
    key = _points(first)[_SPEED]["about"]["key"]
    model.extra = {
        3: {
            "answers": [
                {
                    "issue": key.replace("VAL-", "VAL-"),
                    "action": "changed",
                    "items": ["REQ-001", "REQ-002"],
                    "note": "Both use the term.",
                }
            ]
        }
    }

    await _answer(client, run_id, first, option="not_ok", answers=_pick(first, "suggested", _SPEED))
    await _next(client, run_id)

    assert "changed REQ-003, which no issue flags" in await _notes(client, run_id)
    assert "changed REQ-002" not in await _notes(client, run_id)


async def test_a_rework_asks_nothing_about_a_new_subject(
    client: AsyncClient, model: _Scripted
) -> None:
    question = {
        "key": "colour",
        "kind": "single_select",
        "prompt": "Which colour should the buttons have?",
        "choices": [{"key": "red", "label": "Red"}, {"key": "blue", "label": "Blue"}],
        "default_choice_keys": ["red"],
    }
    model.checks = [_Check([_issue(_SPEED, "high", "REQ-001")])]
    model.extra = {2: {"review": {"prompt": "Look.", "options": [], "questions": [question]}}}

    run_id = await _start(client)
    review = await _next(client, run_id)

    assert "is about no point that is open" in await _notes(client, run_id)
    assert not any(entry["key"] == "colour" for entry in review["questions"])
    # The user reads that it was not asked, so that they can raise it themselves.
    assert question["prompt"] in review["prompt"]
    assert "ask for changes and write your answer" in review["prompt"]


@pytest.mark.parametrize(("built_on", "kept"), [(["REQ-001"], True), ([], False)])
async def test_a_requirement_is_not_replaced_by_one_that_depends_on_it(
    client: AsyncClient, model: _Scripted, built_on: list[str], kept: bool
) -> None:
    """A real run added a narrow rule as the replacement of the rule it depended on, and the
    older rule and what the user had typed into it were gone."""

    def engineer(system: str, user: str, call_number: int) -> dict[str, Any]:
        draft = _Scripted.EngineerOutput(model, system, user, call_number)
        if len(model.directives) > 1:
            added = {
                **draft["requirements"][0],
                "ref": "N0",
                "title": "A narrower rule",
                "statement": "The system shall also do this.",
                "supersedes": ["REQ-001"],
                "depends_on": built_on,
            }
            draft["requirements"] = [added, *draft["requirements"][1:]]
        return draft

    model.EngineerOutput = engineer  # type: ignore[method-assign]
    run_id = await _start(client)
    first = await _next(client, run_id)

    await _answer(client, run_id, first, option="not_ok", feedback="Add the narrower rule.")
    await _next(client, run_id)

    project = (await _run_of(client, run_id))["project_id"]
    listed = (await client.get(f"{API}/projects/{project}/artifacts")).json()["items"]
    spec = next(a for a in listed if a["kind"] == "requirement_specification")
    items = (await client.get(f"{API}/artifacts/{spec['id']}/items")).json()["items"]
    older = next(item for item in items if item["key"] == "REQ-001")
    assert (older["review_status"] != "superseded") is kept
    assert any(item["content"]["title"] == "A narrower rule" for item in items)
    assert ("both replaced it and made the new item depend" in await _notes(client, run_id)) is kept


async def test_a_big_rework_offers_a_full_review_again(
    client: AsyncClient, model: _Scripted
) -> None:
    model.new_requirements = {2: 6}
    run_id = await _start(client)
    first = await _next(client, run_id)
    await _answer(client, run_id, first, option="not_ok", feedback="Add six rules.")

    asked = await _pending(client, run_id)

    assert asked["node"] == "ask_spec"
    recheck = next(entry for entry in asked["questions"] if entry["key"] == "full_recheck")
    assert recheck["default_answer"]["choice_keys"] == ["no"]
    passes = len(model.directives)
    await _answer(client, run_id, asked, answers={"full_recheck": {"choice_keys": ["yes"]}})
    await _next(client, run_id)
    assert len(model.directives) == passes, "the answer asks no step for work"
    assert _RECHECKED in _block(model.read[-1], "review")


async def test_a_short_answer_the_user_typed_settles_the_issue(
    client: AsyncClient, model: _Scripted
) -> None:
    """Criterion 5: "1 month" is recorded as theirs, however short, and not asked again."""
    model.extra = {
        2: {
            "resolutions": [
                {
                    "ambiguity": "AMB-001",
                    "resolution": "The user decided it is one month.",
                    "user_words": "1 month",
                }
            ]
        }
    }
    run_id = await _start(client)
    first = await _next(client, run_id)
    about = next(
        entry
        for entry in first["questions"]
        if entry.get("about") and entry["about"]["key"] == "AMB-001"
    )

    typed = {about["key"]: {"choice_keys": ["other"], "text": "1 month"}}
    await _answer(client, run_id, first, option="not_ok", answers=typed)
    again = await _next(client, run_id)

    asked_about = [entry["about"]["key"] for entry in again["questions"] if entry.get("about")]
    assert "AMB-001" not in asked_about
    project = (await _run_of(client, run_id))["project_id"]
    listed = (await client.get(f"{API}/projects/{project}/artifacts")).json()["items"]
    analysis = next(a for a in listed if a["kind"] == "requirements_analysis")
    items = (await client.get(f"{API}/artifacts/{analysis['id']}/items")).json()["items"]
    content = next(item for item in items if item["key"] == "AMB-001")["content"]
    assert content["status"] == "resolved"
    assert 'You said: "1 month"' in content["resolution"]


@pytest.mark.parametrize(
    ("quote", "typed", "kept"),
    [
        ("1 month", ["1 month"], True),
        ("1 Month.", ["1 month"], True),
        ("no", ["No"], True),
        ("1 month", ["Keep it for 1 month at most"], False),
        ("month", ["1 month"], False),
        ("", ["1 month"], False),
    ],
)
def test_a_short_quote_counts_only_as_the_whole_of_what_was_typed(
    quote: str, typed: list[str], kept: bool
) -> None:
    assert bool(decided.quoted(quote, typed, typed)) is kept


_FIRST = rounds.Look(final=False, full_spec=True, full_backlog=False)
_LATER = rounds.Look(
    final=False, full_spec=False, full_backlog=False, changed=frozenset({"REQ-001"})
)
_FINAL = rounds.Look(final=True, full_spec=False, full_backlog=True)
_ON_CHANGE = frozenset({"REQ-001"})
_ON_OLD = frozenset({"REQ-002"})


@pytest.mark.parametrize(
    ("point", "look", "blocking"),
    [
        (rounds.Point("medium", flags=_ON_OLD), _FIRST, True),
        (rounds.Point("low", flags=_ON_OLD), _FIRST, False),
        (rounds.Point("high", flags=_ON_CHANGE), _LATER, True),
        (rounds.Point("medium", flags=_ON_CHANGE), _LATER, False),
        (rounds.Point("high", flags=_ON_OLD), _LATER, False),
        (rounds.Point("high"), _LATER, False),
        # Carried: what blocked stays; a remark blocks once a change made it serious.
        (rounds.Point("medium", flags=_ON_OLD, blocked=True), _LATER, True),
        (rounds.Point("medium", flags=_ON_CHANGE, blocked=False), _LATER, False),
        (rounds.Point("high", flags=_ON_CHANGE, blocked=False), _LATER, True),
        # Facts of the code block wherever they are, and an accepted point does not.
        (rounds.Point("high", flags=_ON_OLD, certain=True), _LATER, True),
        (rounds.Point("medium", flags=_ON_OLD, blocked=True, accepted=True), _FINAL, False),
        # The check of the finished documents: the backlog in full, the specification only for a
        # serious point.
        (rounds.Point("medium", backlog=True), _FINAL, True),
        (rounds.Point("medium", flags=_ON_OLD), _FINAL, False),
        (rounds.Point("high", flags=_ON_OLD), _FINAL, True),
    ],
)
def test_which_points_block(point: rounds.Point, look: rounds.Look, blocking: bool) -> None:
    assert rounds.blocks(point, look) is blocking


def test_something_taken_out_can_block_with_no_item_to_name() -> None:
    look = rounds.Look(final=False, full_spec=False, full_backlog=False, unplaced=True)

    assert rounds.blocks(rounds.Point("high"), look)
    assert not rounds.blocks(rounds.Point("medium"), look)


def test_a_rework_is_big_by_its_share_and_its_number() -> None:
    assert not rounds.is_big(4, 10)
    assert rounds.is_big(5, 10)
    assert not rounds.is_big(5, 50)
    assert rounds.is_big(10, 50)


@pytest.mark.parametrize(
    ("handled", "status", "listed"),
    [
        (None, None, True),
        (None, "fixed", False),
        ("declined", None, True),
        ("declined", "fixed", False),
        ("for_backlog", None, True),
        ("applied", None, False),
        ("applied", "still_open", True),
        ("already_met", None, False),
    ],
)
def test_which_requests_are_not_done(handled: str | None, status: str | None, listed: bool) -> None:
    request = ledger.Request("R-1", "Add a dark mode.", ("R-1",), own=True)
    answers = {} if handled is None else {"R-1": {"action": handled, "note": "A note."}}
    verdicts = (
        {} if status is None else {"R-1": type("Verdict", (), {"status": status, "note": "Why."})()}
    )

    found = rounds.requests_not_done([request], answers, verdicts, "en")

    assert bool(found) is listed


@pytest.mark.parametrize("second", ["REQ-001", "N1"], ids=["the key twice", "its title again"])
async def test_an_answer_that_writes_one_requirement_twice_does_not_fail_the_run(
    client: AsyncClient, model: _Scripted, second: str
) -> None:
    """A run failed with "REQ-003 is at version 4, not 3": an answer wrote a requirement under its
    key and once more, under the same key or under its title."""

    def twice(system: str, user: str, call_number: int) -> dict[str, Any]:
        draft = _Scripted.EngineerOutput(model, system, user, call_number)
        if len(model.directives) > 1:
            first = draft["requirements"][0]
            draft["requirements"] = [
                {**first, "statement": "The system shall do it this way."},
                *draft["requirements"][1:],
                {**first, "ref": second, "statement": "The system shall do it that way."},
            ]
        return draft

    model.EngineerOutput = twice  # type: ignore[method-assign]
    run_id = await _start(client)
    first = await _next(client, run_id)

    await _answer(client, run_id, first, option="not_ok", feedback="Say how it is done.")
    await _next(client, run_id)

    assert (await _run_of(client, run_id))["status"] == "interrupted"


async def test_the_history_says_which_words_of_the_user_changed_a_requirement(
    client: AsyncClient, model: _Scripted
) -> None:
    """An answer that a step carried out is kept with the version it led to, of the items the
    answer names and the step did change; an item it only names is not given one."""
    asks = "Say how the speed is measured."
    model.change = {2: ("REQ-001",)}
    model.checks = [_Check(), _Check(requests="fixed")]

    def engineer(system: str, user: str, call_number: int) -> dict[str, Any]:
        draft = _Scripted.EngineerOutput(model, system, user, call_number)
        for entry in draft["requests"]:
            entry.update(action="applied", items=["REQ-001", "REQ-002"], note="Done.")
        return draft

    model.EngineerOutput = engineer  # type: ignore[method-assign]
    run_id = await _start(client)
    first = await _next(client, run_id)

    await _answer(client, run_id, first, option="not_ok", feedback=asks)
    await _next(client, run_id)

    project = (await _run_of(client, run_id))["project_id"]
    listed = (await client.get(f"{API}/projects/{project}/artifacts")).json()["items"]
    spec = next(a for a in listed if a["kind"] == "requirement_specification")
    items = (await client.get(f"{API}/artifacts/{spec['id']}/items")).json()["items"]
    ids = {item["key"]: item["id"] for item in items}

    async def history(path: str) -> list[dict[str, Any]]:
        return list((await client.get(f"{API}/{path}/revisions")).json()["items"])

    changed = await history(f"items/{ids['REQ-001']}")
    assert [answer["words"] for answer in changed[0]["answers"]] == [asks]
    assert changed[0]["answers"][0]["items"] == ["REQ-001"]
    assert changed[0]["answers"][0]["run_id"] == run_id
    assert all(entry["answers"] == [] for entry in changed[1:])
    assert all(entry["answers"] == [] for entry in await history(f"items/{ids['REQ-002']}"))

    of_document = [
        (entry["version"], answer["items"])
        for entry in await history(f"artifacts/{spec['id']}")
        for answer in entry["answers"]
    ]
    assert [items for _version, items in of_document] == [["REQ-001"]]
