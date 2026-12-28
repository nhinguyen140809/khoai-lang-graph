"""The kinds of job that a worker does for the runs feature."""

from __future__ import annotations

from khoailanggraph.shared.jobs import JobKind

# Walks a run of the main workflow.
RUN_JOB = JobKind("run")
# The assistant takes one message: it replies, or hands the message to the main workflow.
REPLY_JOB = JobKind("assistant_turn")
# Brings the summary of the older messages of a thread up to date, after the assistant took a
# message.
THREAD_SUMMARY_JOB = JobKind("summarize_thread")
