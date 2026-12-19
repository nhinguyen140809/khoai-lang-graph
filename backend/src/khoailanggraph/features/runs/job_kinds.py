"""The kinds of job that a worker does for the runs feature."""

from __future__ import annotations

from khoailanggraph.platform.jobs import JobKind

# Walks a run of the main workflow.
RUN_JOB = JobKind("run")
# The assistant takes one message: it answers, or hands the message to the main workflow.
ASSISTANT_TURN_JOB = JobKind("assistant_turn")
