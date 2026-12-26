"""The routes of the review of a run: its interrupts and the answer that lets it go on."""

from __future__ import annotations

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse  # noqa: TC002 - FastAPI reads the annotation at run time
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from khoailanggraph.modules.runs.application.run_resumption import (
    InterruptAnswer,
    RunResumption,
)
from khoailanggraph.modules.runs.domain.interrupt import InterruptStatus  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.runs.infrastructure.api import outputs, schemas
from khoailanggraph.modules.runs.infrastructure.api.dependencies import (
    OwnedRun,
    OwnsRun,
    RunRequestLimit,
    run_dispatcher_of,
    run_resumption,
)
from khoailanggraph.modules.runs.infrastructure.read_models.run_usage import usage_of_run
from khoailanggraph.modules.runs.infrastructure.repositories.repositories import run_of_row
from khoailanggraph.modules.runs.infrastructure.tables import (
    HumanDecisionRow,
    InterruptRow,
    RunRow,
)
from khoailanggraph.shared.database.paging import fetch_page
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.idempotent_requests.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.responses.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.kernel.aggregate_ids import RunId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import (
    ErrorCode,
)

router = APIRouter()


@router.get("/runs/{run_id}/interrupts")
async def list_interrupts(
    run_id: RunId,
    run: OwnedRun,
    db: deps.DbSession,
    status: Annotated[InterruptStatus | None, Query()] = None,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.Interrupt]:
    """The interrupts of a run, the oldest first, each with the decision that resolved it;
    `?status=pending` gives the one the user must answer."""
    statement = select(InterruptRow).where(InterruptRow.run_id == run_id)
    if status is not None:
        statement = statement.where(InterruptRow.status == status)
    statement = statement.order_by(InterruptRow.created_at, InterruptRow.id)
    rows, next_cursor = await fetch_page(db, statement, cursor=cursor, limit=limit)
    decisions = {
        decision.interrupt_id: decision
        for decision in (
            await db.scalars(select(HumanDecisionRow).where(HumanDecisionRow.run_id == run_id))
        ).all()
    }
    views = [
        outputs.interrupt_output(row, decisions.get(row.id), run.workflow_version) for row in rows
    ]
    return Page.by_position(items=views, next_position=next_cursor)


class ResumeBody(BaseModel):
    """POST /runs/{id}/resume: the answer to the pending interrupt."""

    model_config = ConfigDict(extra="forbid")

    interrupt_id: str
    option: str | None = None
    feedback: str | None = None
    answers: dict[str, schemas.QuestionAnswer] = {}


def _answer_of(body: ResumeBody) -> InterruptAnswer:
    """The answer of a resume with every field of an answer, as it is checked and stored."""
    return InterruptAnswer(
        interrupt_id=body.interrupt_id,
        option=body.option,
        feedback=body.feedback,
        answers={key: answer.model_dump() for key, answer in body.answers.items()},
    )


@router.post(
    "/runs/{run_id}/resume",
    status_code=HTTPStatus.ACCEPTED,
    response_model=schemas.Run,
    dependencies=[RunRequestLimit, OwnsRun],
)
@raises(ErrorCode.INVALID_STATE, ErrorCode.BUDGET_EXCEEDED)
async def resume_run(
    run_id: RunId,
    user: CurrentUser,
    resumption: Annotated[RunResumption, Depends(run_resumption)],
    db: deps.DbSession,
    idempotent: Idempotent,
    request: Request,
    body: ResumeBody,
) -> JSONResponse:
    """Answer the pending interrupt; the run continues along the edge of the option.

    A run that is not waiting at this interrupt answers 409 invalid_state.
    """
    replayed = await idempotent.replay()
    if replayed is not None:
        return replayed
    interrupt = await resumption.resume(run_id, user.id, _answer_of(body))
    await run_dispatcher_of(request.app).commit_and_start(db, run_id, interrupt.id)
    row = await db.get_one(RunRow, run_id)
    await db.refresh(row)
    usage = await usage_of_run(db, row.id)
    result = outputs.run_output(run_of_row(row), usage).model_dump(mode="json")
    return await idempotent.remember(HTTPStatus.ACCEPTED, result)
