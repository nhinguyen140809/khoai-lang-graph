"""How a node stops until the user answers, as LangGraph does it: the node raises the interrupt of
the graph, and runs again once the walk resumes the thread with the answer. With the graph, the
walker, the saver and the tasks, this is one of the places that import LangGraph."""

from __future__ import annotations

from langgraph.errors import GraphInterrupt
from langgraph.types import interrupt

from khoailanggraph.shared.kernel.step_wait import StepWaitsForUser


def wait_for_user(asked: str) -> str:
    """Stop the node that runs now until the user answers what `asked` names; once the walk goes
    on with the answer, give it back. The interrupt of the graph travels as `StepWaitsForUser`
    through the code of the step, which knows no graph, and the node adapter raises it again."""
    try:
        answer = interrupt(asked)
    except GraphInterrupt as signal:
        raise StepWaitsForUser(signal) from None
    return str(answer)
