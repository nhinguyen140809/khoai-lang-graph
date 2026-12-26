"""A thread with a run of the work and a reply of the assistant at once: each takes only the
messages that wait for it."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from dependency_injector import providers

from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.execution.infrastructure.executor import RunExecutor
from khoailanggraph.modules.runs.adapters import RunExecutionMode
from support.api_runs import app, client, open_thread, pending_interrupt, resume_run, send_task
from support.scripted_assistant import ASKED, OPEN, assistant_replies, send_message

__all__ = ["app", "client"]

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import FastAPI
    from httpx import AsyncClient

_FINISHED = {"succeeded", "failed", "cancelled"}


async def _wait_until(check: Callable[[], Awaitable[bool]]) -> None:
    for _ in range(200):
        if await check():
            return
        await asyncio.sleep(0.05)
    msg = "the condition did not come true"
    raise AssertionError(msg)


async def _message(client: AsyncClient, thread_id: str, message_id: str) -> dict[str, Any]:
    items = (await client.get(f"/threads/{thread_id}/messages")).json()["items"]
    return next(dict(item) for item in items if item["id"] == message_id)


async def test_a_question_that_waits_for_the_assistant_is_not_taken_by_the_run_of_the_work(
    app: FastAPI, client: AsyncClient
) -> None:
    container_of(app).executor.override(providers.Object(RunExecutor(RunExecutionMode.BACKGROUND)))
    thread_id = await open_thread(client)
    with assistant_replies(kind="workflow"):
        await send_task(client, thread_id, ["checkpoint_spec"])
        work: dict[str, Any] = {}

        async def work_waits_for_review() -> bool:
            runs = (await client.get(f"/threads/{thread_id}/runs")).json()["items"]
            waiting = [run for run in runs if run["status"] == "interrupted"]
            work.update(waiting[0] if waiting else {})
            return bool(waiting)

        await _wait_until(work_waits_for_review)
    review = await pending_interrupt(client, work["id"])
    OPEN.clear()
    ASKED.clear()
    try:
        with assistant_replies(kind="general", text="Read the interviews first."):
            first = (await send_message(client, thread_id, "Which document first?")).json()
            assert await asyncio.to_thread(ASKED.wait, 10), "the first question is being answered"
            second = (await send_message(client, thread_id, "And which one after that?")).json()
            assert second["run"]["id"] == first["run"]["id"], "it waits for the assistant"

            assert (await resume_run(client, work["id"], review, option="ok")).status_code == 202

            async def work_stops_again() -> bool:
                run = (await client.get(f"/runs/{work['id']}")).json()
                if run["status"] in _FINISHED:
                    return True
                asked = (
                    await client.get(f"/runs/{work['id']}/interrupts", params={"status": "pending"})
                ).json()["items"]
                return bool(asked) and asked[0]["id"] != review["id"]

            await _wait_until(work_stops_again)
            waiting = await _message(client, thread_id, second["message"]["id"])

            assert (waiting["delivery"], waiting["run_id"]) == ("pending", first["run"]["id"])
    finally:
        OPEN.set()
