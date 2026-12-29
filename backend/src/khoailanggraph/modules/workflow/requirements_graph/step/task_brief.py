"""The task brief of a step: one source for what the user and the other steps ask of it.

Each instruction for a step is a directive of the run with the node it is for: a message that the
router sent to the node, the answer of a review that sends the work back, the interviews that the
analyst asks for again, and what a failed validation found. A step is given the directives for its
node that no step of the node received yet. A message of the user goes to one node, the first that
has work to do for it; the steps of the other nodes read it as well, so that each does its own part
of the request. What the earlier steps did comes in a part of its own,
from their recaps, so that the step keeps what was already changed and does not do it a second
time; a run whose steps kept no recap is told the directives received before instead.

What the user decided at a review, and answered to the questions before it, is not a directive:
the step reads it so that it does not ask again. The answers come from the ledger of decisions of
the project, which holds those of every run; a run read without it takes them from its own state.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.application.ports import SummaryScope
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
    run_definition_of,
)
from khoailanggraph.modules.workflow.requirements_graph.step.conversation_memory import recalled
from khoailanggraph.modules.workflow.requirements_graph.step.decision_ledger import ledger_text
from khoailanggraph.modules.workflow.requirements_graph.step.step_recaps import (
    recap_line,
    what_you_did,
)
from khoailanggraph.shared.agents.memory import MemoryItem
from khoailanggraph.shared.files.prompt_files import fill, load_text
from khoailanggraph.shared.kernel.directive_source import DirectiveSource
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.ports import (
        ArtifactDirectiveRecord,
        DecisionLedgerEntry,
        DirectiveSink,
        RecapRecord,
    )
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.application.step_result import ConversationSummary
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        CheckpointOutcome,
        REState,
    )
    from khoailanggraph.shared.kernel.node_id import NodeId

HANDLED = load_text(GRAPH_PACKAGE, "_handled_directives", 1)
MESSAGE_FOR_ANOTHER_STEP = load_text(GRAPH_PACKAGE, "_message_for_another_step", 1)


@dataclass(frozen=True)
class TaskBrief:
    """The directives of a run for one node, newest first, the reviews of the run, and the
    recaps of the earlier steps that the step reads, oldest first."""

    new: Sequence[ArtifactDirectiveRecord] = ()
    handled: Sequence[ArtifactDirectiveRecord] = ()
    outcomes: Sequence[CheckpointOutcome] = ()
    recaps: Sequence[RecapRecord] = ()
    # The summary of the recaps older than `recaps`; empty when the step reads all of them.
    recap_summary: str = ""
    # What the user answered to the questions of the agents in the project, the newest first;
    # None when the run reads no ledger.
    ledger: Sequence[DecisionLedgerEntry] | None = None
    # The messages of the user in the run that the router sent to another node, newest first.
    messages_for_other_nodes: Sequence[ArtifactDirectiveRecord] = ()

    @property
    def given(self) -> list[str]:
        """The ids of the directives that this step is the first of its node to receive."""
        return [directive["id"] for directive in self.new]

    def instruction(self, *parts: str) -> str:
        """What the step is asked: `parts` (what the user decided), then its new directives, then
        the messages of the user that went to another node, then what the earlier steps did, or
        else what it was asked before, each once."""
        asked = [
            *parts,
            *(directive["instruction"] for directive in self.new),
            *(
                fill(
                    MESSAGE_FOR_ANOTHER_STEP,
                    {"target": directive["target_node"], "instruction": directive["instruction"]},
                )
                for directive in self.messages_for_other_nodes
            ),
        ]
        if recalled := what_you_did(self.recaps, self.handled_instructions, self.recap_summary):
            return instruction_of(*asked, recalled)
        done = [
            directive["instruction"]
            for directive in self.handled
            if directive["instruction"] not in asked
        ]
        if not done:
            return instruction_of(*asked)
        lines = "\n".join(f"- {line}" for line in dict.fromkeys(done))
        return instruction_of(*asked, fill(HANDLED, {"handled": lines}))

    @property
    def handled_instructions(self) -> dict[str, str]:
        """The instruction of each directive that an earlier step of the node took in, by id."""
        return {directive["id"]: directive["instruction"] for directive in self.handled}

    def feedback(self, checkpoint: NodeId) -> str:
        """What the user wrote at the latest review of `checkpoint`, when it was not answered by
        itself."""
        for outcome in reversed(self.outcomes):
            if outcome["node"] == checkpoint:
                return outcome["feedback"] if not outcome.get("automatic") else ""
        return ""

    def decisions(self, checkpoint: NodeId) -> str:
        """What the user decided before `checkpoint` goes on: what they wrote at its latest
        review, then every answer of the ledger that still holds. An agent that comes back after
        a rework, or in a later run, reads what the user already said, so that it does not ask
        it again.

        Without a ledger, the answers are what the user answered at the latest review of
        `checkpoint`."""
        if self.ledger is not None:
            return instruction_of(self.user_words(checkpoint), ledger_text(self.ledger))
        return self.feedback(checkpoint)

    def user_words(self, checkpoint: NodeId) -> str:
        """What the user wrote at the latest review of `checkpoint`, without the answers to its
        questions; empty when the review was answered by itself. A step that reads the decisions
        of the user with its tools reads only these words in its instruction."""
        for outcome in reversed(self.outcomes):
            if outcome["node"] == checkpoint:
                if outcome.get("automatic"):
                    return ""
                return outcome.get("user_words", outcome["feedback"])
        return ""


def brief_of(
    node: NodeId,
    state: REState,
    directives: DirectiveSink | None,
    recaps: Sequence[RecapRecord] = (),
    ledger: Sequence[DecisionLedgerEntry] | None = None,
) -> TaskBrief:
    """The brief of a step of `node`: the directives of the run that are for the node, the
    messages of the user that went to another node, the recaps it reads and the ledger of
    decisions of the project."""
    outcomes = list(state.get("checkpoint_outcomes", []))
    if directives is None:
        return TaskBrief(outcomes=outcomes, recaps=recaps, ledger=ledger)
    every = [
        record
        for directive_id in reversed(state.get("rework_directives", []))
        if (record := directives.read_directive(directive_id)) is not None
    ]
    records = [record for record in every if record["target_node"] == node]
    return TaskBrief(
        new=[record for record in records if not record["consumed"]],
        handled=[record for record in records if record["consumed"]],
        outcomes=outcomes,
        recaps=recaps,
        ledger=ledger,
        messages_for_other_nodes=[
            record
            for record in every
            if record["target_node"] != node and record["source"] == DirectiveSource.MESSAGE
        ],
    )


def instruction_of(*parts: str) -> str:
    """The parts that are not empty, one after the other, each once."""
    return "\n\n".join(dict.fromkeys(part for part in parts if part))


def recaps_summed_up(
    brief: TaskBrief, node: NodeId, context: RunContext
) -> tuple[TaskBrief, ConversationSummary | None]:
    """The brief with the older recaps replaced by their summary, when the role of `node` sums
    them up and they pass its limit, and the summary that the step made of them, if any."""
    definition = run_definition_of(context)
    role = definition.graph.role_of(node)
    if role is None or not brief.recaps:
        return brief, None
    rules = definition.roles.memory_of(role).recap_summary
    if rules is None:
        return brief, None
    instructions = brief.handled_instructions
    items = [
        MemoryItem(record["step_id"], recap_line(record, instructions)) for record in brief.recaps
    ]
    scope = SummaryScope(MemoryScopeKind.ROLE_RUN, context.run_id, role)
    memory = recalled(context, role, scope, items, rules, makes_summary=True)
    kept = {item.source_id for item in memory.word_for_word}
    recaps = [record for record in brief.recaps if record["step_id"] in kept]
    return replace(brief, recaps=recaps, recap_summary=memory.summary), memory.made
