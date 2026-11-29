"""A request to interview someone again asks them, and is not told as done when it did not."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from support.fake_data import DemoData
from test_api_executor import API, app, client
from test_step_requests import _ask, _Model, _project, _said

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

__all__ = ["app", "client"]

_REQUEST = "Ask the second person again."
_QUESTION = "What happens on the day a session is cancelled?"


class _Interviews(_Model):
    """A router that sends a later message to the interviewer for the interviewees a test names,
    and an interviewer that, held to ask, asks as a test says."""

    def __init__(self) -> None:
        super().__init__()
        self.target = "interviewer"
        self.instruction = _REQUEST
        self.names: list[str] = []
        self.gives_in = True
        # The analysis claims that it carried the request out, whatever the interviews did.
        self.answers["analyst"] = {"action": "applied", "frame": True, "note": "Asked again."}
        self.reanalysed = False

    def IntentDirectiveOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        routed = super().IntentDirectiveOutput(system, user, call_number)
        if routed["instruction"] == _REQUEST:
            routed["ask_again"] = self.names
            self.reanalysed = True
        return routed

    def InterviewerTurnOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        turn = dict(DemoData.InterviewerTurnOutput(system, user, call_number))
        if self.gives_in and "has not been asked anything this time" in user:
            turn.update(question=_QUESTION, stop=False, question_kind="follow_up")
        return turn

    def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        draft = super().AnalystOutput(system, user, call_number)
        if self.reanalysed:
            draft["summary"] = "The interviews were read again."
        return draft


@pytest.fixture
def interviews() -> Iterator[_Interviews]:
    data = _Interviews()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


async def _asked(client: AsyncClient) -> dict[str, tuple[str, int]]:
    """The name of each interviewee and how often they were asked the new question, by key."""
    project = (await client.get(f"{API}/projects")).json()["items"][0]
    listed = await client.get(f"{API}/projects/{project['id']}/items", params={"limit": 200})
    items = listed.json()["items"]
    found: dict[str, tuple[str, int]] = {}
    for item in items:
        if item["kind"] != "persona":
            continue
        count = sum(
            1
            for message in items
            if message["kind"] == "interview_message"
            and message["content"]["content"] == _QUESTION
            and message["key"].startswith(f"{item['key']}#")
        )
        found[item["key"]] = (item["content"]["name"], count)
    return found


async def test_only_the_interviewee_the_user_names_is_asked_again(
    client: AsyncClient, interviews: _Interviews
) -> None:
    thread_id = await _project(client)
    second = sorted(await _asked(client))[1]
    interviews.names = [second]

    await _ask(client, thread_id, _REQUEST)

    counts = {key: count for key, (_name, count) in (await _asked(client)).items()}
    assert counts == {key: int(key == second) for key in counts}
    assert "not interviewed again" not in await _said(client, thread_id)


async def test_a_request_to_interview_someone_is_open_until_they_are_asked(
    client: AsyncClient, interviews: _Interviews
) -> None:
    thread_id = await _project(client)
    key, (name, _count) = sorted((await _asked(client)).items())[1]
    interviews.names = [key]
    interviews.gives_in = False

    await _ask(client, thread_id, _REQUEST)

    said = await _said(client, thread_id)
    assert f'Still open, {name} not interviewed again: "{_REQUEST}"' in said
    assert f'Applied: "{_REQUEST}"' not in said


async def test_a_round_that_asks_nothing_is_not_told_as_done(
    client: AsyncClient, interviews: _Interviews
) -> None:
    thread_id = await _project(client)
    interviews.gives_in = False

    await _ask(client, thread_id, _REQUEST)

    said = await _said(client, thread_id)
    assert f'Still open, no interview question was asked for it: "{_REQUEST}"' in said


async def test_a_round_that_comes_back_to_an_interview_asks_before_it_ends(
    client: AsyncClient, interviews: _Interviews
) -> None:
    thread_id = await _project(client)

    await _ask(client, thread_id, _REQUEST)

    assert all(count == 1 for _name, count in (await _asked(client)).values())
