"""What the user decides about an open issue holds, nothing is decided in their name, and the
number of open issues is counted by the server."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import decided
from support.fake_data import DemoData
from test_api_executor import API, _pending, _resume, _send, _thread, app, client
from test_step_requests import _notes

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

__all__ = ["app", "client"]

_CLAIM = "The user chose to keep the sessions free."


class _Analyses(DemoData):
    """The demo analysis, with the resolution of its conflict as a test says and a question about
    its ambiguity at the review."""

    def __init__(self) -> None:
        super().__init__()
        self.resolution: str | None = None
        self.user_words: str | None = None
        self.passes = 0

    def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        draft = dict(DemoData.AnalystOutput(system, user, call_number))
        self.passes += 1
        if self.passes > 1:
            # The pass that writes the answers into the analysis raises nothing new.
            for name in (
                "raw_requirements",
                "analyzed_requirements",
                "latent_needs",
                "assumptions",
                "ambiguity_issues",
                "conflicts",
            ):
                draft[name] = []
            draft["review"] = {"prompt": "Please look at what I found.", "questions": []}
            return draft
        ambiguity = draft["ambiguity_issues"][0]
        if self.resolution is not None:
            conflict = draft["conflicts"][0]
            conflict.update(
                status="resolved", resolution=self.resolution, user_words=self.user_words
            )
        draft["review"] = {
            "prompt": "Please look at what I found.",
            "questions": [
                {
                    "key": "which_reading",
                    "kind": "single_select",
                    "prompt": "Which reading do you mean?",
                    "choices": [
                        {"key": "first", "label": "The first reading"},
                        {"key": "second", "label": "The second reading"},
                    ],
                    "default_choice_keys": ["first"],
                    "issue": ambiguity["ref"],
                }
            ],
        }
        return draft


@pytest.fixture
def analyses() -> Iterator[_Analyses]:
    data = _Analyses()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


async def _issues(client: AsyncClient, run_id: str, kind: str) -> list[dict[str, Any]]:
    run = (await client.get(f"{API}/runs/{run_id}")).json()
    listed = await client.get(f"{API}/projects/{run['project_id']}/items", params={"limit": 200})
    return [item["content"] for item in listed.json()["items"] if item["kind"] == kind]


async def _until(client: AsyncClient, run_id: str, node: str) -> dict[str, Any]:
    review = await _pending(client, run_id)
    while review["node"] != node:
        assert (await _resume(client, run_id, review)).status_code == 202
        review = await _pending(client, run_id)
    return review


async def test_the_answer_of_the_user_closes_the_issue_it_is_about(
    client: AsyncClient, analyses: _Analyses
) -> None:
    thread_id = await _thread(client)
    run_id = (await _send(client, thread_id, ["checkpoint_analysis"]))["run"]["id"]
    asked = await _until(client, run_id, "ask_analysis")

    answered = await _resume(
        client, run_id, asked, answers={"which_reading": {"choice_keys": ["second"]}}
    )
    assert answered.status_code == 202, answered.text
    review = await _until(client, run_id, "checkpoint_analysis")
    assert (await _resume(client, run_id, review, option="accept")).status_code == 202

    (issue, *_) = await _issues(client, run_id, "ambiguity_issue")
    assert issue["status"] == "resolved"
    assert issue["resolution"] == "Your answer: Which reading do you mean? The second reading"


async def test_the_review_starts_with_the_count_of_the_open_issues(
    client: AsyncClient, analyses: _Analyses
) -> None:
    thread_id = await _thread(client)
    run_id = (await _send(client, thread_id, ["checkpoint_analysis"]))["run"]["id"]

    review = await _until(client, run_id, "checkpoint_analysis")

    issues = [
        *await _issues(client, run_id, "ambiguity_issue"),
        *await _issues(client, run_id, "conflict"),
    ]
    still = sum(issue["status"] == "open" for issue in issues)
    assert still >= 1
    expected = (
        "Still open: 0 unclear point(s) and 1 conflict(s). 2 assumption(s) of the analysis are "
        "not confirmed. Please look at what I found."
    )
    assert review["prompt"] == expected


async def test_nothing_is_decided_in_the_name_of_the_user_without_their_words(
    client: AsyncClient, analyses: _Analyses
) -> None:
    analyses.resolution = _CLAIM
    analyses.user_words = "words that nobody said"
    thread_id = await _thread(client)
    run_id = (await _send(client, thread_id, []))["run"]["id"]

    (conflict, *_) = await _issues(client, run_id, "conflict")
    assert (conflict["status"], conflict["resolution"]) == ("open", None)
    assert "nothing you said matches that" in await _notes(client, run_id)


async def test_a_resolution_of_the_stakeholders_stands_as_written(
    client: AsyncClient, analyses: _Analyses
) -> None:
    analyses.resolution = "The mentors agreed to keep the sessions free."
    thread_id = await _thread(client)
    run_id = (await _send(client, thread_id, []))["run"]["id"]

    (conflict, *_) = await _issues(client, run_id, "conflict")
    assert conflict["resolution"] == "The mentors agreed to keep the sessions free."


@pytest.mark.parametrize(
    ("text", "claims"),
    [
        (_CLAIM, True),
        ("You have decided to drop it.", True),
        ("Người dùng đã chọn bản miễn phí.", True),
        ("A reminder is sent after the user confirms the booking.", False),
        ("The student wants free sessions.", False),
    ],
)
def test_a_claim_about_the_user_is_found(text: str, claims: bool) -> None:
    assert decided.claims_the_user(text) is claims


def test_a_quote_counts_only_when_the_user_said_it() -> None:
    said = ["keep it   FREE for students"]

    assert decided.quoted('"Keep it free for students."', said) == "Keep it free for students"
    assert not decided.quoted("charge the mentors", said)
    assert not decided.quoted("keep", said)
