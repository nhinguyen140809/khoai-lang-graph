"""How a step asks the user: the interrupt of the run that holds what it asks, kept once for each
question of the step, and the stop of the graph until the user answers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow import UserDecision, UserDecisions

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.modules.execution.application.walk.step_execution import StepExecution
    from khoailanggraph.modules.workflow import DecisionRequest


@dataclass(frozen=True)
class StepDecisions(UserDecisions):
    """Asks the user from the step in progress of a walk.

    `wait_for_user` stops the node with the id of the interrupt, and gives back the id of the
    decision once the walk goes on with it."""

    steps: StepExecution
    wait_for_user: Callable[[str], str]

    def decision_on(self, request: DecisionRequest) -> UserDecision:
        """See the port."""
        interrupt_id = self.steps.ask(request)
        decision_id = self.wait_for_user(str(interrupt_id))
        interrupts = self.steps.walk.interrupts
        decision = interrupts.user_decision_of(interrupt_id)
        if decision is None or str(decision.id) != decision_id:
            msg = "the walk went on with an answer that the user did not give to this question"
            raise ValueError(msg)
        self.steps.walk.journal.user_id = decision.decided_by
        return UserDecision(
            decision_id=str(decision.id),
            option=decision.option or "",
            feedback=decision.feedback or "",
            answers=decision.answers,
        )
