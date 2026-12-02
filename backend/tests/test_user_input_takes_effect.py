"""What the user answers, writes and asks reaches the step that does the work, proven over HTTP.

Each test follows one input from the request that carries it to the prompt of the agent that has to
act on it.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.features.runs.executor import RunWalker
from support.api_helpers import TASK
from support.fake_data import DemoData
from test_api_executor import API, _pending, _resume, _send, _thread, app, client

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

    from khoailanggraph.features.threads.models import MessageRow

__all__ = ["app", "client"]

_ROUTED = "Adapt the specification to the new message from the user."


def _block(prompt: str, tag: str) -> str:
    found = re.findall(rf"<{tag}>\n(.*?)\n?</{tag}>", prompt, flags=re.DOTALL)
    return str(found[-1]) if found else ""


class _Reading(DemoData):
    """The scripted model, which keeps what each agent was told."""

    def __init__(self) -> None:
        super().__init__()
        self.read: dict[str, list[str]] = {"engineer": [], "analyst": [], "validator": []}
        self.routes: list[str] = []
        self.routed: list[str] = []
        self.router_failures = 0

    def EngineerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.read["engineer"].append(_block(user, "directive"))
        return dict(DemoData.EngineerOutput(system, user, call_number))

    def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.read["analyst"].append(_block(user, "directive"))
        draft = dict(DemoData.AnalystOutput(system, user, call_number))
        draft["review"] = {
            "prompt": "Please check the analysis.",
            "options": [],
            "questions": [
                {
                    "key": "playback",
                    "kind": "single_select",
                    "prompt": "Where should a video play?",
                    "choices": [
                        {"key": "inside", "label": "Inside the app"},
                        {"key": "outside", "label": "In the service that has it"},
                    ],
                    "default_choice_keys": ["inside"],
                    "issue": "B1",
                }
            ],
        }
        return draft

    def IntentDirectiveOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        routed = dict(DemoData.IntentDirectiveOutput(system, user, call_number))
        messages = _block(user, "messages")
        self.routed.append(messages)
        later = TASK not in messages  # the message that opens the project asks for nothing
        if later and self.router_failures:
            self.router_failures -= 1
            msg = "the gateway did not answer"
            raise RuntimeError(msg)
        if later and self.routes:
            routed["instruction"] = self.routes.pop(0)
        return routed

    def ValidatorOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.read["validator"].append(_block(user, "decisions"))
        return dict(DemoData.ValidatorOutput(system, user, call_number))


@pytest.fixture
def reading() -> Iterator[_Reading]:
    data = _Reading()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


async def test_a_message_after_a_review_with_feedback_reaches_the_step_it_is_routed_to(
    client: AsyncClient, reading: _Reading
) -> None:
    """The engineer read the feedback of an earlier review in place of the instruction for a
    message the user sent afterwards."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    first = await _pending(client, run["id"])
    answered = await _resume(
        client, run["id"], first, option="not_ok", feedback="Name the booking window."
    )
    assert answered.status_code == 202
    second = await _pending(client, run["id"])
    sent = await client.post(
        f"{API}/threads/{thread_id}/messages", json={"content": "Also work offline."}
    )
    assert sent.json()["message"]["delivery"] == "pending"

    assert (await _resume(client, run["id"], second, option="ok")).status_code == 202

    asked_again, after_the_message = reading.read["engineer"][2:4]
    assert "Name the booking window." in asked_again
    assert after_the_message.startswith(_ROUTED)


async def test_a_new_analysis_reads_what_the_user_answered_about_it(
    client: AsyncClient, reading: _Reading
) -> None:
    """The analyst sent back by the review did not read the answers given before that review."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["ask_analysis", "checkpoint_analysis"]))["run"]
    asked = await _pending(client, run["id"])
    key = asked["questions"][0]["key"]
    answered = await _resume(client, run["id"], asked, answers={key: {"choice_keys": ["outside"]}})
    assert answered.status_code == 202, answered.text
    review = await _pending(client, run["id"])

    again = await _resume(
        client, run["id"], review, option="reject_reanalyse", feedback="Look at privacy again."
    )

    assert again.status_code == 202, again.text
    second = reading.read["analyst"][-1]
    assert "In the service that has it" in second
    assert "Look at privacy again." in second


async def test_the_validator_reads_what_the_user_wrote_and_asked(
    client: AsyncClient, reading: _Reading
) -> None:
    """The validator read only the answers to questions, so what the user wrote at a review or
    asked in a message could be sent back as missing or without a source."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    first = await _pending(client, run["id"])
    await _resume(client, run["id"], first, option="not_ok", feedback="Leave payments out.")
    second = await _pending(client, run["id"])
    await client.post(f"{API}/threads/{thread_id}/messages", json={"content": "Also work offline."})
    await _resume(client, run["id"], second, option="ok")
    third = await _pending(client, run["id"])

    assert (await _resume(client, run["id"], third, option="ok")).status_code == 202

    read = reading.read["validator"][-1].splitlines()
    assert "- Leave payments out." in read
    assert f"- {_ROUTED}" in read


async def test_a_second_message_does_not_take_the_place_of_the_first(
    client: AsyncClient, reading: _Reading
) -> None:
    """Only the newest directive was read, so an earlier message was lost once another came."""
    reading.routes = ["Work offline too.", "Add a dark mode."]
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    first = await _pending(client, run["id"])
    await client.post(f"{API}/threads/{thread_id}/messages", json={"content": "Offline."})
    await _resume(client, run["id"], first, option="ok")
    second = await _pending(client, run["id"])
    await client.post(f"{API}/threads/{thread_id}/messages", json={"content": "Dark mode."})

    assert (await _resume(client, run["id"], second, option="ok")).status_code == 202

    last = reading.read["engineer"][-1]
    assert "Work offline too." in last
    assert "Add a dark mode." in last


async def test_messages_left_by_a_run_are_all_read_by_the_run_they_start(
    client: AsyncClient, reading: _Reading
) -> None:
    """The run that pending messages start read only the first of them; the others were marked as
    having started it and were never read."""
    waiting = RunWalker._pending_messages

    def only_when_the_run_is_over(walker: RunWalker) -> list[MessageRow]:
        return waiting(walker) if walker.run.status == "succeeded" else []

    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    review = await _pending(client, run["id"])
    for content in ("Work offline.", "Add a dark mode."):
        await client.post(f"{API}/threads/{thread_id}/messages", json={"content": content})

    with patch.object(RunWalker, "_pending_messages", only_when_the_run_is_over):
        # The rework after the validation is reviewed too: answer until the run is over.
        while (await client.get(f"{API}/runs/{run['id']}")).json()["status"] == "interrupted":
            review = await _pending(client, run["id"])
            assert (await _resume(client, run["id"], review, option="ok")).status_code == 202

    assert reading.routed[-1].splitlines() == ["1. Work offline.", "2. Add a dark mode."]


async def test_a_retry_of_the_step_that_reads_messages_reads_them_again(
    client: AsyncClient, reading: _Reading
) -> None:
    """The retry of an intent router step in the middle of a run had no message to read."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    review = await _pending(client, run["id"])
    await client.post(f"{API}/threads/{thread_id}/messages", json={"content": "Work offline."})
    reading.router_failures = 3  # every attempt of the step
    await _resume(client, run["id"], review, option="ok")
    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    failed = steps["items"][-1]
    assert (failed["node"], failed["status"]) == ("intent_router", "failed")

    reading.routed.clear()

    retry = await client.post(f"{API}/runs/{run['id']}/retry", json={"from_step_id": failed["id"]})

    assert retry.status_code == 202, retry.text
    assert reading.routed == ["1. Work offline."], retry.json()
