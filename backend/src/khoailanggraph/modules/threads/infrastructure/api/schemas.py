"""The request and response shapes of the thread routes, and how a thread reads in them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.threads.application.threads import ThreadChanges, ThreadField
from khoailanggraph.modules.threads.domain.thread import ThreadStage, ThreadStatus
from khoailanggraph.shared.http.responses.field_names import given_fields
from khoailanggraph.shared.http.responses.serialization import IsoDatetime
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
    from khoailanggraph.modules.threads.application.thread_summaries import ThreadSummary


class ThreadPatch(BaseModel):
    """PATCH /threads/{id}: the fields to change; a field left out keeps its value."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    status: ThreadStatus | None = None


class ThreadSummaryResponse(BaseModel):
    """A thread with its run that is not finished, if any, and the status of its latest run."""

    model_config = ConfigDict(extra="forbid")

    id: str
    project_id: str
    created_by: str
    title: str | None
    status: ThreadStatus
    current_stage: ThreadStage | None
    active_run_id: str | None
    latest_run_status: RunStatus | None
    last_message_at: IsoDatetime
    created_at: IsoDatetime
    updated_at: IsoDatetime


def summary_response(summary: ThreadSummary) -> ThreadSummaryResponse:
    """A thread with what its runs show."""
    thread = summary.thread
    return ThreadSummaryResponse(
        id=str(thread.id),
        project_id=str(thread.project_id),
        created_by=str(thread.created_by),
        title=thread.title,
        status=thread.status,
        current_stage=thread.current_stage,
        active_run_id=None if summary.active_run_id is None else str(summary.active_run_id),
        latest_run_status=summary.latest_run_status,
        last_message_at=thread.last_message_at,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


def thread_changes(patch: ThreadPatch) -> ThreadChanges:
    """The changes that a PATCH body names."""
    return ThreadChanges(
        given=given_fields(patch, ThreadField),
        title=patch.title,
        status=patch.status,
    )
