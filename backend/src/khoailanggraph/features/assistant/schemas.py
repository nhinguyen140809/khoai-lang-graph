"""Shapes of the assistant: what the model answers, and the UI commands that the client receives.

The model answers one structured object that says which of the three things a message is, the words
to show when it does not go to the workflow, and the commands for the client to run. A
command is named by a key of the catalog (`commands.catalog.json`), which says what each one needs
checked; the key is checked against that catalog when the answer is finished, so a new command is a
line in the catalog and not a change here.

A second shape, `AssistantStep`, is how the model asks to read one more thing before answering: the
tools it may name are closed too, so a name it invents fails at validation.

The assistant is given the head of the project and the reads it may make, not the whole project at
once: what it needs it looks at with its tools.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class UiCommand(BaseModel):
    """One thing the client does after the answer, such as opening a document or an item.

    `command` is a key of the catalog. `artifact_id` and `item_id` name a record of the project,
    which the server resolves and checks before the command leaves, as the `needs` of the catalog
    says; the client never receives an id it may not open. `label` is the short phrase the answer
    uses for the command, in the language of the conversation.
    """

    model_config = ConfigDict(extra="forbid")

    command: str
    artifact_id: str | None = None
    item_id: str | None = None
    label: str | None = None


class DecisionKind(StrEnum):
    """Where a message goes."""

    # It changes the requirements work, so the workflow takes it.
    WORKFLOW = "workflow"
    # It is about the app or the project, and is answered.
    GENERAL = "general"
    # It asks for something that the app does not do, and is refused with the reason.
    OUT_OF_SCOPE = "out_of_scope"


class AssistantDecision(BaseModel):
    """What the model decides for one message: the workflow, or an answer of the assistant."""

    model_config = ConfigDict(extra="forbid")

    kind: DecisionKind
    text: str = Field(
        default="",
        description=(
            "The words that the user reads. Required for `general` and `out_of_scope`; for "
            "`out_of_scope` they give the reason of the refusal. Empty only for `workflow`."
        ),
    )
    commands: list[UiCommand] = Field(
        default_factory=list,
        description=(
            "What the client opens after the answer. Required when the user asks to open or to see "
            "something that exists: the words of `text` open nothing. Empty otherwise, also when "
            "`text` only offers to open something."
        ),
    )


# The reads the model may ask for before it answers. Closed, so a name it invents fails here rather
# than reaching a lookup at run time.
ToolName = Literal[
    "project_overview",
    "list_documents",
    "search_items",
    "run_settings",
    "read_item",
    "read_document",
    "latest_run",
    "open_issues",
    "trace_item",
    "coverage_gaps",
    "look_up_term",
    "read_guide",
    "step_info",
    "budget_left",
]


class ToolCall(BaseModel):
    """One use of a tool of the definition to make, and what it is about."""

    model_config = ConfigDict(extra="forbid")

    tool: ToolName
    key: str | None = None


class AssistantStep(BaseModel):
    """One move of the model: the tools to call together, or the answer.

    The calls of a step do not depend on each other, so they cost one call of the model, however
    many there are. A step that names calls and no answer is a use of tools, never a guess;
    `max_reads` of the definition counts every call, across the steps.
    """

    model_config = ConfigDict(extra="forbid")

    tool_calls: list[ToolCall] = Field(default_factory=list)
    answer: AssistantDecision | None = None
