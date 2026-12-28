"""The review brief that an agent leaves for the checkpoint after it."""

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
    REStateUpdate,
)
from khoailanggraph.shared.kernel.node_id import NodeId

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.outputs.review_outputs import (
        ReviewBriefOutput,
    )


def review_for(state: REState, checkpoint: NodeId, output: object) -> REStateUpdate:
    """The state update that keeps what a node wrote for the review after it.

    The brief replaces whatever an earlier round left for that checkpoint, the questions asked
    before the draft included, so that the review reads only what the draft under it says."""
    briefs = dict(state.get("review_briefs", {}).items())
    briefs.pop(checkpoint, None)
    review_output: ReviewBriefOutput | None = getattr(output, "review", None)
    if review_output is not None:
        briefs[checkpoint] = review_output.brief()
    return {"review_briefs": briefs}
