"""A summary written by one call of a model on a summary prompt: the prompt reads the previous
summary as `previous_summary` and the new parts, one line each, as `new_lines`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.shared.agents.chat_messages import UserMessage
from khoailanggraph.shared.agents.memory import Summarizer
from khoailanggraph.shared.agents.model_client import ReasoningMode
from khoailanggraph.shared.files.prompt_files import fill

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.agents.memory import MemoryItem
    from khoailanggraph.shared.agents.model_client import ModelClient


class PromptSummarizer(Summarizer):
    """Writes a summary with one call of `client` on `prompt`, its reasoning off: a summary only
    restates what the parts say, so it needs no reasoning."""

    def __init__(self, client: ModelClient, prompt: str) -> None:
        self._client = client
        self._prompt = prompt

    def summarize(self, previous: str | None, items: Sequence[MemoryItem]) -> str:
        """See the port."""
        text = fill(
            self._prompt,
            {
                "previous_summary": previous or "",
                "new_lines": "\n".join(item.text for item in items),
            },
        )
        return self._client.turn([UserMessage(text)], (), ReasoningMode.OFF).text
