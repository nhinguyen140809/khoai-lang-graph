"""The closed sets of states the application owns: one enum for each status of a record.

A set the workflow definition owns (kinds, roles, link types) is not here: the definition
lists it.
"""

from __future__ import annotations

from enum import StrEnum


class UserRole(StrEnum):
    """What an account may do."""

    USER = "user"
    ADMIN = "admin"


class UserStatus(StrEnum):
    """Whether an account may sign in."""

    ACTIVE = "active"
    DISABLED = "disabled"


class ProjectStatus(StrEnum):
    """Whether a project is in use or archived."""

    ACTIVE = "active"
    ARCHIVED = "archived"


class ThreadStatus(StrEnum):
    """Whether a thread is in use or archived."""

    ACTIVE = "active"
    ARCHIVED = "archived"


class RunStatus(StrEnum):
    """Where a run of a workflow stands."""

    QUEUED = "queued"
    RUNNING = "running"
    INTERRUPTED = "interrupted"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


# A run that has not ended: a thread has at most one such run of each workflow.
UNFINISHED_RUN_STATUSES = frozenset({RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.INTERRUPTED})
# A run that has ended and never changes again.
FINISHED_RUN_STATUSES = frozenset(RunStatus) - UNFINISHED_RUN_STATUSES


class StepStatus(StrEnum):
    """Where one step of a run stands."""

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class InterruptStatus(StrEnum):
    """Whether a question of a run to the user waits, got its answer or was dropped."""

    PENDING = "pending"
    RESOLVED = "resolved"
    CANCELLED = "cancelled"


class ReviewStatus(StrEnum):
    """Where an artifact or an item stands in the review of the user."""

    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class ExportStatus(StrEnum):
    """Whether the file of an export is being made, ready or failed."""

    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


class MessageAuthor(StrEnum):
    """Who wrote a message of a thread."""

    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"


class MessageDelivery(StrEnum):
    """What became of a message of the user: it started a run, waits for the open run, was
    read by a step, or the run ended before a step read it."""

    STARTED_RUN = "started_run"
    PENDING = "pending"
    DELIVERED = "delivered"
    UNDELIVERED = "undelivered"


class DirectiveSource(StrEnum):
    """Where the instruction of a directive came from."""

    MESSAGE = "message"
    REVIEW_FEEDBACK = "review_feedback"
    REWORK = "rework"
    VALIDATION = "validation"
