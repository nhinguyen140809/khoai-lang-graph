"""The task brief of a step: one source for what the user and the other steps ask of it.

Each instruction for a step is a directive of the run with the node it is for: a message that the
router sent to the node, the answer of a review that sends the work back, the interviews that the
analyst asks for again, and what a failed validation found. A step is given the directives for its
node that no step of the node received yet. What the earlier steps did comes in a part of its own,
from their recaps, so that the step keeps what was already changed and does not do it a second
time; a run whose steps kept no recap is told the directives received before instead.

What the user decided at a review, and answered to the questions before it, is not a directive:
the step reads it so that it does not ask again.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_recaps import what_you_did
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.ports import (
        ArtifactDirectiveRecord,
        DirectiveSink,
        RecapRecord,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        CheckpointOutcome,
        REState,
    )
    from khoailanggraph.shared.kernel.node_id import NodeId

HANDLED = load_text(GRAPH_PACKAGE, "_handled_directives", 1)


@dataclass(frozen=True)
class TaskBrief:
    """The directives of a run for one node, newest first, the reviews of the run, and the
    recaps of the earlier steps that the step reads, oldest first."""

    new: Sequence[ArtifactDirectiveRecord] = ()
    handled: Sequence[ArtifactDirectiveRecord] = ()
    outcomes: Sequence[CheckpointOutcome] = ()
    recaps: Sequence[RecapRecord] = ()

    @property
    def given(self) -> list[str]:
        """The ids of the directives that this step is the first of its node to receive."""
        return [directive["id"] for directive in self.new]

    def instruction(self, *parts: str) -> str:
        """What the step is asked: `parts` (what the user decided), then its new directives, then
        what the earlier steps did, or else what it was asked before, each once."""
        asked = [*parts, *(directive["instruction"] for directive in self.new)]
        instructions = {directive["id"]: directive["instruction"] for directive in self.handled}
        if recalled := what_you_did(self.recaps, instructions):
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

    def feedback(self, checkpoint: NodeId) -> str:
        """What the user wrote at the latest review of `checkpoint`, when it was not answered by
        itself."""
        for outcome in reversed(self.outcomes):
            if outcome["node"] == checkpoint:
                return outcome["feedback"] if not outcome.get("automatic") else ""
        return ""

    def decisions(self, checkpoint: NodeId) -> str:
        """What the user decided before `checkpoint` goes on, when they answered questions of the
        agent: what they answered at its latest review, and what they answered to the questions
        that were asked before it (the node with `asks_before` of `checkpoint`), in every round of
        the run, each line once. An agent that comes back after a rework reads what the user
        already said, so that it does not ask it again."""
        asks = {
            node_id
            for node_id, spec in latest_definition().graph.nodes().items()
            if spec.get("asks_before") == checkpoint
        }
        lines: list[str] = []
        for outcome in self.outcomes:
            if outcome["node"] not in asks or outcome.get("automatic"):
                continue
            for line in outcome["feedback"].splitlines():
                if line and line not in lines:
                    lines.append(line)
        return instruction_of(self.feedback(checkpoint), "\n".join(lines))


def brief_of(
    node: NodeId,
    state: REState,
    directives: DirectiveSink | None,
    recaps: Sequence[RecapRecord] = (),
) -> TaskBrief:
    """The brief of a step of `node`: the directives of the run that are for the node, and the
    recaps it reads."""
    outcomes = list(state.get("checkpoint_outcomes", []))
    if directives is None:
        return TaskBrief(outcomes=outcomes, recaps=recaps)
    records = [
        record
        for directive_id in reversed(state.get("rework_directives", []))
        if (record := directives.read_directive(directive_id)) is not None
        and record["target_node"] == node
    ]
    return TaskBrief(
        new=[record for record in records if not record["consumed"]],
        handled=[record for record in records if record["consumed"]],
        outcomes=outcomes,
        recaps=recaps,
    )


def instruction_of(*parts: str) -> str:
    """The parts that are not empty, one after the other, each once."""
    return "\n\n".join(dict.fromkeys(part for part in parts if part))
