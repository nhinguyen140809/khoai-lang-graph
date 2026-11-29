"""The order of the work: what the user answers is written in before their review, a point they
leave to the interviewees is asked of them, the interviewees they did not name stay, and the
specification is checked before they review it, not rewritten after they approve it.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import select

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import decided, nodes, review
from khoailanggraph.agents.requirements_engineering import validation as checks
from khoailanggraph.features.artifacts.models import ArtifactItemRow, TraceLinkRow
from khoailanggraph.features.runs.models import DirectiveRow, RunRow
from support.fake_data import _CHECKS_PASSED, DemoData
from support.in_memory_sinks import InMemoryArtifactSink, InMemoryDirectiveSink
from test_api_executor import (
    API,
    _pending,
    _pending_review,
    _resume,
    _send,
    _thread,
    app,
    client,
)
from test_workflow import fake_config, run_state

if TYPE_CHECKING:
    from collections.abc import Iterator

    from fastapi import FastAPI
    from httpx import AsyncClient

    from khoailanggraph.agents.requirements_engineering.outputs import GeneratorOutputV2

__all__ = ["app", "client"]

_ADD = "Add one more student to the interviews."
_PLAN_QUESTIONS = 3


def _block(prompt: str, tag: str) -> str:
    found = re.findall(rf"<{tag}>\n(.*?)\n?</{tag}>", prompt, flags=re.DOTALL)
    return str(found[-1]) if found else ""


def _nothing_new(draft: dict[str, Any]) -> dict[str, Any]:
    for name in (
        "raw_requirements",
        "analyzed_requirements",
        "latent_needs",
        "assumptions",
        "ambiguity_issues",
        "conflicts",
    ):
        draft[name] = []
    return draft


def _question_about(issue: str | None) -> dict[str, Any]:
    return {
        "prompt": "Please check the analysis.",
        "options": [],
        "questions": [
            {
                "key": "speed",
                "kind": "single_select",
                "prompt": "How fast must a search answer?",
                "choices": [
                    {"key": "one", "label": "Within one second"},
                    {"key": "five", "label": "Within five seconds"},
                ],
                "default_choice_keys": ["one"],
                **({"issue": issue} if issue else {}),
            }
        ],
    }


class _Flow(DemoData):
    """The scripted model with an analyst that asks one question, and switches for the other
    steps."""

    def __init__(self) -> None:
        super().__init__()
        self.question_about: str | None = "B1"
        self.analyst_failures: set[int] = set()
        self.analyst_passes = 0
        self.analyst_read: list[dict[str, str]] = []
        self.route_to = "requirement_engineer"
        self.spec_issue: str | None = None
        self.final_issue: str | None = None
        self.passes: dict[str, int] = {}
        self.whole_backlog = False
        # What a later pass of the analyst writes: made from the issue of its first pass.
        self.rewrite: Any = None
        self.issue: dict[str, Any] = {}
        self.ask_again = False
        self.silent_round = False
        self.flip_dependency = False

    def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.analyst_passes += 1
        self.analyst_read.append(
            {name: _block(user, name) for name in ("directive", "transcripts")}
        )
        if self.analyst_passes in self.analyst_failures:
            msg = "the gateway did not answer"
            raise RuntimeError(msg)
        draft = dict(DemoData.AnalystOutput(system, user, call_number))
        if self.analyst_passes > 1:
            draft = _nothing_new(draft)
            if self.rewrite is not None:
                self.rewrite(draft, dict(self.issue))
            if self.ask_again:
                draft["review"] = _question_about("AMB-001")
            return draft
        # The ambiguity is about what the first requirement asks for, so its people are behind it.
        draft["ambiguity_issues"][0]["concerns"] = [draft["analyzed_requirements"][0]["ref"]]
        draft["ambiguity_issues"][0]["title"] = "How fast a search answers"
        self.issue = dict(draft["ambiguity_issues"][0])
        draft["review"] = _question_about(self.question_about)
        return draft

    def GeneratorOutputV2(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        draft = dict(DemoData.GeneratorOutputV2(system, user, call_number))
        if _block(user, "standing") not in {"", "(none yet)"}:
            first = draft["personas"][0]
            draft["personas"] = [
                # One of the standing interviewees written again in other words, and a new one.
                {**first, "name": "The same student, rewritten"},
                {**first, "ref": "P9", "name": "Another student", "user_words": _ADD},
            ]
        return draft

    def InterviewerTurnOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        turn = dict(DemoData.InterviewerTurnOutput(system, user, call_number))
        # A round that comes back to an interview asks one question more.
        asks = self.analyst_passes and not self.silent_round
        if asks and user.count(" interviewer:") == _PLAN_QUESTIONS:
            turn = {
                "question": "How fast must it be?",
                "stop": False,
                "question_kind": "new_topic",
                "covered_by_last_answer": [],
            }
        return turn

    def IntentDirectiveOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        routed = dict(DemoData.IntentDirectiveOutput(system, user, call_number))
        routed["target_node"] = self.route_to
        return routed

    def EngineerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.passes["engineer"] = self.passes.get("engineer", 0) + 1
        if self.flip_dependency and self.passes["engineer"] > 1:
            # The repair turns the one dependency of the specification around.
            draft = dict(DemoData.EngineerOutput(system, user, 1))
            first, second = draft["requirements"][:2]
            first.update(ref="REQ-001", depends_on=["REQ-002"])
            second.update(ref="REQ-002", depends_on=[])
            draft["requirements"] = [first, second]
            return draft
        return dict(DemoData.EngineerOutput(system, user, min(call_number, 2)))

    def BacklogOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.passes["backlog"] = self.passes.get("backlog", 0) + 1
        draft = dict(DemoData.BacklogOutput(system, user, call_number))
        if self.whole_backlog and call_number == 1:
            more = DemoData.BacklogOutput(system, "", 2)["items"]
            draft["items"] = [*draft["items"], *more]
        return draft

    def ValidatorOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        category = self.spec_issue if "The specification alone" in user else self.final_issue
        if category is None:
            return dict(DemoData.ValidatorOutput(system, user, call_number))
        return {
            "status": "fail",
            "checks": _CHECKS_PASSED,
            "issues": [
                {
                    "ref": f"V{call_number}",
                    "title": f"A point that stays open {call_number}",
                    "category": category,
                    "severity": "high",
                    "description": "It stays open.",
                    "suggestion": None,
                    "flags": ["REQ-001", "REQ-002"] if self.flip_dependency else [],
                }
            ],
        }


@pytest.fixture
def flow() -> Iterator[_Flow]:
    data = _Flow()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


async def _run_of(client: AsyncClient, run_id: str) -> dict[str, Any]:
    return dict((await client.get(f"{API}/runs/{run_id}")).json())


async def _steps(client: AsyncClient, run_id: str) -> list[dict[str, Any]]:
    listed = await client.get(f"{API}/runs/{run_id}/steps", params={"limit": 200})
    return list(listed.json()["items"])


async def _nodes_run(client: AsyncClient, run_id: str) -> list[str]:
    return [str(step["node"]) for step in await _steps(client, run_id)]


async def _notes(client: AsyncClient, run_id: str) -> str:
    return "\n".join(
        str(note["text"]) for step in await _steps(client, run_id) for note in step.get("notes", [])
    )


async def _start(client: AsyncClient, reviews: list[str]) -> tuple[str, str]:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, reviews))["run"]
    return thread_id, str(run["id"])


ANALYSIS = ["ask_analysis", "checkpoint_analysis"]


async def test_answers_about_the_analysis_are_written_in_before_its_review(
    client: AsyncClient, flow: _Flow
) -> None:
    _thread_id, run_id = await _start(client, ANALYSIS)
    asked = await _pending(client, run_id)
    choices = [choice["key"] for choice in asked["questions"][0]["choices"]]

    await _resume(client, run_id, asked, answers={"speed": {"choice_keys": ["five"]}})

    assert "ask_interviewees" in choices
    review_now = await _pending(client, run_id)
    assert review_now["node"] == "checkpoint_analysis"
    assert flow.analyst_passes == 2, "the analyst writes the answer in before the review"
    assert "Within five seconds" in flow.analyst_read[-1]["directive"]
    interrupts = (await client.get(f"{API}/runs/{run_id}/interrupts")).json()["items"]
    assert [item["node"] for item in interrupts].count("ask_analysis") == 1


async def test_a_question_that_settles_no_open_point_is_not_asked(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.question_about = None

    _thread_id, run_id = await _start(client, ANALYSIS)

    asked = await _pending(client, run_id)
    keys = [question["key"] for question in asked["questions"]]
    assert keys == ["open_conf_001", "open_amb_001"], "every open point, conflicts first"
    assert 'Not asked: "How fast must a search answer?"' in await _notes(client, run_id)


async def test_an_open_point_the_agent_asks_nothing_about_is_settled_by_choosing(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.question_about = None
    _thread_id, run_id = await _start(client, ANALYSIS)
    asked = await _pending(client, run_id)
    question = next(entry for entry in asked["questions"] if entry["key"] == "open_amb_001")
    assert question["default_answer"] is None, "the server does not decide for the user"
    assert {"ask_interviewees", "other"} <= {choice["key"] for choice in question["choices"]}
    picked = question["choices"][0]

    await _resume(
        client, run_id, asked, answers={question["key"]: {"choice_keys": [picked["key"]]}}
    )

    content = (await _issues(client, run_id))["AMB-001"]
    assert content["status"] == "resolved", "closed by the choice, whatever the analyst writes"
    assert picked.get("description", picked["label"]) in content["resolution"]


async def test_a_point_the_user_leaves_unanswered_stays_open(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.question_about = None
    _thread_id, run_id = await _start(client, ANALYSIS)

    review_now = await _pending_review(client, run_id)

    assert review_now["node"] == "checkpoint_analysis"
    assert (await _issues(client, run_id))["AMB-001"]["status"] == "open"


async def test_a_point_left_to_the_interviewees_is_asked_of_them(
    client: AsyncClient, app: FastAPI, flow: _Flow
) -> None:
    _thread_id, run_id = await _start(client, ANALYSIS)
    asked = await _pending(client, run_id)
    before = len(await _nodes_run(client, run_id))

    answered = await _resume(
        client, run_id, asked, answers={"speed": {"choice_keys": ["ask_interviewees"]}}
    )

    assert answered.status_code == 202, answered.text
    after = (await _nodes_run(client, run_id))[before:]
    assert after[0] == "rework_elicitation"
    assert {"interviewer", "persona_agent", "analyst"} <= set(after)
    again = await _pending(client, run_id)
    assert again["node"] == "ask_analysis", "still open after the round: the user's again"
    async with app.state.session_factory() as session:
        (directive,) = (
            await session.scalars(
                select(DirectiveRow).where(
                    DirectiveRow.run_id == UUID(run_id), DirectiveRow.kind == "rework"
                )
            )
        ).all()
    assert "AMB-001" in directive.instruction
    assert json.loads(directive.details_json)["ask"] == ["PER-001"], "who the point is about"
    asked_again = {
        step["subject_item_id"]
        for step in (await _steps(client, run_id))[before:]
        if step["node"] == "persona_agent"
    }
    assert len(asked_again) == 1, "only they are asked"
    marked = flow.analyst_read[-1]["transcripts"]
    assert re.search(r"^PER-001#\d+ persona \(new\):", marked, flags=re.MULTILINE)
    assert re.search(r"^PER-001#\d+ persona:", marked, flags=re.MULTILINE), "the old ones are not"
    assert "Since the last analysis:" in await _notes(client, run_id)


async def test_a_retry_keeps_the_decision_taken_just_before_the_failed_step(
    client: AsyncClient, flow: _Flow
) -> None:
    _thread_id, run_id = await _start(client, ["checkpoint_analysis"])
    review_now = await _pending_review(client, run_id)
    flow.analyst_failures = set(range(flow.analyst_passes + 1, 99))
    await _resume(
        client, run_id, review_now, option="reject_reanalyse", feedback="Look at privacy again."
    )
    assert (await _run_of(client, run_id))["status"] == "failed"
    failed = next(s for s in await _steps(client, run_id) if s["status"] == "failed")
    flow.analyst_failures = set()
    reads = len(flow.analyst_read)

    retried = await client.post(f"{API}/runs/{run_id}/retry", json={"from_step_id": failed["id"]})

    assert retried.status_code in {201, 202}, retried.text
    assert "Look at privacy again." in flow.analyst_read[reads]["directive"]


def test_a_new_round_of_interviews_is_not_told_of_points_that_were_replaced() -> None:
    sink = InMemoryArtifactSink()
    directives = InMemoryDirectiveSink()
    record = sink.create_artifact(
        "project-1",
        "requirements_analysis",
        title="Analysis",
        content={"key_findings": [], "open_questions": []},
    )
    keys = []
    for words in ("An old reading of the rule", "The rule as it stands"):
        item = sink.add_item(
            record["artifact_id"],
            "conflict",
            {
                "title": words,
                "conflict_type": "between_requirements",
                "description": words,
                "severity": "high",
                "status": "open",
                "proposed_resolutions": [],
                "resolution": None,
                "resolution_strategy": None,
            },
            ref=words,
        )
        keys.append(item)
    sink.mark_item_superseded(str(keys[0]["item_id"]))

    nodes.rework_elicitation_node(run_state(), fake_config(sink, directives))

    instruction = directives.rows[-1]["instruction"]
    assert "The rule as it stands" in instruction
    assert "An old reading of the rule" not in instruction


async def _issues(client: AsyncClient, run_id: str) -> dict[str, dict[str, Any]]:
    """The ambiguities of the analysis that stand, by key."""
    project = (await _run_of(client, run_id))["project_id"]
    listed = (await client.get(f"{API}/projects/{project}/artifacts")).json()["items"]
    analysis = next(entry for entry in listed if entry["kind"] == "requirements_analysis")
    items = (await client.get(f"{API}/artifacts/{analysis['id']}/items")).json()["items"]
    return {
        str(item["key"]): dict(item["content"])
        for item in items
        if item["kind"] == "ambiguity_issue" and item["review_status"] != "superseded"
    }


def _written_again(ref: str, title: str | None = None, **changes: Any) -> Any:
    """A pass that writes the issue of the first pass again under `ref`, as replacing it."""

    def rewrite(draft: dict[str, Any], issue: dict[str, Any]) -> None:
        draft["ambiguity_issues"] = [
            {
                **issue,
                "ref": ref,
                "title": title or issue["title"],
                "supersedes": ["AMB-001"],
                "concerns": [],
                "status": "resolved",
                "resolution": "The user decided that a search answers quickly.",
                "user_words": "Within five seconds",
                **changes,
            }
        ]

    return rewrite


async def _answer_then_send_back(
    client: AsyncClient, flow: _Flow, run_id: str, feedback: str
) -> dict[str, dict[str, Any]]:
    asked = await _pending(client, run_id)
    rewrite, flow.rewrite = flow.rewrite, None
    await _resume(client, run_id, asked, answers={"speed": {"choice_keys": ["five"]}})
    review_now = await _pending_review(client, run_id)
    assert (await _issues(client, run_id))["AMB-001"]["status"] == "resolved"
    flow.rewrite = rewrite
    await _resume(client, run_id, review_now, option="reject_reanalyse", feedback=feedback)
    return await _issues(client, run_id)


@pytest.mark.parametrize(
    "title", [None, "The same point under another title"], ids=["same title", "renamed"]
)
async def test_a_point_the_user_decided_stays_decided_when_it_is_written_again(
    client: AsyncClient, flow: _Flow, title: str | None
) -> None:
    _thread_id, run_id = await _start(client, ANALYSIS)
    flow.rewrite = _written_again("A9", title)

    issues = await _answer_then_send_back(client, flow, run_id, "Look at privacy again.")

    ((key, content),) = issues.items()
    assert content["status"] == "resolved", "writing it again does not open it"
    assert "Within five seconds" in content["resolution"]
    assert (key == "AMB-001") is (title is None), "the same point keeps its key"
    assert "stays open" not in await _notes(client, run_id)


async def test_a_new_question_that_replaces_a_decided_point_is_not_answered_for_the_user(
    client: AsyncClient, flow: _Flow
) -> None:
    _thread_id, run_id = await _start(client, ANALYSIS)
    asked = await _pending(client, run_id)
    flow.rewrite = _written_again(
        "A9",
        "Whether the search keeps a history",
        status="open",
        resolution=None,
        interpretations=["It keeps one", "It keeps none"],
    )

    await _resume(client, run_id, asked, answers={"speed": {"choice_keys": ["five"]}})

    issues = await _issues(client, run_id)
    assert issues["AMB-001"]["status"] == "resolved", "the decided point stands"
    assert "Within five seconds" in issues["AMB-001"]["resolution"]
    assert issues["AMB-002"]["status"] == "open", "an answer to another question settles nothing"
    again = await _pending(client, run_id)
    assert again["node"] == "ask_analysis", "a point raised by this pass is asked at once"
    assert [question["key"] for question in again["questions"]] == ["open_amb_002"]
    flow.rewrite = None
    await _resume(client, run_id, again, answers={"open_amb_002": {"choice_keys": ["reading_2"]}})
    assert "It keeps none" in (await _issues(client, run_id))["AMB-002"]["resolution"]
    assert (await _pending(client, run_id))["node"] == "checkpoint_analysis"


async def test_the_later_words_of_the_user_replace_what_they_decided_before(
    client: AsyncClient, flow: _Flow
) -> None:
    _thread_id, run_id = await _start(client, ANALYSIS)
    flow.rewrite = _written_again(
        "AMB-001",
        supersedes=[],
        resolution="A search may take ten seconds.",
        user_words="Ten seconds is fine after all",
    )

    issues = await _answer_then_send_back(client, flow, run_id, "Ten seconds is fine after all.")

    assert issues["AMB-001"]["resolution"].startswith("A search may take ten seconds.")
    assert "Ten seconds is fine after all" in issues["AMB-001"]["resolution"]


async def test_a_point_the_interviews_did_not_settle_comes_back_to_the_user(
    client: AsyncClient, flow: _Flow
) -> None:
    _thread_id, run_id = await _start(client, ANALYSIS)
    asked = await _pending(client, run_id)
    flow.ask_again = True

    await _resume(client, run_id, asked, answers={"speed": {"choice_keys": ["ask_interviewees"]}})

    again = await _pending(client, run_id)
    assert again["node"] == "ask_analysis", "the round is over and the point is still open"
    flow.ask_again = False
    await _resume(client, run_id, again, answers={"speed": {"choice_keys": ["one"]}})
    assert (await _issues(client, run_id))["AMB-001"]["status"] == "resolved"


async def test_a_point_left_to_a_round_that_asked_nothing_is_the_users_again(
    client: AsyncClient, flow: _Flow
) -> None:
    _thread_id, run_id = await _start(client, ANALYSIS)
    asked = await _pending(client, run_id)
    flow.silent_round = True
    await _resume(client, run_id, asked, answers={"speed": {"choice_keys": ["ask_interviewees"]}})
    review_now = await _pending(client, run_id)
    assert review_now["node"] == "checkpoint_analysis"
    flow.ask_again = True

    await _resume(
        client, run_id, review_now, option="reject_reanalyse", feedback="Let me decide it."
    )

    again = await _pending(client, run_id)
    assert again["node"] == "ask_analysis", "no round waits for the point: it is asked"
    assert "Not asked" not in await _notes(client, run_id)


async def test_an_item_that_replaces_one_of_another_kind_does_not_fail_the_run(
    client: AsyncClient, flow: _Flow
) -> None:
    _thread_id, run_id = await _start(client, ANALYSIS)

    def across(draft: dict[str, Any], _issue: dict[str, Any]) -> None:
        draft["assumptions"] = [
            {**DemoData.AnalystOutput("", "", 1)["assumptions"][0], "supersedes": ["AMB-001"]}
        ]

    flow.rewrite = across

    issues = await _answer_then_send_back(client, flow, run_id, "Look at privacy again.")

    assert (await _run_of(client, run_id))["status"] == "interrupted"
    assert "AMB-001" in issues
    assert "cannot replace" in await _notes(client, run_id)


def test_an_open_copy_of_a_point_the_user_decided_is_closed() -> None:
    """The state a project is in when an earlier pass lost the decision."""
    sink = InMemoryArtifactSink()
    record = sink.create_artifact(
        "project-1",
        "requirements_analysis",
        title="Analysis",
        content={"key_findings": [], "open_questions": []},
    )
    content: dict[str, Any] = {
        "title": "Apart",
        "description": "Two wishes that cannot both hold.",
        "conflict_type": "between_stakeholders",
        "severity": "high",
        "proposed_resolutions": [],
        "resolution_strategy": None,
    }
    decided_one = sink.add_item(
        record["artifact_id"],
        "conflict",
        {**content, "status": "resolved", "resolution": 'Both. (You said: "both of them")'},
    )
    copy = sink.add_item(
        record["artifact_id"], "conflict", {**content, "status": "open", "resolution": None}
    )
    sink.add_link(
        source_id=copy["item_id"], target_id=decided_one["item_id"], link_type="supersedes"
    )
    sink.mark_item_superseded(decided_one["item_id"])

    nodes._close_what_the_user_settled(sink, run_state())

    closed = sink.read_item(copy["item_id"])["content"]
    assert closed["status"] == "resolved"
    assert closed["resolution"] == 'Both. (You said: "both of them")'


def test_a_decision_does_not_pass_to_a_question_under_another_title() -> None:
    def item(key: str, title: str, status: str, resolution: str | None, replaces: str = "") -> Any:
        links = [{"link_type": "supersedes", "targets": [replaces]}] if replaces else []
        content = {"title": title, "status": status, "resolution": resolution}
        return {"key": key, "kind": "ambiguity_issue", "content": content, "links": links}

    found = decided.settled_by_the_user(
        [
            item("AMB-001", "What is taken", "resolved", 'History. (You said: "history only")'),
            item("AMB-002", "Whether the mood is worked out", "open", None, "AMB-001"),
        ],
        {},
    )

    assert list(found) == ["AMB-001"]


def test_copies_of_one_point_become_one() -> None:
    """The state a project is in when a pass wrote a point again without naming the old one."""
    sink = InMemoryArtifactSink()
    record = sink.create_artifact(
        "project-1",
        "requirements_analysis",
        title="Analysis",
        content={"key_findings": [], "open_questions": []},
    )
    content: dict[str, Any] = {
        "title": "How long data is kept",
        "description": "No period is given.",
        "conflict_type": "between_stakeholders",
        "severity": "high",
        "proposed_resolutions": [],
        "resolution_strategy": None,
        "status": "open",
        "resolution": None,
    }
    first = sink.add_item(record["artifact_id"], "conflict", content)
    answered = sink.add_item(
        record["artifact_id"],
        "conflict",
        {**content, "status": "resolved", "resolution": 'A year. (You said: "keep it a year")'},
    )
    last = sink.add_item(record["artifact_id"], "conflict", content)

    nodes._close_what_the_user_settled(sink, run_state())

    standing = nodes.live_items(sink, sink.read_artifact("project-1", "requirements_analysis"))
    assert [item["key"] for item in standing] == [last["key"]]
    assert standing[0]["content"]["status"] == "resolved", "the decision reaches the copy"
    replaced = {first["item_id"], answered["item_id"]}
    assert all(sink.read_item(item)["review_status"] == "superseded" for item in replaced)


def _standing(key: str, name: str) -> Any:
    return {
        "item_id": f"id-{key}",
        "key": key,
        "content": {"name": name, "stakeholder_type": "Student"},
    }


def _drafts(personas: list[dict[str, Any]], removed: list[dict[str, str]]) -> GeneratorOutputV2:
    return cast(
        "GeneratorOutputV2",
        type(
            "Draft",
            (),
            {
                "personas": [type("P", (), dict(entry))() for entry in personas],
                "removed": [type("R", (), dict(entry))() for entry in removed],
            },
        )(),
    )


def _persona(name: str, replaces: str | None = None, words: str | None = None) -> dict[str, Any]:
    return {"name": name, "stakeholder_type": "Student", "replaces": replaces, "user_words": words}


def test_an_interviewee_leaves_or_changes_only_on_words_of_the_user() -> None:
    sink = InMemoryArtifactSink()
    standing = [_standing("PER-001", "An"), _standing("PER-002", "Binh")]
    draft = _drafts(
        [
            _persona("An rewritten", replaces="PER-001"),
            _persona("A busier Binh", replaces="PER-002", words="Make Binh busier"),
            _persona("Nobody asked for me"),
        ],
        [{"persona": "PER-001", "user_words": "words nobody said"}],
    )

    removed = nodes._keep_the_standing_interviewees(
        sink, draft, standing, ["Make Binh busier, please."], False
    )

    assert removed == set()
    assert [entry.name for entry in draft.personas] == ["A busier Binh"]
    said = " ".join(str(note["text"]) for note in sink.notes)
    assert "An stays" in said
    assert "Nobody asked for me was not added" in said


async def test_adding_an_interviewee_keeps_the_others_and_interviews_only_the_new_one(
    client: AsyncClient, flow: _Flow
) -> None:
    thread_id, run_id = await _start(client, [])
    assert (await _run_of(client, run_id))["status"] == "succeeded"
    flow.route_to = "persona_generator"

    sent = await client.post(
        f"{API}/threads/{thread_id}/messages",
        json={"content": _ADD, "run_config": {"review_checkpoints": []}},
    )

    later = str(sent.json()["message"]["run_id"])
    run = await _run_of(client, later)
    assert run["status"] == "succeeded", run["error"]
    listed = await client.get(
        f"{API}/projects/{run['project_id']}/items", params={"kind": "persona", "limit": 200}
    )
    standing = {
        item["content"]["name"]: item
        for item in listed.json()["items"]
        if item["review_status"] != "superseded"
    }
    assert len(standing) == 4
    assert "Another student" in standing
    assert "The same student, rewritten" not in standing
    interviewed = {
        step["subject_item_id"]
        for step in await _steps(client, later)
        if step["node"] == "persona_agent"
    }
    assert interviewed == {standing["Another student"]["id"]}


async def test_the_specification_is_repaired_once_before_its_review(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.spec_issue = "specification"

    _thread_id, run_id = await _start(client, ["checkpoint_spec"])

    review_now = await _pending(client, run_id)
    assert review_now["node"] == "checkpoint_spec"
    ran = await _nodes_run(client, run_id)
    assert ran.count("spec_check") == 2
    assert flow.passes["engineer"] == 2
    assert "The check of the specification left" in review_now["prompt"]
    assert "A point that stays open" in review_now["prompt"]
    assert "backlog_manager" not in ran


async def _dependencies(app: FastAPI, run_id: str) -> list[tuple[str, str]]:
    """The dependencies that stand between the requirements of the run's project."""
    async with app.state.session_factory() as session:
        run = await session.get(RunRow, UUID(run_id))
        assert run is not None
        keys = {
            row.id: row.key
            for row in await session.scalars(
                select(ArtifactItemRow).where(ArtifactItemRow.project_id == run.project_id)
            )
        }
        links = await session.scalars(
            select(TraceLinkRow).where(
                TraceLinkRow.project_id == run.project_id,
                TraceLinkRow.link_type == "depends_on",
                TraceLinkRow.deleted_at.is_(None),
            )
        )
        return [(keys[link.source_item_id], keys[link.target_item_id]) for link in links]


async def test_a_requirement_written_again_depends_on_what_it_now_says(
    client: AsyncClient, app: FastAPI, flow: _Flow
) -> None:
    flow.spec_issue = "specification"
    flow.flip_dependency = True

    _thread_id, run_id = await _start(client, ["checkpoint_spec"])

    run = await _run_of(client, run_id)
    assert run["status"] == "interrupted", run["error"]
    standing = await _dependencies(app, run_id)
    assert ("REQ-001", "REQ-002") in standing
    assert ("REQ-002", "REQ-001") not in standing


def test_a_dependency_that_closes_a_loop_is_left_out_and_said() -> None:
    sink = InMemoryArtifactSink()
    record = sink.create_artifact(
        "project-1",
        "requirement_specification",
        title="Specification",
        content={"purpose": "p", "scope": "s", "out_of_scope": [], "definitions": []},
    )
    content = DemoData.EngineerOutput("", "", 1)["requirements"][0]
    content = {k: v for k, v in content.items() if k not in {"ref", "derived_from", "depends_on"}}
    items: list[dict[str, Any]] = [
        dict(sink.add_item(record["artifact_id"], "spec_requirement", {**content, "title": title}))
        for title in ("Left as it was", "Written again")
    ]
    kept, written = items
    sink.add_link(source_id=kept["item_id"], target_id=written["item_id"], link_type="depends_on")
    draft = type("Draft", (), {"depends_on": [kept["key"]]})()

    nodes._link_dependencies(sink, [draft], [written], {kept["key"]: kept})

    assert [(link["source_id"], link["target_id"]) for link in sink.links] == [
        (kept["item_id"], written["item_id"])
    ]
    assert any("was left out (no cycle)" in str(note["text"]) for note in sink.notes)


async def test_an_approved_specification_is_not_written_again_by_the_validation(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.final_issue = "specification"
    flow.whole_backlog = True
    thread_id, run_id = await _start(client, ["checkpoint_spec"])
    review_now = await _pending(client, run_id)
    assert "The check of the specification passed." in review_now["prompt"]
    written = flow.passes["engineer"]

    await _resume(client, run_id, review_now, option="ok")

    run = await _run_of(client, run_id)
    assert run["status"] == "succeeded"
    thread = (await client.get(f"{API}/threads/{thread_id}/messages")).json()["items"]
    told = thread[-1]["content"]
    assert told.startswith("What you can do next:"), "the run says how to go on"
    assert "A point that stays open" in told
    assert "send a message" in told
    assert run["validation_status"] == "fail"
    assert flow.passes["engineer"] == written
    ran = await _nodes_run(client, run_id)
    assert ran.count("validator") == 1, "nothing the backlog manager could fix: no second round"
    assert "in the specification you approved" in await _notes(client, run_id)


async def test_what_the_validation_finds_in_the_backlog_goes_back_to_it(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.final_issue = "backlog"

    _thread_id, run_id = await _start(client, [])

    ran = await _nodes_run(client, run_id)
    first = ran.index("validator")
    assert ran[first + 1] == "backlog_manager"
    assert "requirement_engineer" not in ran[first:]
    assert (await _run_of(client, run_id))["status"] == "succeeded"


def test_the_check_of_the_specification_leaves_out_what_needs_a_backlog() -> None:
    kept = {check.id for check in checks.checks_of(checks.ALL_CHECKS, backlog=False)}

    assert kept == {check.id for check in checks.ALL_CHECKS} - checks.BACKLOG_CHECKS
    assert "C09" not in checks.checklist_lines(backlog=False)
    assert "C09" in checks.checklist_lines()


def test_a_cut_choice_is_kept_whole_in_the_answer() -> None:
    reading = "The period is set by the terms of each connected service and differs per service."
    question = review.agent_question(
        review.open_point_question("AMB-001", "How long data is kept", [reading, "A year"], "en"),
        set(),
    )
    assert question is not None
    label = question["choices"][0]["label"]
    assert len(label) <= review.CHOICE_LENGTH
    assert label.endswith("…")

    said = review.describe_answers([question], {question["key"]: {"choice_keys": ["reading_1"]}})

    assert reading in said


def test_a_long_choice_of_an_agent_is_kept_whole_in_the_answer() -> None:
    chosen = "Ten people for each test, with nine of ten starting within one minute"
    question = review.agent_question(
        {
            "key": "test_size",
            "kind": "single_select",
            "prompt": "How many people should the tests use?",
            "choices": [
                {"key": "ten", "label": chosen, "description": "This is the default."},
                {"key": "five", "label": "Five people"},
            ],
        },
        set(),
    )
    assert question is not None

    said = review.describe_answers([question], {"test_size": {"choice_keys": ["ten"]}})

    assert chosen in said, "the words past the length of a label are part of the decision"
    assert "This is the default." in said


def test_a_point_with_no_readings_is_asked_in_the_users_words() -> None:
    question = review.agent_question(
        review.open_point_question("CONF-002", "Two wishes " * 30, [], "vi"), set()
    )
    assert question is not None
    assert question["type"] == "free_text"
    assert question["default_answer"] is None
    assert len(question["prompt"]) <= review.QUESTION_LENGTH
    assert question["prompt"].startswith("Nên giải quyết điểm này thế nào: ")
