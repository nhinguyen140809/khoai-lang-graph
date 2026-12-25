"""The routes of the review of a run: its interrupts and the answer that lets it go on."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from khoailanggraph.domain.statuses import InterruptStatus
from khoailanggraph.features.runs import messages, schemas, service
from khoailanggraph.features.runs import resume as resume_rules
from khoailanggraph.features.runs.dependencies import (
    OwnsRun,
    Policy,
    RunRequestLimit,
    run_dispatcher,
)
from khoailanggraph.features.runs.locking import lock_owned_run
from khoailanggraph.features.runs.models import (
    HumanDecisionRow,
    InterruptRow,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.platform.ids import UUID, new_id
from khoailanggraph.platform.json_bytes import json_bytes, read_list
from khoailanggraph.platform.paging import fetch_page
from khoailanggraph.shared.types.errors import (
    ErrorCode,
    FieldProblem,
    fields_invalid,
    invalid_state,
    not_found,
)
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


router = APIRouter()


@router.get("/runs/{run_id}/interrupts", dependencies=[OwnsRun])
async def list_interrupts(
    run_id: UUID,
    db: deps.DbSession,
    status: Annotated[Literal["pending", "resolved", "cancelled"] | None, Query()] = None,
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
    views = [service.interrupt_output(row, decisions.get(row.id)) for row in rows]
    return Page(items=views, next_cursor=next_cursor)


class ModifiedItem(BaseModel):
    """An item the user edited before answering, at the version it has now."""

    model_config = ConfigDict(extra="forbid")

    item_id: str
    version: int


class ResumeBody(BaseModel):
    """POST /runs/{id}/resume: the answer to the pending interrupt."""

    model_config = ConfigDict(extra="forbid")

    interrupt_id: str
    option: str | None = None
    feedback: str | None = None
    answers: dict[str, schemas.QuestionAnswer] = {}
    modified_items: list[ModifiedItem] = []


def _answers_of(body: ResumeBody) -> dict[str, dict[str, Any]]:
    """The answers of a resume with every field of an answer, as they are checked and stored."""
    return {key: answer.model_dump() for key, answer in body.answers.items()}


async def _modified_item_problems(
    db: AsyncSession, interrupt: InterruptRow, body: ResumeBody
) -> tuple[list[FieldProblem], list[dict[str, Any]]]:
    """The problems of the edited items a resume lists, and the references to store."""
    if not body.modified_items:
        return [], []
    if not interrupt.allow_edits:
        return [{"field": "modified_items", "message": "This review does not take edits."}], []
    listed = {UUID(str(ref["artifact_id"])) for ref in read_list(interrupt.artifacts_json)}
    problems: list[FieldProblem] = []
    refs: list[dict[str, Any]] = []
    for index, entry in enumerate(body.modified_items):
        field = f"modified_items.{index}"
        try:
            item = await db.get(ArtifactItemRow, UUID(entry.item_id))
        except ValueError:
            item = None
        if item is None or item.artifact_id not in listed:
            problems.append({"field": field, "message": "Not an item of the artifacts in review."})
        elif not 1 <= entry.version <= item.version:
            problems.append({"field": field, "message": "Not a version of this item."})
        else:
            refs.append(
                {
                    "item_id": str(item.id),
                    "kind": item.kind,
                    "key": item.key,
                    "version": entry.version,
                }
            )
    return problems, refs


@router.post(
    "/runs/{run_id}/resume",
    status_code=HTTPStatus.ACCEPTED,
    response_model=schemas.Run,
    dependencies=[RunRequestLimit, OwnsRun],
)
@raises(ErrorCode.INVALID_STATE, ErrorCode.BUDGET_EXCEEDED)
async def resume_run(
    run_id: UUID,
    policy: Policy,
    db: deps.DbSession,
    idempotent: Idempotent,
    request: Request,
    body: ResumeBody,
) -> Any:  # noqa: ANN401 - older than the rule
    """Answer the pending interrupt; the run continues along the edge of the option.

    A run that is not waiting at this interrupt answers 409 invalid_state.
    """
    user_id = policy.user_id
    replayed = await idempotent.replay()
    if replayed is not None:
        return replayed
    run = await lock_owned_run(db, run_id)
    if run.status != RunStatus.INTERRUPTED:
        raise invalid_state(messages.RUN_NOT_IN_REVIEW)
    try:
        interrupt = await db.get(InterruptRow, UUID(body.interrupt_id))
    except ValueError:
        interrupt = None
    if interrupt is None or interrupt.run_id != run_id:
        raise not_found(messages.INTERRUPT_NOT_FOUND)
    if interrupt.status != InterruptStatus.PENDING:
        raise invalid_state(messages.RUN_NOT_AT_INTERRUPT)
    options = read_list(interrupt.options_json)
    questions = read_list(interrupt.questions_json)
    item_problems, modified = await _modified_item_problems(db, interrupt, body)
    problems = [
        *resume_rules.option_problems(options, body.option, body.feedback),
        *resume_rules.answer_problems(questions, _answers_of(body)),
        *item_problems,
    ]
    if problems:
        raise fields_invalid(problems)
    await policy.ensure_budget()
    db.add(
        HumanDecisionRow(
            id=new_id(),
            interrupt_id=interrupt.id,
            run_id=run_id,
            decided_by=user_id,
            option=body.option,
            feedback=body.feedback,
            answers_json=json_bytes(_answers_of(body)),
            modified_items_json=json_bytes(modified),
        )
    )
    interrupt.status = InterruptStatus.RESOLVED
    interrupt.resolved_at = utcnow()
    run.status = RunStatus.RUNNING
    await run_dispatcher(request.app).commit_and_start(db, run_id, interrupt.id)
    await db.refresh(run)
    result = service.runs_output(run).model_dump(mode="json")
    return await idempotent.remember(HTTPStatus.ACCEPTED, result)
