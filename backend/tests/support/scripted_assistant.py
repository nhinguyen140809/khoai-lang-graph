"""The assistant on a scripted model that answers what a test asks for, and how a test sends it a
message over the API."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import khoailanggraph.modules.model_access.infrastructure.factory as llm_factory
from support.fake_data import DemoData

if TYPE_CHECKING:
    from httpx import AsyncClient, Response

# What the scripted assistant answers. A test sets it before sending the message.
ANSWER: dict[str, Any] = {"kind": "workflow", "text": "", "commands": []}
# The steps the scripted assistant makes before its answer, and the prompts it was given.
STEPS: list[dict[str, Any]] = []
SEEN: list[str] = []
# The words of the answers the scripted assistant gives when it is asked for one outside a step.
WORDS: list[str] = []
# A test that holds the assistant while it works clears this and sets it to let it go on.
OPEN = threading.Event()
OPEN.set()
# Set once the assistant has been asked and waits for `OPEN`: what is sent from then on was not in
# what it read.
ASKED = threading.Event()
# The number of steps the assistant makes before it waits for `OPEN`.
HOLD = {"after": 0}


class AssistantData(DemoData):
    """The demo dataset, with the assistant answering what the test asked for."""

    @staticmethod
    def AssistantDecision(  # noqa: N802 - the name is the schema the model answers
        system: str, user: str, call_number: int
    ) -> dict[str, Any]:
        return {**ANSWER, "text": WORDS.pop(0)} if WORDS else dict(ANSWER)

    @staticmethod
    def AssistantStep(  # noqa: N802 - the name is the schema the model answers
        system: str, user: str, call_number: int
    ) -> dict[str, Any]:
        """A step of the scripted loop: the queued reads first, then the answer."""
        if len(SEEN) >= HOLD["after"]:
            ASKED.set()
            OPEN.wait(timeout=10)
        SEEN.append(user)
        if STEPS:
            return STEPS.pop(0)
        return {"tool_calls": [], "answer": dict(ANSWER)}


def assistant_replies(**reply: Any) -> Any:
    """Reply to the next messages with this decision, from a model that nothing else reaches. The
    decision fills the field `answer` of the output of the assistant model."""
    ANSWER.clear()
    ANSWER.update({"kind": "workflow", "text": "", "commands": [], **reply})
    STEPS.clear()
    SEEN.clear()
    WORDS.clear()
    HOLD["after"] = 0
    return patch.object(llm_factory, "make_demo_data", lambda _name: AssistantData())


async def send_message(
    client: AsyncClient, thread_id: str, content: str, **headers: Any
) -> Response:
    """Send a message to the thread, with these headers."""
    return await client.post(
        f"/threads/{thread_id}/messages", json={"content": content}, headers=headers
    )
