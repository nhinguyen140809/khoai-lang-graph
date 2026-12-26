"""The kinds of event in the log of a run: the runs keep the log and stream it, and the modules that
write to it during a walk (the steps, the saved changes, the replies of the assistant) name each
event in these words."""

from enum import StrEnum


class RunEventType(StrEnum):
    """The kind of one event in the log of a run."""

    NODE_START = "node_start"
    NODE_END = "node_end"
    STEP_NOTE = "step_note"
    TOKEN = "token"  # noqa: S105 - a piece of streamed text, not a secret
    TOOL_CALL = "tool_call"
    INTERRUPT = "interrupt"
    ARTIFACT_CREATED = "artifact_created"
    ARTIFACT_DELTA = "artifact_delta"
    PROJECT_NAMED = "project_named"
    MESSAGE_DELIVERED = "message_delivered"
    ERROR = "error"
    DONE = "done"
