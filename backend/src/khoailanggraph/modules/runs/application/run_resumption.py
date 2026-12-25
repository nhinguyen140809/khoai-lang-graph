"""Answering the interrupt that a run waits at, so that the run goes on."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules.runs.domain import messages, review_answers
from khoailanggraph.modules.runs.domain.interrupt import InterruptStatus, ReviewDecision
from khoailanggraph.shared.types.errors import fields_invalid, invalid_state, not_found

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.runs.application.ports import MonthlyBudget
    from khoailanggraph.modules.runs.domain.interrupt import Interrupt
    from khoailanggraph.modules.runs.domain.repositories import InterruptRepository, RunRepository
    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.shared.types.aggregate_ids import RunId
    from khoailanggraph.shared.types.clock import Clock
    from khoailanggraph.shared.types.id_source import IdSource


@dataclass(frozen=True, slots=True, kw_only=True)
class InterruptAnswer:
    """The answer of a user to an interrupt, as the request gives it: the id of the interrupt is
    the text of the request, checked when the answer is."""

    interrupt_id: str
    option: str | None = None
    feedback: str | None = None
    answers: Mapping[str, Mapping[str, object]] = field(default_factory=dict)


# Part of RunService.
class RunResumption:
    """Resolves the interrupt that a run waits at with the answer of the user, and lets the run go
    on along the edge of the option."""

    def __init__(
        self,
        runs: RunRepository,
        interrupts: InterruptRepository,
        *,
        budget: MonthlyBudget,
        clock: Clock,
        new_id: IdSource,
    ) -> None:
        self._runs = runs
        self._interrupts = interrupts
        self._budget = budget
        self._clock = clock
        self._new_id = new_id

    async def resume(self, run_id: RunId, user_id: UUID, answer: InterruptAnswer) -> Interrupt:
        """Keep the answer, resolve the interrupt and set the run running, under the lock of its
        thread; the interrupt it resolved is returned.

        A run that does not wait for a review, or waits at another interrupt, raises
        `invalid_state`; an interrupt that is not one of the run raises `not_found`; an answer that
        breaks the rules of the interrupt raises `validation_failed` at its fields; a month with
        no budget left raises `budget_exceeded`."""
        run = await self._runs.locked(run_id)
        if run is None:
            raise not_found(messages.RUN_NOT_FOUND)
        if not run.waits_for_review:
            raise invalid_state(messages.RUN_NOT_IN_REVIEW)
        interrupt = await self._interrupt_of(run, answer.interrupt_id)
        problems = [
            *review_answers.option_problems(
                [dict(entry) for entry in interrupt.options], answer.option, answer.feedback
            ),
            *review_answers.answer_problems(
                [dict(entry) for entry in interrupt.questions],
                {key: dict(value) for key, value in answer.answers.items()},
            ),
        ]
        if problems:
            raise fields_invalid(problems)
        await self._budget.ensure_left(user_id)
        now = self._clock()
        await self._interrupts.add_decision(
            ReviewDecision(
                id=self._new_id(),
                interrupt_id=interrupt.id,
                run_id=run.id,
                decided_by=user_id,
                option=answer.option,
                feedback=answer.feedback,
                answers=answer.answers,
                created_at=now,
            )
        )
        interrupt.resolve(now)
        await self._interrupts.save(interrupt)
        run.resume()
        await self._runs.save(run)
        return interrupt

    async def _interrupt_of(self, run: Run, interrupt_id: str) -> Interrupt:
        """The pending interrupt of the run that the answer names."""
        try:
            interrupt = await self._interrupts.by_id(UUID(interrupt_id))
        except ValueError:
            interrupt = None
        if interrupt is None or interrupt.run_id != run.id:
            raise not_found(messages.INTERRUPT_NOT_FOUND)
        if interrupt.status is not InterruptStatus.PENDING:
            raise invalid_state(messages.RUN_NOT_AT_INTERRUPT)
        return interrupt
