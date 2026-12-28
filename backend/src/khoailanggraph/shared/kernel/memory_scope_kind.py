"""What a summary of a long conversation covers: the runs keep the summaries, the workflow and the
assistant read and write them."""

from enum import StrEnum


class MemoryScopeKind(StrEnum):
    """The conversation that a summary covers."""

    # The messages of a thread, read by the assistant and the intent router.
    THREAD = "thread"
    # The turns of one interview, read by the interviewer and the persona agent.
    INTERVIEW = "interview"
    # The recaps that one role reads in one run.
    ROLE_RUN = "role_run"
