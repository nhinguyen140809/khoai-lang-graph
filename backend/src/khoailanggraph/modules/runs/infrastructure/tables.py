"""Runs, steps, events, interrupts and decisions (dbml execution group).

The durable event log lives on `run_events`: the workflow writes into it and
the stream endpoint reads from it, so the graph never writes into an HTTP
response. Steps record every node execution, its calls of models and the items
it produced; what the calls cost is kept in the ledger of the usage. Interrupts
carry the checkpoint options of the definition version the run froze.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.modules.runs.domain.interrupt import InterruptStatus
from khoailanggraph.modules.runs.domain.run import UNFINISHED_RUN_STATUSES
from khoailanggraph.shared.database.db import Base, StrEnumType
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import ItemId, ProjectId, RunId, ThreadId
from khoailanggraph.shared.kernel.directive_kind import DirectiveKind
from khoailanggraph.shared.kernel.directive_source import DirectiveSource
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.run_event_type import RunEventType
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.kernel.stage_name import StageName
from khoailanggraph.shared.kernel.step_status import StepStatus
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.user_id import UserId

# A thread has at most one unfinished run of each workflow.
_UNFINISHED_SQL = "status IN ({})".format(
    ", ".join(
        f"'{status}'" for status in sorted(UNFINISHED_RUN_STATUSES, key=list(RunStatus).index)
    )
)


class RunRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "runs"
    __table_args__ = (
        # The number is the order of the run in its thread: two runs never share one.
        Index("uq_runs_thread_number", "thread_id", "number", unique=True),
        Index(
            "uq_runs_one_unfinished_per_workflow",
            "thread_id",
            "workflow_name",
            unique=True,
            sqlite_where=text(_UNFINISHED_SQL),
            postgresql_where=text(_UNFINISHED_SQL),
        ),
    )

    id: Mapped[RunId] = mapped_column(Uuid(), primary_key=True, default=new_id)
    thread_id: Mapped[ThreadId] = mapped_column(
        Uuid(), ForeignKey("threads.id"), nullable=False, index=True
    )
    project_id: Mapped[ProjectId] = mapped_column(
        Uuid(), ForeignKey("projects.id"), nullable=False, index=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    started_by: Mapped[UserId] = mapped_column(Uuid(), ForeignKey("users.id"), nullable=False)
    workflow_name: Mapped[str] = mapped_column(String, nullable=False)
    workflow_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[RunStatus] = mapped_column(
        StrEnumType(RunStatus), default=RunStatus.QUEUED, nullable=False, index=True
    )
    current_stage: Mapped[StageName] = mapped_column(String, nullable=False)
    iteration_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    run_config_json: Mapped[bytes] = mapped_column(nullable=False)
    retry_of_run_id: Mapped[RunId | None] = mapped_column(Uuid(), nullable=True)
    error_code: Mapped[ErrorCode | None] = mapped_column(StrEnumType(ErrorCode), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_stage: Mapped[StageName | None] = mapped_column(String, nullable=True)
    step_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_event_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    input_json: Mapped[bytes] = mapped_column(default=b"{}", nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


# A step that succeeded: its key is held by one step of the run.
_SUCCEEDED_SQL = "status = 'succeeded'"


class RunStepRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "run_steps"
    __table_args__ = (
        Index(
            "uq_run_steps_succeeded_step_seq",
            "run_id",
            "step_seq",
            unique=True,
            sqlite_where=text(_SUCCEEDED_SQL),
            postgresql_where=text(_SUCCEEDED_SQL),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    run_id: Mapped[RunId] = mapped_column(Uuid(), ForeignKey("runs.id"), nullable=False, index=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    node: Mapped[NodeId] = mapped_column(String, nullable=False)
    agent_role: Mapped[AgentRole | None] = mapped_column(String, nullable=True)
    stage: Mapped[StageName] = mapped_column(String, nullable=False)
    status: Mapped[StepStatus] = mapped_column(StrEnumType(StepStatus), nullable=False)
    iteration: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    subject_item_id: Mapped[ItemId | None] = mapped_column(Uuid(), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String, nullable=True)
    llm_calls: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    produced_json: Mapped[bytes] = mapped_column(default=b"[]", nullable=False)
    # The short notes the step wrote to the user while it worked, in order.
    notes_json: Mapped[bytes] = mapped_column(default=b"[]", nullable=False)
    # What a step that succeeded did, for the steps after it.
    recap_json: Mapped[bytes | None] = mapped_column(nullable=True)
    # The id of the state that the walk of the run kept after the step, in the thread of the run.
    checkpoint_id: Mapped[str | None] = mapped_column(String, nullable=True)
    # How many steps the state before the step had gone through, and what the step returned when
    # it succeeded: a walk that runs the step again from that state takes the update back.
    step_seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    state_update_json: Mapped[bytes | None] = mapped_column(nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MemorySummaryRow(Base):
    """A summary of the older part of a long conversation. The same parts of the same
    conversation are summarized once: a second summary of them is not kept."""

    __tablename__ = "memory_summaries"
    __table_args__ = (
        Index(
            "uq_memory_summaries_scope_last_source",
            "scope_kind",
            "scope_id",
            "agent_role",
            "last_source_id",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    project_id: Mapped[ProjectId] = mapped_column(Uuid(), nullable=False, index=True)
    scope_kind: Mapped[MemoryScopeKind] = mapped_column(
        StrEnumType(MemoryScopeKind), nullable=False
    )
    scope_id: Mapped[uuid.UUID] = mapped_column(Uuid(), nullable=False)
    agent_role: Mapped[AgentRole | None] = mapped_column(String, nullable=True)
    first_source_id: Mapped[uuid.UUID] = mapped_column(Uuid(), nullable=False)
    last_source_id: Mapped[uuid.UUID] = mapped_column(Uuid(), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    model_id: Mapped[str] = mapped_column(String, nullable=False)
    prompt_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_in_step_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class RunEventRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "run_events"

    run_id: Mapped[RunId] = mapped_column(
        Uuid(), ForeignKey("runs.id"), primary_key=True, index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True)
    step_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    type: Mapped[RunEventType] = mapped_column(StrEnumType(RunEventType), nullable=False)
    data_json: Mapped[bytes] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False, index=True
    )


class InterruptRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "interrupts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    run_id: Mapped[RunId] = mapped_column(Uuid(), ForeignKey("runs.id"), nullable=False, index=True)
    step_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    node: Mapped[NodeId] = mapped_column(String, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    options_json: Mapped[bytes] = mapped_column(default=b"[]", nullable=False)
    questions_json: Mapped[bytes] = mapped_column(default=b"[]", nullable=False)
    artifacts_json: Mapped[bytes] = mapped_column(default=b"[]", nullable=False)
    status: Mapped[InterruptStatus] = mapped_column(
        StrEnumType(InterruptStatus), default=InterruptStatus.PENDING, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class HumanDecisionRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "human_decisions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    interrupt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("interrupts.id"), nullable=False, unique=True
    )
    run_id: Mapped[RunId] = mapped_column(Uuid(), ForeignKey("runs.id"), nullable=False, index=True)
    decided_by: Mapped[UserId | None] = mapped_column(Uuid(), nullable=True)
    option: Mapped[str | None] = mapped_column(String, nullable=True)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    answers_json: Mapped[bytes] = mapped_column(default=b"{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class DirectiveRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "directives"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    run_id: Mapped[RunId] = mapped_column(Uuid(), ForeignKey("runs.id"), nullable=False, index=True)
    kind: Mapped[DirectiveKind] = mapped_column(StrEnumType(DirectiveKind), nullable=False)
    issued_by_step_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    human_decision_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    target_node: Mapped[NodeId] = mapped_column(String, nullable=False)
    source: Mapped[DirectiveSource] = mapped_column(StrEnumType(DirectiveSource), nullable=False)
    # The step that received the directive; none before a step that read it was saved.
    consumed_by_step_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    iteration: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    instruction: Mapped[str] = mapped_column(Text, nullable=False)
    items_json: Mapped[bytes] = mapped_column(default=b"[]", nullable=False)
    details_json: Mapped[bytes] = mapped_column(default=b"{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


__all__ = [
    "DirectiveRow",
    "HumanDecisionRow",
    "InterruptRow",
    "RunEventRow",
    "RunRow",
    "RunStepRow",
]
