"""What a step reads of a long conversation, or of many recaps: the summary of the older part, and
the newest part word for word.

A step that makes the summary hands it in with its result, so it is saved with the step and lost
with it. The summary is written by the model of the role, with its reasoning off, on the summary
prompt of the kind of conversation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.application.step_result import ConversationSummary
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.shared.agents.chat_messages import UserMessage
from khoailanggraph.shared.agents.memory import (
    MemoryItem,
    Summarizer,
    brought_up_to_date,
    conversation_view,
)
from khoailanggraph.shared.agents.model_client import ReasoningMode
from khoailanggraph.shared.files.prompt_files import fill, load_text
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.application.ports import SummaryScope
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.domain.role_memory import SummaryRules
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.kernel.agent_role import AgentRole

# The summary prompt of each kind of conversation that a step reads.
SUMMARY_PROMPTS: Mapping[MemoryScopeKind, str] = {
    MemoryScopeKind.INTERVIEW: "_interview_summary",
    MemoryScopeKind.ROLE_RUN: "_recap_summary",
}


class PromptSummarizer(Summarizer):
    """Writes a summary with one call of a model on a summary prompt, which reads the previous
    summary and the new lines."""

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


@dataclass(frozen=True)
class RecalledConversation:
    """What a step reads of a conversation: the summary of its older part (empty without one), the
    parts it reads word for word, and the summary that the step made, if it made one."""

    summary: str
    word_for_word: Sequence[MemoryItem]
    made: ConversationSummary | None = None


def recalled(  # noqa: PLR0913 - what a reading of a conversation depends on
    context: RunContext,
    role: AgentRole,
    scope: SummaryScope,
    items: Sequence[MemoryItem],
    rules: SummaryRules,
    *,
    makes_summary: bool,
) -> RecalledConversation:
    """What `role` reads of the conversation `items`, oldest first. With `makes_summary`, the
    parts that are due are summed up now; otherwise the step reads every part after the latest
    summary word for word. Without summaries in the run, every part is read word for word."""
    if context.memory_summaries is None:
        return RecalledConversation("", items)
    client = context.client_of(role)
    latest = context.memory_summaries.latest_summary(scope)
    view = conversation_view(items, latest, rules.conversation, client.token_estimator)
    made = None
    if makes_summary:
        prompt = load_text(GRAPH_PACKAGE, SUMMARY_PROMPTS[scope.kind], rules.prompt_version)
        made = brought_up_to_date(view, PromptSummarizer(client, prompt))
    if made is None:
        return RecalledConversation(
            "" if view.summary is None else view.summary.content, view.after_summary
        )
    return RecalledConversation(
        made.content,
        view.recent,
        ConversationSummary(scope, made, client.model_id, rules.prompt_version),
    )
