"""One call of the model for the assistant, and the second one that asks for missing words."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import structlog

from khoailanggraph.features.assistant.fallback_answers import ASK_FOR_WORDS
from khoailanggraph.features.assistant.schemas import AssistantDecision

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic import BaseModel

    from khoailanggraph.llm import ChatModel
    from khoailanggraph.llm.usage import UsageHandler

logger = structlog.get_logger(__name__)


async def answered(
    schema: type[BaseModel],
    model: ChatModel,
    messages: Sequence[tuple[str, str]],
    handler: UsageHandler,
) -> object:
    """One structured step of the model, with the usage handler attached to the call.

    The call waits on the provider for seconds, so it runs off the event loop: the other requests
    of the server go on meanwhile.
    """
    bound = model.with_structured_output(schema)
    return await asyncio.to_thread(bound.invoke, messages, config={"callbacks": [handler]})


async def with_words(
    decision: AssistantDecision | None,
    model: ChatModel,
    messages: Sequence[tuple[str, str]],
    handler: UsageHandler,
) -> AssistantDecision | None:
    """The decision with words for the user: the model is asked once more when it gave none.

    The kind that was decided stands whatever comes back, so a failure here never turns an answer
    into a run of the workflow."""
    needs_words = decision is not None and decision.kind != "workflow"  # noqa: PLR2004 - a kind of the schema
    if decision is None or not needs_words or decision.text.strip():
        return decision
    asked = [*messages, ("human", ASK_FOR_WORDS.format(kind=decision.kind))]
    try:
        again = AssistantDecision.model_validate(
            await answered(AssistantDecision, model, asked, handler)
        )
    except Exception as exc:  # noqa: BLE001 - whatever fails here, the kind stands
        logger.warning("assistant gave no words", error=f"{type(exc).__name__}: {str(exc)[:200]}")
        return decision
    return decision.model_copy(update={"text": again.text})
