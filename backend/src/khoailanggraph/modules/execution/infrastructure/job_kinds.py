"""The kinds of job that a worker does for the runs feature."""

from __future__ import annotations

from khoailanggraph.shared.jobs import JobKind

# Walks a run of the main workflow.
RUN_JOB = JobKind("run")
# The fields of the payload of a run job: the run, and the review whose answer it walks on from. A
# reply job names its run under the same field.
RUN_ID_FIELD = "run_id"
INTERRUPT_ID_FIELD = "interrupt_id"
# The assistant takes one message: it replies, or hands the message to the main workflow.
REPLY_JOB = JobKind("assistant_turn")
# Brings the summary of the older messages of a thread up to date, after the assistant took a
# message.
THREAD_SUMMARY_JOB = JobKind("summarize_thread")
