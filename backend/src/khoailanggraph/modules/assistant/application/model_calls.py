"""One call of the model for the assistant, and the second one that asks for missing words."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import structlog

from khoailanggraph.modules.assistant.application.answers import AssistantDecision
from khoailanggraph.modules.assistant.domain.decisions import DecisionKind
from khoailanggraph.modules.model_access import ModelCallHooks
from khoailanggraph.modules.usage import UsageTotals
from khoailanggraph.shared.agents.chat_messages import UserMessage
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic import BaseModel

    from khoailanggraph.shared.agents.chat_messages import ChatMessage
    from khoailanggraph.shared.agents.model_client import ModelClient

logger = structlog.get_logger(__name__)

# What the model reads when its answer holds no words.
ASK_FOR_WORDS = load_text(__package__, "_empty_answer", 1)


class MessageCallHooks(ModelCallHooks):
    """Adds up what the calls for one message used. No call is refused: the budget is checked
    before the message is taken."""

    def __init__(self) -> None:
        self.usage = UsageTotals()

    def before_call(self) -> None:
        """Every call is allowed."""

    def on_text(self, text: str) -> None:
        """Nobody watches the answer while it is written."""

    def after_call(self, model_id: str, usage: UsageTotals) -> None:  # noqa: ARG002 - the shape of the hooks
        """Add the call to the sum."""
        self.usage = self.usage.plus(usage)


async def answered[T: BaseModel](
    schema: type[T], model: ModelClient, messages: Sequence[ChatMessage]
) -> T:
    """One structured step of the model.

    The call waits on the provider for seconds, so it runs off the event loop: the other requests
    of the server go on meanwhile.
    """
    return await asyncio.to_thread(model.structured, messages, schema, SCHEMA_SAYS_ALL)


async def with_words(
    decision: AssistantDecision | None, model: ModelClient, messages: Sequence[ChatMessage]
) -> AssistantDecision | None:
    """The decision with words for the user: the model is asked once more when it gave none.

    The kind that was decided stands whatever comes back, so a failure here never turns an answer
    into a run of the workflow."""
    needs_words = decision is not None and decision.kind != DecisionKind.WORKFLOW
    if decision is None or not needs_words or decision.text.strip():
        return decision
    asked = [*messages, UserMessage(fill(ASK_FOR_WORDS, {"kind": decision.kind}))]
    try:
        again = await answered(AssistantDecision, model, asked)
    except Exception as exc:  # noqa: BLE001 - whatever fails here, the kind stands
        logger.warning("assistant gave no words", error=f"{type(exc).__name__}: {str(exc)[:200]}")
        return decision
    return decision.model_copy(update={"text": again.text})
