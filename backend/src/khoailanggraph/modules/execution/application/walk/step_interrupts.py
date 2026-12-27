"""The interrupts that the steps of a walk keep: one that waits for the user when a step asks, and
the answer that a checkpoint gave at once when the run does not stop there."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules import workflow
from khoailanggraph.modules.runs import ReviewRequest
from khoailanggraph.modules.workflow import QuestionSource
from khoailanggraph.shared.kernel.run_event_type import RunEventType

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from uuid import UUID

    from khoailanggraph.modules.execution.application.walk.graph_walker import NodeReturn
    from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
    from khoailanggraph.modules.runs import RunStep
    from khoailanggraph.modules.workflow import DecisionRequest


def ask_user(walk: RunWalk, step: RunStep, request: DecisionRequest) -> UUID:
    """Keep an interrupt of `step` that waits for the user with what `request` asks, tell it, and
    return its id."""
    review = _review_request(
        walk,
        step,
        prompt=request.prompt,
        options=request.options,
        questions=request.questions,
        review_artifacts=request.review_artifacts,
    )
    interrupt_id = walk.interrupts.ask(review)
    walk.journal.tell(
        RunEventType.INTERRUPT,
        {
            "node": step.node,
            "step_id": str(step.id),
            "payload": {
                "interrupt_id": str(interrupt_id),
                "prompt": review.prompt,
                "options": list(request.options),
                "questions": [
                    {"source": QuestionSource.DEFINITION, **question}
                    for question in request.questions
                ],
                "review_artifacts": list(request.review_artifacts),
            },
        },
    )
    return interrupt_id


def record_automatic_outcomes(walk: RunWalk, step: RunStep, returned: NodeReturn) -> None:
    """Keep the answer that a checkpoint which the run does not stop at took at once, as an
    interrupt answered with its default option."""
    spec = workflow.definition_of_run(walk.run.workflow_version).graph.nodes().get(step.node)
    for outcome in returned.get("checkpoint_outcomes", []):
        if not outcome.get("automatic") or outcome.get("silent"):
            continue
        review = _review_request(
            walk,
            step,
            prompt="" if spec is None else spec.get("prompt", ""),
            options=[] if spec is None else spec.get("options", []),
            questions=[] if spec is None else spec.get("questions", []),
            review_artifacts=[],
        )
        walk.interrupts.answer_at_once(review, outcome["option"], walk.clock())


def _review_request(  # noqa: PLR0913 - the step and the four parts of what it asks
    walk: RunWalk,
    step: RunStep,
    *,
    prompt: str,
    options: Sequence[Mapping[str, object]],
    questions: Sequence[Mapping[str, object]],
    review_artifacts: Sequence[Mapping[str, object]],
) -> ReviewRequest:
    return ReviewRequest(
        run_id=walk.run.id,
        step_id=step.id,
        node=step.node,
        prompt=prompt,
        options=options,
        questions=questions,
        review_artifacts=review_artifacts,
    )
