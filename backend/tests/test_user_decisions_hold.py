"""What stands on a decision of the user stays, a removal they ask for happens, and a pass is
said to have done only what it did (test runs of 2026-12-01)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import (
    decided,
    hand,
    ledger,
    nodes,
    points,
    review,
    scale,
)
from khoailanggraph.features.runs import executor
from support.fake_data import DemoData
from test_api_executor import API, _pending, _resume, _send, _thread, app, client

if TYPE_CHECKING:
    from httpx import AsyncClient

__all__ = ["app", "client"]


def _item(key: str, statement: str, **more: Any) -> Any:
    return {
        "key": key,
        "kind": "assumption",
        "review_status": "draft",
        "content": {"title": f"Title {key}", "statement": statement},
        "links": [],
        **more,
    }


def _draft(ref: str, statement: str, title: str = "Another", *supersedes: str) -> Any:
    return SimpleNamespace(ref=ref, statement=statement, title=title, supersedes=[*supersedes])


_CONFIRMED = {
    "content": {
        "title": "Title ASM-002",
        "statement": "Staff use one tablet.",
        "validation_status": "confirmed",
    }
}


_CONFIRMED_AS_STATED = {
    "content": {
        "title": "Reminders",
        "statement": "Reminders go by text message.",
        "validation_status": "confirmed",
    }
}


@pytest.mark.parametrize(
    "more",
    [{"by_user": "edited"}, {"from_answer": True}],
    ids=["they edited it", "written from their words"],
)
def test_an_item_the_user_decided_is_not_replaced_unasked(more: dict[str, Any]) -> None:
    held = _item("AR-002", "Staff use one tablet.", kind="analyzed_requirement", **more)
    other = _draft("N1", "Orders are printed.", "Printing", "AR-002")

    kept, told = hand.keep_decided([other], [held], set())

    assert kept == [other], "the new item is written beside it"
    assert other.supersedes == []
    assert "AR-002" in told[0]


@pytest.mark.parametrize(
    "more",
    [{"by_user": "edited"}, {"from_answer": True}, _CONFIRMED],
    ids=["they edited it", "written from their words", "they confirmed it"],
)
@pytest.mark.parametrize(
    "draft",
    [
        ("N1", "Staff use one shared tablet.", "A tablet", "ASM-002"),
        ("N1", "Staff use one tablet.", "A tablet", "ASM-002"),
        ("N1", "Staff use one tablet.", "A tablet"),
    ],
    ids=["a word more in its place", "the same words in its place", "the same words beside it"],
)
def test_a_decided_assumption_is_not_put_to_the_user_again(
    more: dict[str, Any], draft: tuple[str, ...]
) -> None:
    """A real run wrote a confirmed assumption again with a word more, and asked it again."""
    held = _item("ASM-002", "Staff use one tablet.", **more)
    again = _draft(*draft)

    kept, told = hand.keep_decided([again], [held], set())

    assert kept == []
    assert "ASM-002" in told[0]
    assert hand.keep_decided([again], [held], {"ASM-002"})[0] == [again], "asked for by the user"


def test_another_assumption_is_written() -> None:
    held = _item("ASM-002", "Staff use one tablet.", **_CONFIRMED)
    other = _draft("N1", "Orders are printed.", "Printing")

    assert hand.keep_decided([other], [held], set()) == ([other], [])


def test_an_item_the_user_decided_is_not_rewritten_unasked() -> None:
    held = _item("AR-001", "An order takes 7 taps.", from_answer=True)
    same_key = _draft("AR-001", "An order takes 9 taps.")
    same_name = _draft("N1", "An order is quick.", "title AR-001", "AR-001")

    for draft in (same_key, same_name):
        kept, told = hand.keep_decided([draft], [held], set())

        assert kept == []
        assert "was not written" in told[0]


def test_a_request_about_the_item_lets_a_pass_change_it() -> None:
    held = _item("AR-001", "An order takes 7 taps.", from_answer=True)
    draft = _draft("N1", "An order takes 9 taps.", "Taps", "AR-001")

    kept, told = hand.keep_decided([draft], [held], {"AR-001"})

    assert (kept, told, draft.supersedes) == ([draft], [], ["AR-001"])


def test_a_story_the_user_decided_is_held_by_its_sentence_and_criteria() -> None:
    story = {"title": "Order", "as_a": "waiter", "i_want": "to order", "so_that": None}
    held = _item("US-001", "", kind="user_story", from_answer=True)
    held["content"] = {**story, "acceptance_criteria": [{"then": "7 taps"}]}
    same = SimpleNamespace(ref="US-001", supersedes=[], **held["content"])
    other = SimpleNamespace(ref="US-001", supersedes=[], **held["content"])
    other.acceptance_criteria = [{"then": "9 taps"}]

    assert hand.keep_decided([same], [held], set())[0] == [same]
    assert hand.keep_decided([other], [held], set())[0] == []


def test_the_same_words_again_are_no_change() -> None:
    held = _item("AR-001", "An order takes 7 taps.", from_answer=True)
    draft = _draft("AR-001", "An order takes 7 taps.")

    assert hand.keep_decided([draft], [held], set()) == ([draft], [])


@pytest.mark.parametrize(
    "item",
    [
        _item("ASM-001", "x"),
        _item("ASM-001", "x", content={"statement": "x", "validation_status": "invalidated"}),
        _item("AMB-001", "x", kind="ambiguity_issue", from_answer=True),
    ],
    ids=["nobody decided it", "they said it is wrong", "an issue is a question"],
)
def test_what_nobody_decided_may_change(item: dict[str, Any]) -> None:
    assert not hand.stands_on_the_user(item)


def _answer(action: str, *items: str) -> Any:
    return SimpleNamespace(
        request="A-1", action=action, items=list(items), frame=False, note="Done."
    )


_POINT = ledger.Request("A-1", "Seven taps (point VAL-004, in REQ-001)")
_WORDS = ledger.Request("A-1", "Add a dark mode.", own=True)


def test_an_answer_to_a_point_reaches_the_point_and_its_items_only() -> None:
    answers = [_answer("applied", "REQ-001", "REQ-009")]

    assert ledger.reached(answers, [_POINT]) == {"VAL-004", "REQ-001"}
    assert ledger.reached(answers, [_WORDS]) == {"REQ-001", "REQ-009"}
    assert ledger.reached([_answer("declined", "REQ-001")], [_POINT]) == set()


@pytest.mark.parametrize(
    ("changed", "applied"),
    [
        ({"REQ-001"}, True),
        ({"REQ-050"}, True),
        ({"REQ-009"}, False),
    ],
    ids=["the item of the point", "a new item", "an older item the point is not about"],
)
def test_an_answer_to_a_point_is_applied_only_when_the_point_was_worked_on(
    changed: set[str], applied: bool
) -> None:
    settled, notes = ledger.judge(
        [_answer("applied", "REQ-001", "REQ-009", "REQ-050")],
        [_POINT],
        changed=changed,
        standing={"REQ-001", "REQ-009", "REQ-050"},
        frame_changed=False,
        earlier={"REQ-001", "REQ-009"},
    )

    assert (settled.get("A-1", {}).get("action") == "applied") is applied
    assert any("Applied" in note for note in notes) is applied


async def test_what_the_user_has_removed_from_the_analysis_is_taken_out(
    client: AsyncClient,
) -> None:
    """A real run reported a removal that the analysis had no way to make."""
    asks = "Take that assumption out."
    target: list[str] = []

    class _Removes(DemoData):
        def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            draft = dict(DemoData.AnalystOutput(system, user, 1))
            if not target or asks not in user:
                return draft
            request = user.split(f"] {asks}", maxsplit=1)[0].rsplit("[", 1)[-1]
            for name in (
                "raw_requirements",
                "analyzed_requirements",
                "latent_needs",
                "assumptions",
                "ambiguity_issues",
                "conflicts",
            ):
                draft[name] = []
            draft["withdrawn"] = [
                {"item": target[0], "reason": "You asked for it.", "asked_by_user": asks}
            ]
            draft["requests"] = [
                {"request": request, "action": "applied", "items": [target[0]], "note": "Out."}
            ]
            return draft

    async def analysis() -> list[dict[str, Any]]:
        listed = (await client.get(f"{API}/projects/{project}/artifacts")).json()["items"]
        found = next(a for a in listed if a["kind"] == "requirements_analysis")
        url = f"{API}/artifacts/{found['id']}/items"
        return list((await client.get(url, params={"limit": 200})).json()["items"])

    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: _Removes()):
        thread_id = await _thread(client)
        run_id = str((await _send(client, thread_id, ["checkpoint_analysis"]))["run"]["id"])
        waiting = await _pending(client, run_id)
        while waiting["node"] != "checkpoint_analysis":
            assert (await _resume(client, run_id, waiting)).status_code == 202
            waiting = await _pending(client, run_id)
        project = (await client.get(f"{API}/runs/{run_id}")).json()["project_id"]
        target.append(next(i["key"] for i in await analysis() if i["kind"] == "assumption"))

        sent = await _resume(client, run_id, waiting, option="reject_reanalyse", feedback=asks)
        assert sent.status_code == 202, sent.text
        await _pending(client, run_id)
        removed = next(item for item in await analysis() if item["key"] == target[0])
        steps = (await client.get(f"{API}/runs/{run_id}/steps", params={"limit": 200})).json()
    llm_factory.reset_model_cache()

    said = "\n".join(str(n["text"]) for step in steps["items"] for n in step.get("notes", []))
    assert removed["review_status"] == "superseded"
    assert "taken out. You asked for it." in said


@pytest.mark.parametrize(
    ("key", "answer", "asks"),
    [
        ("pause", {"choice_keys": ["cancel"]}, True),
        ("pause", {"choice_keys": ["keep"]}, True),
        ("pause", {"choice_keys": [], "text": ""}, False),
        (scale.QUESTION_KEY, {"choice_keys": ["keep"]}, False),
        (scale.QUESTION_KEY, {"choice_keys": ["cancel"]}, True),
        (scale.QUESTION_KEY, {"choice_keys": ["keep"], "text": "12 people"}, True),
    ],
    ids=["another choice", "the default", "nothing", "the numbers kept", "other numbers", "typed"],
)
def test_a_default_the_user_picked_is_something_they_ask_for(
    key: str, answer: dict[str, Any], asks: bool
) -> None:
    """A real run offered as the default of a question something the agent had not done: picking
    it did nothing."""
    question = {"key": key, "default_answer": {"choice_keys": ["keep"]}}

    assert executor._asks_for_work([question], {key: answer}) is asks
    assert not executor._asks_for_work([question], {})


@pytest.mark.parametrize(
    ("answer", "words"),
    [
        ({"choice_keys": ["one_local_language"]}, "One local language"),
        ({"choice_keys": ["other"], "text": "Two languages"}, "Two languages"),
        ({"choice_keys": [], "number": 4}, "4"),
        ({"choice_keys": []}, ""),
    ],
    ids=["picked", "typed instead", "a number", "nothing"],
)
def test_an_answer_joins_the_idea_in_words(answer: dict[str, Any], words: str) -> None:
    """A real run wrote the keys of the picked choices into the idea, so a need that quoted the
    words the user picked was left out, and a requirement was left with no source."""
    question = {
        "key": "language",
        "choices": [
            {"key": "one_local_language", "label": "One local language"},
            {"key": "other", "label": "Something else, please tell me"},
        ],
    }

    assert review.own_words(question, answer) == words


def test_a_source_that_was_replaced_is_linked_as_what_stands_for_it() -> None:
    """A real run left a requirement derived from two analyzed requirements that one other had
    replaced."""
    kind = "analyzed_requirement"
    replaces = [{"link_type": "supersedes", "targets": ["AR-018", "AR-019"]}]
    items = [
        _item("AR-018", "x", kind=kind, review_status="superseded"),
        _item("AR-019", "x", kind=kind, review_status="superseded"),
        _item("AR-020", "x", kind=kind, review_status="superseded"),
        _item("AR-024", "x", kind=kind, links=replaces),
    ]
    spec = SimpleNamespace(ref="REQ-016", derived_from=["AR-024", "AR-018", "AR-019", "AR-020"])
    told: list[Any] = []
    sink = SimpleNamespace(add_notes=told.extend)

    nodes._normalize_engineer_derived_from(
        sink,
        cast("Any", SimpleNamespace(requirements=[spec])),
        {item["key"]: item for item in items},
        items,
    )

    assert spec.derived_from == ["AR-024"]
    assert "AR-020" in str(told), "one that nothing stands for is left out and said"


def test_the_check_is_told_which_assumptions_are_confirmed() -> None:
    """A real run asked again how a reminder arrives, after the user confirmed the assumption."""
    items = [
        _item("ASM-001", "Reminders go by text message.", **_CONFIRMED_AS_STATED),
        _item("ASM-002", "Staff use one tablet."),
    ]

    settled = nodes._settled_for_validation(items)

    assert "this assumption is confirmed: Reminders go by text message." in settled
    assert "tablet" not in settled


def _assumption(key: str, *replaces: str, status: str = "unverified", **more: Any) -> Any:
    links = [{"link_type": "supersedes", "targets": [*replaces]}] if replaces else []
    content = {"title": key, "statement": key, "validation_status": status}
    return _item(key, key, content=content, links=links, **more)


_WRONG: dict[str, Any] = {
    "status": "invalidated",
    "review_status": "superseded",
    "corrected": True,
}


@pytest.mark.parametrize(
    ("items", "waiting"),
    [
        ([_assumption("ASM-001", **_WRONG), _assumption("ASM-002", "ASM-001")], []),
        (
            [
                _assumption("ASM-001", **_WRONG),
                _assumption("ASM-002", "ASM-001", review_status="superseded"),
                _assumption("ASM-003", "ASM-002"),
            ],
            [],
        ),
        ([_assumption("ASM-001", corrected=True)], []),
        (
            [
                _assumption("ASM-001", status="invalidated", review_status="superseded"),
                _assumption("ASM-002", "ASM-001"),
            ],
            ["ASM-002"],
        ),
        (
            [_assumption("ASM-001", **_WRONG), _assumption("ASM-002")],
            ["ASM-002"],
        ),
        ([_assumption("ASM-001", review_status="superseded")], []),
    ],
    ids=[
        "it takes the place of the corrected one",
        "through another",
        "the corrected one written again",
        "found wrong by no word of theirs",
        "another beside it",
        "a replaced one",
    ],
)
def test_what_stands_where_the_user_corrected_is_not_asked(
    items: list[Any], waiting: list[str]
) -> None:
    """A real run asked the user to confirm what it wrote after their own correction."""
    asked = points.assumption_points(items, "en")

    assert [question["about"]["key"] for question in asked] == waiting


def test_the_check_and_the_engineer_are_told_what_follows_a_correction() -> None:
    items = [_assumption("ASM-001", **_WRONG), _assumption("ASM-002", "ASM-001")]

    assert "written after the user corrected it: ASM-002" in nodes._settled_for_validation(items)
    assert '"follows_correction": true' in nodes._assumption_views(items)
    assert "ASM-001" not in nodes._assumption_views(items[:1])
    assert "ASM-002" in decided.corrected_line(["ASM-002"], "vi")


@pytest.mark.parametrize("same_key", [False, True], ids=["in its place", "under the same key"])
async def test_a_corrected_assumption_written_again_is_not_asked_again(
    client: AsyncClient, same_key: bool
) -> None:
    truth = "It is the restaurant that only chills the food."
    new = "The restaurant can chill the food."
    target: list[str] = []

    class _WritesItAgain(DemoData):
        def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            draft = dict(DemoData.AnalystOutput(system, user, 1))
            if not target or truth not in user:
                return draft
            old = dict(draft["assumptions"][0])
            for name in (
                "raw_requirements",
                "analyzed_requirements",
                "latent_needs",
                "ambiguity_issues",
                "conflicts",
            ):
                draft[name] = []
            draft["assumptions"] = [
                {
                    **old,
                    "ref": target[0] if same_key else "ASM-NEW",
                    "supersedes": [] if same_key else [target[0]],
                    "statement": new,
                    "validation_status": "unverified",
                }
            ]
            return draft

    async def assumptions() -> list[dict[str, Any]]:
        listed = (await client.get(f"{API}/projects/{project}/artifacts")).json()["items"]
        found = next(a for a in listed if a["kind"] == "requirements_analysis")
        url = f"{API}/artifacts/{found['id']}/items"
        every = (await client.get(url, params={"limit": 200})).json()["items"]
        return [item for item in every if item["kind"] == "assumption"]

    def asked_about(waiting: dict[str, Any]) -> list[str]:
        return [
            question["about"]["key"]
            for question in waiting["questions"]
            if (question.get("about") or {}).get("kind") == "assumption"
        ]

    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: _WritesItAgain()):
        thread_id = await _thread(client)
        run_id = str((await _send(client, thread_id, ["checkpoint_analysis"]))["run"]["id"])
        waiting = await _pending(client, run_id)
        while waiting["node"] != "checkpoint_analysis":
            assert (await _resume(client, run_id, waiting)).status_code == 202
            waiting = await _pending(client, run_id)
        project = (await client.get(f"{API}/runs/{run_id}")).json()["project_id"]
        target.append(asked_about(waiting)[0])
        question = next(
            q["key"] for q in waiting["questions"] if (q.get("about") or {}).get("key") == target[0]
        )

        sent = await _resume(
            client,
            run_id,
            waiting,
            option="reject_reanalyse",
            answers={question: {"choice_keys": ["other"], "text": truth}},
        )
        assert sent.status_code == 202, sent.text
        again = await _pending(client, run_id)
        while again["node"] != "checkpoint_analysis":
            assert (await _resume(client, run_id, again)).status_code == 202
            again = await _pending(client, run_id)
        written = next(i for i in await assumptions() if i["content"]["statement"] == new)
    llm_factory.reset_model_cache()

    assert (written["key"] == target[0]) is same_key
    assert written["content"]["validation_status"] == "unverified", "nobody confirmed it"
    assert written["key"] not in asked_about(again)
    assert f"not asked: {written['key']}" in again["prompt"]
