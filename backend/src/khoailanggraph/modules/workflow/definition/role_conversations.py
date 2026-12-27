"""How a workflow definition writes the conversation of a role and when what a role reads is summed
up, for every workflow: the entries as the file holds them, and the domain objects made of them."""

from __future__ import annotations

from typing import TypedDict

from khoailanggraph.modules.workflow.domain.role_conversation import RoleConversation
from khoailanggraph.modules.workflow.domain.role_memory import SummaryRules
from khoailanggraph.shared.agents.memory import ConversationRules
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind


class SummaryRulesDefinition(TypedDict):
    """When the older part of what a role reads is summed up: the newest tokens that are always
    read word for word, how many tokens before them may wait for the summary, and the version of
    the summary prompt."""

    tail_tokens: int
    summarize_after_tokens: int
    summary_prompt_version: int


class RoleConversationDefinition(TypedDict):
    """The conversation that the steps of a role take turns in, and when its older turns are
    summed up."""

    kind: MemoryScopeKind
    summary: SummaryRulesDefinition


def summary_rules_of(entry: SummaryRulesDefinition | None) -> SummaryRules | None:
    """The rules of a summary as the definition writes them; None when it writes none."""
    if entry is None:
        return None
    return SummaryRules(
        ConversationRules(entry["tail_tokens"], entry["summarize_after_tokens"]),
        entry["summary_prompt_version"],
    )


def role_conversation_of(entry: RoleConversationDefinition) -> RoleConversation:
    """The conversation of a role as the definition writes it."""
    rules = summary_rules_of(entry["summary"])
    if rules is None:
        msg = "a conversation says when it is summed up"
        raise ValueError(msg)
    return RoleConversation(MemoryScopeKind(entry["kind"]), rules)
