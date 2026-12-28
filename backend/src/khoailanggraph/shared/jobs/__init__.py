"""Work that goes on after a request has answered, done by a worker in any process.

A job is a kind and a payload. Who needs work done writes a job with `enqueue`, in the transaction
of the rows the job is about; a `Worker` claims it and calls the handler of its kind. Nothing here
knows what a job does.
"""

from khoailanggraph.shared.jobs.models import JobKind
from khoailanggraph.shared.jobs.queue import (
    Claim,
    JobQueue,
    LeaseLostError,
    SqlJobQueue,
    enqueue,
    enqueue_claimed,
    payloads_of,
)
from khoailanggraph.shared.jobs.worker import JobHandler, Worker, WorkerLimits

__all__ = [
    "Claim",
    "JobHandler",
    "JobKind",
    "JobQueue",
    "LeaseLostError",
    "SqlJobQueue",
    "Worker",
    "WorkerLimits",
    "enqueue",
    "enqueue_claimed",
    "payloads_of",
]
