"""The order of the work: what the user answers is written in before their review, a point they
leave to the interviewees is asked of them, the interviewees they did not name stay, and the
specification is checked before they review it, not rewritten after they approve it.
"""

from __future__ import annotations

import copy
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
        self.suggestion: str | None = None
        self.second_issue = False
        # The engineer answers every request it reads, so that none waits for a later pass.
        self.answers_requests = False
        self.directives: dict[str, list[str]] = {}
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
        self.directives.setdefault("engineer", []).append(_block(user, "directive"))
        if self.flip_dependency and self.passes["engineer"] > 1:
            # The repair turns the one dependency of the specification around.
            draft = dict(DemoData.EngineerOutput(system, user, 1))
            first, second = draft["requirements"][:2]
            first.update(ref="REQ-001", depends_on=["REQ-002"])
            second.update(ref="REQ-002", depends_on=[])
            draft["requirements"] = [first, second]
            return draft
        draft = dict(DemoData.EngineerOutput(system, user, min(call_number, 2)))
        if self.answers_requests:
            listed = re.findall(r"^\[([A-Z]-[\d-]+)\]", _block(user, "directive"), re.MULTILINE)
            draft["requests"] = [
                {"request": key, "action": "declined", "items": [], "note": "Not now."}
                for key in listed
            ]
        return draft

    def BacklogOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.passes["backlog"] = self.passes.get("backlog", 0) + 1
        self.directives.setdefault("backlog", []).append(_block(user, "directive"))
        draft = dict(DemoData.BacklogOutput(system, user, call_number))
        if self.whole_backlog and call_number == 1:
            more = DemoData.BacklogOutput(system, "", 2)["items"]
            draft["items"] = [*draft["items"], *more]
        return draft

    def ValidatorOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        category = self.spec_issue if "The specification alone" in user else self.final_issue
        if category is None:
            return dict(DemoData.ValidatorOutput(system, user, call_number))
        issue = {
            "ref": f"V{call_number}",
            "title": f"A point that stays open {call_number}",
            "category": category,
            "severity": "high",
            "description": "It stays open.",
            "suggestion": self.suggestion,
            "flags": ["REQ-001", "REQ-002"] if self.flip_dependency else [],
        }
        other = {**issue, "ref": f"W{call_number}", "title": "A second point"}
        return {
            "status": "fail",
            "checks": _CHECKS_PASSED,
            "issues": [issue, other] if self.second_issue else [issue],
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


async def _at_the_open_points(
    client: AsyncClient, flow: _Flow, category: str
) -> tuple[str, dict[str, Any], int]:
    """A run whose last check leaves an issue of `category` open, at the questions about it, with
    the number of passes the engineer has made."""
    flow.final_issue = category
    flow.whole_backlog = True
    _thread_id, run_id = await _start(client, ["checkpoint_spec"])
    review_now = await _pending(client, run_id)
    assert "The check of the specification passed." in review_now["prompt"]
    await _resume(client, run_id, review_now, option="ok")
    asked = await _pending(client, run_id)
    while asked["node"] == "ask_spec":
        await _resume(client, run_id, asked)
        asked = await _pending(client, run_id)
    assert asked["node"] == "ask_open_issues", asked["node"]
    return run_id, asked, flow.passes["engineer"]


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


def _requirement(ref: str, derived_from: list[str], *replaces: str) -> dict[str, Any]:
    return {
        "ref": ref,
        "title": f"Requirement {ref}",
        "statement": f"The platform shall do what {ref} says.",
        "type": "functional",
        "quality_category": None,
        "priority": "must",
        "rationale": "The review asked for it.",
        "derived_from": derived_from,
        "involves": [],
        "supersedes": list(replaces),
    }


async def _linked(app: FastAPI, run_id: str, link_type: str) -> dict[str, dict[str, str | None]]:
    """The live links of one type of the project of a run: the keys each item links to, with the
    note of each link."""
    async with app.state.session_factory() as session:
        run = await session.get(RunRow, UUID(run_id))
        assert run is not None
        rows = await session.scalars(
            select(ArtifactItemRow).where(ArtifactItemRow.project_id == run.project_id)
        )
        keys = {row.id: str(row.key) for row in rows}
        links = await session.scalars(
            select(TraceLinkRow).where(
                TraceLinkRow.project_id == run.project_id,
                TraceLinkRow.link_type == link_type,
                TraceLinkRow.deleted_at.is_(None),
            )
        )
        found: dict[str, dict[str, str | None]] = {}
        for link in links:
            source = found.setdefault(keys[link.source_item_id], {})
            source[keys[link.target_item_id]] = link.note
    return found


async def test_a_later_pass_of_the_analyst_links_to_the_items_that_stand(
    client: AsyncClient, app: FastAPI, flow: _Flow
) -> None:
    """A pass that writes an answer in names items of the analysis it did not write itself. The
    links to them are kept, and a requirement that replaces another and names no source keeps the
    sources of the one it replaces."""

    def rewrite(draft: dict[str, Any], _issue: dict[str, Any]) -> None:
        draft["analyzed_requirements"] = [
            _requirement("N1", ["RAW-002"]),
            # An analyzed requirement is no source: the link is not allowed and is left out.
            _requirement("N2", ["AR-001"], "AR-001"),
            _requirement("N3", ["RAW-003"], "AR-003"),
        ]
        assumption = DemoData.AnalystOutput("", "", 1)["assumptions"][0]
        draft["assumptions"] = [
            {**assumption, "ref": "S9", "statement": "A new gap.", "concerns": ["AR-002"]}
        ]

    _thread_id, run_id = await _start(client, ANALYSIS)
    asked = await _pending(client, run_id)
    before = await _linked(app, run_id, "derived_from")
    flow.rewrite = rewrite

    await _resume(client, run_id, asked, answers={"speed": {"choice_keys": ["five"]}})
    await _pending_review(client, run_id)

    sources = await _linked(app, run_id, "derived_from")
    assert set(sources["AR-007"]) == {"RAW-002"}
    assert set(sources["AR-008"]) == set(before["AR-001"])
    assert "AR-001" in str(sources["AR-008"]["RAW-001"]), "the link says where it comes from"
    assert set(sources["AR-009"]) == {"RAW-003"}, "a source it names itself is not added to"
    concerns = await _linked(app, run_id, "concerns")
    assert ["AR-002"] in [list(targets) for targets in concerns.values()]
    assert "AR-008 names no source" in await _notes(client, run_id)


async def test_a_requirement_born_of_an_answer_is_not_listed_as_without_a_source(
    client: AsyncClient, flow: _Flow
) -> None:
    def rewrite(draft: dict[str, Any], _issue: dict[str, Any]) -> None:
        request = re.findall(r"\bA-\d+-\d+\b", flow.analyst_read[-1]["directive"])[0]
        draft["analyzed_requirements"] = [
            _requirement("N1", ["AR-001"]),
            _requirement("N2", ["AR-001"]),
        ]
        draft["requests"] = [
            {
                "request": request,
                "action": "applied",
                "items": ["N1"],
                "frame": False,
                "note": "Written in.",
            }
        ]

    _thread_id, run_id = await _start(client, ANALYSIS)
    asked = await _pending(client, run_id)
    flow.rewrite = rewrite

    await _resume(client, run_id, asked, answers={"speed": {"choice_keys": ["five"]}})
    await _pending_review(client, run_id)

    project = (await _run_of(client, run_id))["project_id"]
    coverage = (await client.get(f"{API}/projects/{project}/traceability/coverage")).json()
    gaps = {gap["key"]: gap for gap in coverage["gaps"]}
    assert [item["key"] for item in gaps["no_source"]["items"]] == ["AR-008"]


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
    review_now = await _pending(client, run_id)
    assert review_now["node"] == "checkpoint_analysis", "one round: a new point waits at the review"
    listed = [question["about"]["key"] for question in review_now["questions"]]
    assert "AMB-002" in listed
    assert "AMB-001" not in listed, "what was answered is not asked again"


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
    assert again["node"] == "checkpoint_analysis", "one round: a redo asks nothing again"
    assert "AMB-001" in [question["about"]["key"] for question in again["questions"]]


async def test_a_redo_of_the_analysis_does_not_ask_again_what_was_left_empty(
    client: AsyncClient, flow: _Flow
) -> None:
    """A real run: the user left three points empty at the review, asked for a redo, and was
    stopped by questions about the same three."""
    _thread_id, run_id = await _start(client, ANALYSIS)
    asked = await _pending(client, run_id)
    await _resume(client, run_id, asked)
    review_now = await _pending(client, run_id)
    flow.ask_again = True

    await _resume(client, run_id, review_now, option="reject_reanalyse", feedback="Shorten it.")

    again = await _pending(client, run_id)
    assert again["node"] == "checkpoint_analysis"
    interrupts = (await client.get(f"{API}/runs/{run_id}/interrupts")).json()["items"]
    assert [item["node"] for item in interrupts].count("ask_analysis") == 1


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
    """A fact the code holds, a requirement that cannot be tested, is repaired once. What the
    model finds is a remark that the review lists."""
    flow.spec_issue = "specification"

    _thread_id, run_id = await _start(client, ["checkpoint_spec"])

    review_now = await _pending(client, run_id)
    assert review_now["node"] == "checkpoint_spec"
    ran = await _nodes_run(client, run_id)
    assert ran.count("spec_check") == 2
    assert flow.passes["engineer"] == 2
    assert "The check of the specification passed." in review_now["prompt"]
    assert "remark(s)" in review_now["prompt"]
    listed = [entry["about"]["title"] for entry in review_now["questions"]]
    assert [title for title in listed if title.startswith("A point that stays open")]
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
    run_id, asked, written = await _at_the_open_points(client, flow, "specification")
    first, other = asked["questions"]
    assert asked["purpose"] == "ask"
    assert asked["options"] == []
    assert first["about"]["title"].startswith("A point that stays open")
    assert first["about"]["severity"] == "high"
    assert other["key"] == "other_changes"
    assert flow.passes["engineer"] == written
    ran = await _nodes_run(client, run_id)
    assert ran.count("validator") == 1, "nothing the backlog manager could fix: no second round"

    left = await _resume(client, run_id, asked)

    assert left.status_code == 202, left.text
    run = await _run_of(client, run_id)
    assert (run["status"], run["current_stage"]) == ("succeeded", "done")
    assert run["validation_status"] == "pass", "what the model finds fails nothing by itself"
    assert flow.passes["engineer"] == written, "nothing answered: nothing is written again"


async def test_a_run_that_asks_nothing_says_how_to_go_on(client: AsyncClient, flow: _Flow) -> None:
    flow.final_issue = "specification"
    flow.whole_backlog = True

    thread_id, run_id = await _start(client, [])

    run = await _run_of(client, run_id)
    assert (run["status"], run["validation_status"]) == ("succeeded", "pass")
    thread = (await client.get(f"{API}/threads/{thread_id}/messages")).json()["items"]
    told = thread[-1]["content"]
    assert told.startswith("What you can do next:"), "the run says how to go on"
    assert "\n- A point that stays open" in told
    assert "\n\nTo have them changed, send a message" in told, "a paragraph of its own"


async def test_a_point_answered_after_the_last_check_is_fixed_and_reviewed_again(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.suggestion = "Say that a search answers within two seconds."
    run_id, asked, written = await _at_the_open_points(client, flow, "specification")
    point = asked["questions"][0]
    assert [choice["key"] for choice in point["choices"]] == ["suggested", "other", "dismiss"]
    flow.answers_requests = True

    await _resume(client, run_id, asked, answers={point["key"]: {"choice_keys": ["suggested"]}})

    assert flow.passes["engineer"] > written
    read = flow.directives["engineer"][written]
    assert "Fix it as suggested: Say that a search answers within two seconds." in read
    assert f"(point {point['about']['key']}" in read
    again = await _pending(client, run_id)
    assert again["node"] == "checkpoint_spec", "a changed specification is the user's to approve"
    stories = len(flow.directives.get("backlog", []))
    await _resume(client, run_id, again, option="ok")
    assert "Say that a search answers within two seconds." in flow.directives["backlog"][stories]


async def test_the_step_that_fixes_reads_only_the_points_the_user_answered(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.suggestion = "Two seconds."
    flow.spec_issue = "specification"
    flow.second_issue = True
    _thread_id, run_id = await _start(client, ["checkpoint_spec"])
    review_now = await _pending(client, run_id)
    found = [entry for entry in review_now["questions"] if entry["about"]["key"].startswith("VAL")]
    assert len(found) >= 2, "each open issue is a question of its own"
    point = found[0]
    written = flow.passes["engineer"]
    flow.spec_issue = None
    own = {"choice_keys": ["other"], "text": "Within three seconds."}

    sent = await _resume(client, run_id, review_now, option="not_ok", answers={point["key"]: own})

    assert sent.status_code == 202, "a note is the feedback the option asks for"
    read = flow.directives["engineer"][written]
    assert "Within three seconds." in read
    assert point["about"]["key"] in read
    left = [entry["about"]["key"] for entry in found[1:]]
    assert not [key for key in left if f"- {key} [" in read], "a point left empty is not sent"


async def test_an_approval_takes_no_notes_on_open_points(client: AsyncClient, flow: _Flow) -> None:
    flow.spec_issue = "specification"
    _thread_id, run_id = await _start(client, ["checkpoint_spec"])
    review_now = await _pending(client, run_id)
    point = next(entry for entry in review_now["questions"] if entry["key"].startswith("open_val"))
    noted = {point["key"]: {"choice_keys": ["other"], "text": "Within three seconds."}}

    refused = await _resume(client, run_id, review_now, option="ok", answers=noted)

    assert refused.status_code == 422, refused.text
    assert refused.json()["errors"][0]["field"] == "option"
    assert "an approval does not send them" in refused.json()["errors"][0]["message"]
    assert (await _run_of(client, run_id))["status"] == "interrupted"
    assert (await _resume(client, run_id, review_now, option="ok")).status_code == 202


async def test_the_review_of_the_analysis_lists_its_open_points(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.question_about = None  # the questions before the review are about the open points only
    _thread_id, run_id = await _start(client, ["checkpoint_analysis"])
    review_now = await _pending_review(client, run_id)
    listed = {entry["about"]["key"]: entry for entry in review_now["questions"]}
    assert {"AMB-001", "CONF-001"} <= set(listed)
    assert listed["AMB-001"]["about"]["title"] == "How fast a search answers"
    point = listed["AMB-001"]
    picked = point["choices"][0]

    sent = await _resume(
        client,
        run_id,
        review_now,
        option="reject_reanalyse",
        answers={point["key"]: {"choice_keys": [picked["key"]]}},
    )

    assert sent.status_code == 202, sent.text
    assert (await _issues(client, run_id))["AMB-001"]["status"] == "resolved"
    again = await _pending_review(client, run_id)
    assert "AMB-001" not in [entry["about"]["key"] for entry in again["questions"]]


async def test_points_about_the_backlog_go_to_the_backlog_manager(
    client: AsyncClient, flow: _Flow
) -> None:
    run_id, asked, written = await _at_the_open_points(client, flow, "backlog")
    point = asked["questions"][0]
    stories = flow.passes["backlog"]
    ran = len(await _nodes_run(client, run_id))

    own = {"choice_keys": ["other"], "text": "Split the first story."}
    await _resume(client, run_id, asked, answers={point["key"]: own})

    assert (await _nodes_run(client, run_id))[ran] == "backlog_manager"
    assert flow.passes["engineer"] == written
    assert "Split the first story." in flow.directives["backlog"][stories]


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


class _Checker:
    """A validator that finds two points once, then says nothing new: what it lists stays open
    until it says `fixed`."""

    def __init__(self, fixed: tuple[str, ...] = (), again: str | None = None) -> None:
        # The titles it calls fixed on the passes after the first.
        self.fixed = fixed
        # The title it finds once more as new on the passes after the first.
        self.again = again
        self.first: dict[str, int] = {}
        self.read: list[str] = []

    def __call__(self, system: str, user: str, call_number: int) -> dict[str, Any]:
        previous = _block(user, "previous_issues")
        self.read.append(previous)
        held = {
            str(entry["title"]): str(entry["key"])
            for entry in map(json.loads, re.findall(r"^\{.*\}$", previous, re.MULTILINE))
        }
        found = [] if held else ["The speed has no number", "The booking time is not said"]
        if held and self.again:
            found = [self.again]
        issues = [
            {
                "ref": f"V{call_number}-{number}",
                "title": title,
                "category": "specification",
                "severity": "high",
                "description": f"{title}.",
                "suggestion": "Say two seconds.",
                "user_choices": ["Two seconds", "Five seconds"] if "speed" in title else [],
                "flags": ["REQ-001"],
            }
            for number, title in enumerate(found, start=1)
        ]
        closed = [
            {"issue": key, "status": "fixed", "note": "It is said now."}
            for title, key in held.items()
            if title in self.fixed
        ]
        passed = bool(held) and not issues and len(closed) == len(held)
        return {
            "status": "pass" if passed else "fail",
            "checks": _CHECKS_PASSED,
            "issues": issues,
            "previous": closed,
        }


def _point(asked: dict[str, Any], title: str) -> dict[str, Any]:
    return next(
        entry for entry in asked["questions"] if (entry.get("about") or {}).get("title") == title
    )


async def _items(client: AsyncClient, run_id: str, kind: str) -> list[dict[str, Any]]:
    project = (await _run_of(client, run_id))["project_id"]
    listed = (await client.get(f"{API}/projects/{project}/artifacts")).json()["items"]
    found: list[dict[str, Any]] = []
    for artifact in listed:
        page = await client.get(f"{API}/artifacts/{artifact['id']}/items")
        found += [item for item in page.json()["items"] if item["kind"] == kind]
    return found


async def test_a_repair_that_runs_by_itself_leaves_the_points_the_user_left_empty(
    client: AsyncClient, flow: _Flow
) -> None:
    checker = _Checker()
    flow.ValidatorOutput = checker  # type: ignore[method-assign]
    _thread_id, run_id = await _start(client, ["checkpoint_spec"])
    review_now = await _pending(client, run_id)
    point = _point(review_now, "The speed has no number")
    assert [choice["key"] for choice in point["choices"]] == [
        "choice_1",
        "choice_2",
        "other",
        "dismiss",
    ]
    written = flow.passes["engineer"]

    checker.fixed = ("The speed has no number",)
    picked = {point["key"]: {"choice_keys": ["choice_1"]}}
    await _resume(client, run_id, review_now, option="not_ok", answers=picked)

    again = await _pending(client, run_id)
    while again["node"] == "ask_spec":
        await _resume(client, run_id, again)
        again = await _pending(client, run_id)
    assert "My decision: Two seconds" in flow.directives["engineer"][written]
    assert flow.passes["engineer"] == written + 1, "only what was left is open: no repair"
    assert _point(again, "The booking time is not said"), "it is still the user's to answer"


async def test_a_point_the_user_closes_is_dismissed_and_not_found_again(
    client: AsyncClient, flow: _Flow
) -> None:
    checker = _Checker(again="The speed has no number")
    flow.ValidatorOutput = checker  # type: ignore[method-assign]
    flow.whole_backlog = True
    _thread_id, run_id = await _start(client, ["checkpoint_spec"])
    review_now = await _pending(client, run_id)
    point = _point(review_now, "The speed has no number")

    closed = {point["key"]: {"choice_keys": ["dismiss"]}}
    sent = await _resume(client, run_id, review_now, option="ok", answers=closed)

    assert sent.status_code == 202, "closing a point goes with an approval"
    # The other point was left with the approval: the last check does not ask about it again.
    run = await _run_of(client, run_id)
    assert run["status"] == "succeeded", run["error"]
    speed = sorted(
        (entry["key"], entry["content"]["status"])
        for entry in await _items(client, run_id, "validation_issue")
        if entry["content"]["title"].startswith("The speed")
    )
    # No later pass wrote it again, whether found anew or carried from a second listing.
    assert speed[-1][1] == "dismissed", speed
    assert "a point again that you closed" in await _notes(client, run_id)


async def test_an_assumption_the_user_keeps_is_confirmed_and_not_asked_again(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.question_about = None
    _thread_id, run_id = await _start(client, ["checkpoint_analysis"])
    review_now = await _pending_review(client, run_id)
    assert "not confirmed" in review_now["prompt"]
    point = next(
        entry for entry in review_now["questions"] if entry["about"]["kind"] == "assumption"
    )

    kept = {point["key"]: {"choice_keys": ["keep"]}}
    sent = await _resume(client, run_id, review_now, option="accept", answers=kept)

    assert sent.status_code == 202, sent.text
    found = {
        entry["key"]: entry["content"]["validation_status"]
        for entry in await _items(client, run_id, "assumption")
    }
    assert found[point["about"]["key"]] == "confirmed"


def _engineer_writes(flow: _Flow, change: Any) -> None:
    """Let `change(requirements, pass_number)` alter what the engineer writes."""
    original = flow.EngineerOutput

    def engineer(system: str, user: str, call_number: int) -> dict[str, Any]:
        draft = copy.deepcopy(original(system, user, call_number))
        change(draft["requirements"], flow.passes["engineer"])
        return draft

    flow.EngineerOutput = engineer  # type: ignore[method-assign]


async def _through_the_questions(client: AsyncClient, run_id: str) -> dict[str, Any]:
    asked = await _pending(client, run_id)
    while asked["node"] == "ask_spec":
        await _resume(client, run_id, asked)
        asked = await _pending(client, run_id)
    return asked


async def test_an_approval_alone_is_no_rewrite_of_what_a_point_is_about(
    client: AsyncClient, flow: _Flow
) -> None:
    checker = _Checker()
    flow.ValidatorOutput = checker  # type: ignore[method-assign]
    flow.whole_backlog = True
    _thread_id, run_id = await _start(client, ["checkpoint_spec"])
    review_now = await _pending(client, run_id)
    passes = len(checker.read)

    await _resume(client, run_id, review_now, option="ok")

    # The approval writes a new version of every requirement, with the same words.
    assert len(checker.read) == passes + 1, "judged once: nothing it flags was written again"
    assert "changed_since" not in checker.read[-1]


async def test_a_point_kept_open_over_rewritten_words_is_judged_again_and_marked(
    client: AsyncClient, flow: _Flow
) -> None:
    def rewrite(requirements: list[dict[str, Any]], number: int) -> None:
        if number > 1:
            requirements[0].update(ref="REQ-001", supersedes=[])
        requirements[0]["statement"] = f"The system shall answer a search, as written {number}."

    _engineer_writes(flow, rewrite)
    checker = _Checker()
    flow.ValidatorOutput = checker  # type: ignore[method-assign]
    _thread_id, run_id = await _start(client, ["checkpoint_spec"])
    review_now = await _pending(client, run_id)
    point = _point(review_now, "The speed has no number")
    passes = len(checker.read)

    picked = {point["key"]: {"choice_keys": ["choice_1"]}}
    await _resume(client, run_id, review_now, option="not_ok", answers=picked)
    again = await _through_the_questions(client, run_id)

    asked_twice = [text for text in checker.read[passes:] if "open without describing" in text]
    assert asked_twice, "the check that repeats itself is asked once more"
    described = _point(again, "The booking time is not said")["about"]["description"]
    assert "may be settled already" in described


def _rewrites_the_first(flow: _Flow) -> None:
    """The engineer writes the first requirement in new words on every pass after its first."""

    def rewrite(requirements: list[dict[str, Any]], number: int) -> None:
        if number > 1:
            requirements[0].update(ref="REQ-001", supersedes=[])
        requirements[0]["statement"] = f"The system shall answer a search, as written {number}."

    _engineer_writes(flow, rewrite)


async def test_a_point_a_later_check_finds_is_listed_and_repairs_nothing(
    client: AsyncClient, flow: _Flow
) -> None:
    _rewrites_the_first(flow)
    checker = _Checker()
    flow.ValidatorOutput = checker  # type: ignore[method-assign]
    _thread_id, run_id = await _start(client, ["checkpoint_spec"])
    review_now = await _pending(client, run_id)
    point = _point(review_now, "The speed has no number")
    written = flow.passes["engineer"]
    checker.fixed = ("The speed has no number",)
    checker.again = "A new gap appears"

    picked = {point["key"]: {"choice_keys": ["choice_1"]}}
    await _resume(client, run_id, review_now, option="not_ok", answers=picked)
    again = await _through_the_questions(client, run_id)

    assert flow.passes["engineer"] == written + 1, "the user's choice is the only pass"
    assert "The booking time is not said" not in flow.directives["engineer"][written]
    assert _point(again, "A new gap appears")


async def test_a_finding_of_the_code_that_the_user_closes_does_not_come_back(
    client: AsyncClient, flow: _Flow
) -> None:
    def untestable(requirements: list[dict[str, Any]], _number: int) -> None:
        requirements[0]["acceptance_criteria"] = []

    _engineer_writes(flow, untestable)
    flow.whole_backlog = True
    _thread_id, run_id = await _start(client, ["checkpoint_spec"])
    review_now = await _pending(client, run_id)
    point = next(
        entry
        for entry in review_now["questions"]
        if entry["about"]["title"].endswith("cannot be tested")
    )

    closed = {point["key"]: {"choice_keys": ["dismiss"]}}
    await _resume(client, run_id, review_now, option="ok", answers=closed)

    found = sorted(
        (entry["key"], entry["content"]["status"])
        for entry in await _items(client, run_id, "validation_issue")
        if entry["content"]["title"] == point["about"]["title"]
    )
    assert found[-1] == (point["about"]["key"], "dismissed"), found


@pytest.mark.parametrize("ref", ["ASM-001", "ASM-9"], ids=["under its key", "as a new one"])
async def test_a_confirmed_assumption_stays_confirmed_when_written_again(
    client: AsyncClient, flow: _Flow, ref: str
) -> None:
    flow.question_about = None
    original = flow.AnalystOutput
    first: list[dict[str, Any]] = []

    def analyst(system: str, user: str, call_number: int) -> dict[str, Any]:
        draft = original(system, user, call_number)
        if not first:
            first.extend(copy.deepcopy(draft["assumptions"]))
        else:
            again = {**first[0], "ref": ref, "validation_status": "unverified"}
            draft["assumptions"] = [again]
        return draft

    flow.AnalystOutput = analyst  # type: ignore[method-assign]
    _thread_id, run_id = await _start(client, ["checkpoint_analysis"])
    review_now = await _pending_review(client, run_id)
    by_item = {entry["about"]["key"]: entry for entry in review_now["questions"]}
    issue = review_now["questions"][0]

    await _resume(
        client,
        run_id,
        review_now,
        option="reject_reanalyse",
        answers={
            by_item["ASM-001"]["key"]: {"choice_keys": ["keep"]},
            issue["key"]: {"choice_keys": [issue["choices"][0]["key"]]},
        },
    )

    again = await _pending_review(client, run_id)
    asked = [entry["about"]["title"] for entry in again["questions"]]
    assert by_item["ASM-001"]["about"]["title"] not in asked


async def test_a_correction_of_an_assumption_cannot_go_with_an_approval(
    client: AsyncClient, flow: _Flow
) -> None:
    flow.question_about = None
    _thread_id, run_id = await _start(client, ["checkpoint_analysis"])
    review_now = await _pending_review(client, run_id)
    point = next(
        entry for entry in review_now["questions"] if entry["about"]["kind"] == "assumption"
    )
    corrected = {point["key"]: {"choice_keys": ["other"], "text": "It takes an hour."}}

    refused = await _resume(client, run_id, review_now, option="accept", answers=corrected)

    assert refused.status_code == 422, refused.text
    assert "an approval does not send them" in refused.json()["errors"][0]["message"]
    kept = {point["key"]: {"choice_keys": ["keep"]}}
    sent = await _resume(client, run_id, review_now, option="accept", answers=kept)
    assert sent.status_code == 202, sent.text
