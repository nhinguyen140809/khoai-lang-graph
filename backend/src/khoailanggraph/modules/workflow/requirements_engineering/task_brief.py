"""The task brief of a step: one source for what the user and the other steps ask of it.

Each instruction for a step is a directive of the run with the node it is for: a message that the
router sent to the node, the answer of a review that sends the work back, the interviews that the
analyst asks for again, and what a failed validation found. A step is given the directives for its
node that no step of the node received yet. Those it received before in the run come in a part of
their own, so that the step keeps what it already changed and does not do it a second time.

What the user decided at a review, and answered to the questions before it, is not a directive:
the step reads it so that it does not ask again.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_engineering.definition import latest_definition
from khoailanggraph.shared.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.ports import (
        ArtifactDirectiveRecord,
        DirectiveSink,
    )
    from khoailanggraph.modules.workflow.domain.node_id import NodeId
    from khoailanggraph.modules.workflow.requirements_engineering.state import (
        CheckpointOutcome,
        REState,
    )

PROMPTS_PACKAGE = "khoailanggraph.modules.workflow.requirements_engineering"
HANDLED = load_text(PROMPTS_PACKAGE, "_handled_directives", 1)


@dataclass(frozen=True)
class TaskBrief:
    """The directives of a run for one node, newest first, and the reviews of the run."""

    new: Sequence[ArtifactDirectiveRecord] = ()
    handled: Sequence[ArtifactDirectiveRecord] = ()
    outcomes: Sequence[CheckpointOutcome] = ()

    @property
    def given(self) -> list[str]:
        """The ids of the directives that this step is the first of its node to receive."""
        return [directive["id"] for directive in self.new]

    def instruction(self, *parts: str) -> str:
        """What the step is asked: `parts` (what the user decided), then its new directives, then
        what it was asked before, each once."""
        asked = [*parts, *(directive["instruction"] for directive in self.new)]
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


def brief_of(node: NodeId, state: REState, directives: DirectiveSink | None) -> TaskBrief:
    """The brief of a step of `node`: the directives of the run that are for the node."""
    outcomes = list(state.get("checkpoint_outcomes", []))
    if directives is None:
        return TaskBrief(outcomes=outcomes)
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
    )


def instruction_of(*parts: str) -> str:
    """The parts that are not empty, one after the other, each once."""
    return "\n\n".join(dict.fromkeys(part for part in parts if part))
