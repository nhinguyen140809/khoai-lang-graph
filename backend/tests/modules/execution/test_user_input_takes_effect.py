"""What the user answers, writes and asks reaches the step that does the work, proven over HTTP.

Each test follows one input from the request that carries it to the prompt of the agent that has to
act on it.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

import khoailanggraph.modules.model_access.infrastructure.factory as llm_factory
from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
from support.api_helpers import TASK
from support.api_runs import (
    app,
    client,
    open_thread,
    pending_interrupt,
    resume_run,
    send_task,
)
from support.fake_data import DemoData

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

    from khoailanggraph.modules.threads import ThreadMessage

__all__ = ["app", "client"]

_ROUTED = "Adapt the specification to the new message from the user."


def _block(prompt: str, tag: str) -> str:
    found = re.findall(rf"<{tag}>\n(.*?)\n?</{tag}>", prompt, flags=re.DOTALL)
    return str(found[-1]) if found else ""


class _Reading(DemoData):
    """The scripted model, which keeps what each agent was told."""

    def __init__(self) -> None:
        super().__init__()
        self.read: dict[str, list[str]] = {"engineer": [], "analyst": [], "backlog": []}
        self.engineer_rules = ""
        self.routes: list[str] = []
        self.routed: list[str] = []
        # What the router read of the decisions of the user, one entry per call.
        self.decided: list[str] = []
        self.router_failures = 0

    def EngineerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.engineer_rules = system
        self.read["engineer"].append(_block(user, "directive"))
        return dict(DemoData.EngineerOutput(system, user, call_number))

    def BacklogOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.read["backlog"].append(_block(user, "directive"))
        return dict(DemoData.BacklogOutput(system, user, call_number))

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
                }
            ],
        }
        return draft

    def IntentDirectiveOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        routed = dict(DemoData.IntentDirectiveOutput(system, user, call_number))
        messages = _block(user, "messages")
        self.routed.append(messages)
        self.decided.append(_block(user, "decisions"))
        later = TASK not in messages  # the message that opens the project asks for nothing
        if later and self.router_failures:
            self.router_failures -= 1
            msg = "the gateway did not answer"
            raise RuntimeError(msg)
        if later and self.routes:
            routed["instruction"] = self.routes.pop(0)
        return routed


@pytest.fixture
def reading() -> Iterator[_Reading]:
    data = _Reading()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data


async def test_a_message_after_a_review_with_feedback_reaches_the_step_it_is_routed_to(
    client: AsyncClient, reading: _Reading
) -> None:
    """The engineer read the feedback of an earlier review in place of the instruction for a
    message the user sent afterwards."""
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_spec"]))["run"]
    first = await pending_interrupt(client, run["id"])
    answered = await resume_run(
        client, run["id"], first, option="not_ok", feedback="Name the booking window."
    )
    assert answered.status_code == 202
    second = await pending_interrupt(client, run["id"])
    sent = await client.post(
        f"/threads/{thread_id}/messages", json={"content": "Also work offline."}
    )
    assert sent.json()["message"]["delivery"] == "pending"

    assert (await resume_run(client, run["id"], second, option="ok")).status_code == 202

    asked_again, after_the_message = reading.read["engineer"][-2:]
    assert "Name the booking window." in asked_again
    assert _ROUTED in after_the_message


async def test_what_a_step_received_before_comes_after_what_is_new_and_as_done(
    client: AsyncClient, reading: _Reading
) -> None:
    """A step that ran again read the feedback of an earlier review as if it were new. It reads
    it now in the recap of the earlier step that took it in."""
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_spec"]))["run"]
    first = await pending_interrupt(client, run["id"])
    await resume_run(client, run["id"], first, option="not_ok", feedback="Name the booking window.")
    second = await pending_interrupt(client, run["id"])
    await client.post(f"/threads/{thread_id}/messages", json={"content": "Also work offline."})

    await resume_run(client, run["id"], second, option="ok")

    after_the_message = reading.read["engineer"][-1]
    done = after_the_message.index("What the earlier steps did")
    assert after_the_message.index(_ROUTED) < done < after_the_message.index("Name the booking")
    directives = (await client.get(f"/runs/{run['id']}/directives")).json()["items"]
    steps = (await client.get(f"/runs/{run['id']}/steps", params={"limit": 200})).json()
    node_of = {step["id"]: step["node"] for step in steps["items"]}
    feedback = next(entry for entry in directives if entry["source"] == "review_feedback")
    assert node_of[feedback["consumed_by_step_id"]] == "requirement_engineer"


async def test_what_a_failed_validation_found_reaches_both_steps_that_write_again(
    client: AsyncClient, reading: _Reading
) -> None:
    """The issues reached the steps through the validation report in the state, which a later run
    read again as if they were new."""
    run = (await send_task(client, await open_thread(client), []))["run"]

    assert run["status"] == "succeeded", run
    found = "No user story inherits measurable acceptance criteria"
    assert found in reading.read["engineer"][-1]
    assert found in reading.read["backlog"][-1]
    directives = (await client.get(f"/runs/{run['id']}/directives")).json()["items"]
    told = sorted(entry["target_node"] for entry in directives if entry["source"] == "validation")
    assert told == ["backlog_manager", "requirement_engineer"]


async def test_feedback_about_a_missing_item_comes_with_the_rule_for_it(
    client: AsyncClient, reading: _Reading
) -> None:
    """The feedback of a review goes to the agent without the router, which would have asked."""
    run = (await send_task(client, await open_thread(client), ["checkpoint_spec"]))["run"]
    review = await pending_interrupt(client, run["id"])
    feedback = "Change REQ-099 to 5 seconds."

    answered = await resume_run(client, run["id"], review, option="not_ok", feedback=feedback)

    assert answered.status_code == 202, answered.text
    assert feedback in reading.read["engineer"][-1]
    assert "## What the user refers to" in reading.engineer_rules


async def test_a_new_analysis_reads_what_the_user_answered_about_it(
    client: AsyncClient, reading: _Reading
) -> None:
    """The analyst sent back by the review did not read the answers given before that review."""
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["ask_analysis", "checkpoint_analysis"]))["run"]
    asked = await pending_interrupt(client, run["id"])
    key = asked["questions"][0]["key"]
    answered = await resume_run(
        client, run["id"], asked, answers={key: {"choice_keys": ["outside"]}}
    )
    assert answered.status_code == 202, answered.text
    review = await pending_interrupt(client, run["id"])

    again = await resume_run(
        client, run["id"], review, option="reject_reanalyse", feedback="Look at privacy again."
    )

    assert again.status_code == 202, again.text
    second = reading.read["analyst"][-1]
    assert "In the service that has it" in second
    assert "Look at privacy again." in second


async def test_a_later_run_reads_what_the_user_answered_in_an_earlier_one(
    client: AsyncClient, reading: _Reading
) -> None:
    """An answer lived in the state of its run, so the next run of the project asked it again."""
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["ask_analysis"]))["run"]
    asked = await pending_interrupt(client, run["id"])
    key = asked["questions"][0]["key"]
    await resume_run(client, run["id"], asked, answers={key: {"choice_keys": ["outside"]}})
    assert (await client.get(f"/runs/{run['id']}")).json()["status"] == "succeeded"

    await client.post(f"/threads/{thread_id}/messages", json={"content": "Add a dark mode."})

    assert reading.decided[-1] == f"- {key}: Where should a video play? In the service that has it"


async def test_a_second_message_does_not_take_the_place_of_the_first(
    client: AsyncClient, reading: _Reading
) -> None:
    """Only the newest directive was read, so an earlier message was lost once another came."""
    reading.routes = ["Work offline too.", "Add a dark mode."]
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_spec"]))["run"]
    first = await pending_interrupt(client, run["id"])
    await client.post(f"/threads/{thread_id}/messages", json={"content": "Offline."})
    await resume_run(client, run["id"], first, option="ok")
    second = await pending_interrupt(client, run["id"])
    await client.post(f"/threads/{thread_id}/messages", json={"content": "Dark mode."})

    assert (await resume_run(client, run["id"], second, option="ok")).status_code == 202

    last = reading.read["engineer"][-1]
    assert "Work offline too." in last
    assert "Add a dark mode." in last


async def test_messages_left_by_a_run_are_all_read_by_the_run_they_start(
    client: AsyncClient, reading: _Reading
) -> None:
    """The run that pending messages start read only the first of them; the others were marked as
    having started it and were never read."""
    waiting = RunWalk.pending_messages  # the walk reads them at each step

    def only_when_the_run_is_over(walker: RunWalk) -> list[ThreadMessage]:
        return waiting(walker) if walker.run.status == "succeeded" else []

    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_spec"]))["run"]
    review = await pending_interrupt(client, run["id"])
    for content in ("Work offline.", "Add a dark mode."):
        await client.post(f"/threads/{thread_id}/messages", json={"content": content})

    with patch.object(RunWalk, "pending_messages", only_when_the_run_is_over):
        # The rework after the validation is reviewed too: answer until the run is over.
        while (await client.get(f"/runs/{run['id']}")).json()["status"] == "interrupted":
            review = await pending_interrupt(client, run["id"])
            assert (await resume_run(client, run["id"], review, option="ok")).status_code == 202

    assert reading.routed[-1].splitlines() == ["1. Work offline.", "2. Add a dark mode."]


async def test_a_retry_of_the_step_that_reads_messages_reads_them_again(
    client: AsyncClient, reading: _Reading
) -> None:
    """The retry of an intent router step in the middle of a run had no message to read."""
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_spec"]))["run"]
    review = await pending_interrupt(client, run["id"])
    await client.post(f"/threads/{thread_id}/messages", json={"content": "Work offline."})
    reading.router_failures = 3  # every attempt of the step
    await resume_run(client, run["id"], review, option="ok")
    steps = (await client.get(f"/runs/{run['id']}/steps", params={"limit": 200})).json()
    failed = steps["items"][-1]
    assert (failed["node"], failed["status"]) == ("intent_router", "failed")

    reading.routed.clear()

    retry = await client.post(f"/runs/{run['id']}/retry", json={"from_step_id": failed["id"]})

    assert retry.status_code == 202, retry.text
    assert reading.routed == ["1. Work offline."], retry.json()
