"""How a step of an agent role reaches its result, as the workflow definition says it."""

from dataclasses import dataclass
from enum import StrEnum


class ExecutionMode(StrEnum):
    """How the model of a role works through a step."""

    # The model answers once with the output of the step.
    STRUCTURED_OUTPUT = "structured_output"
    # The model calls the tools of the role over several turns and hands in its work with the tool
    # that ends the loop.
    TOOL_LOOP = "tool_loop"


@dataclass(frozen=True)
class RoleTool:
    """A tool of a role, by the name of the tool and of the file of its description."""

    name: str


@dataclass(frozen=True)
class RoleExecution:
    """How a role runs: its mode and, for a tool loop, its tools in the order the model reads them
    and the run parameters that hold the limits of the loop."""

    mode: ExecutionMode
    tools: tuple[RoleTool, ...] = ()
    max_turns_parameter: str | None = None
    max_tool_calls_parameter: str | None = None
