"""How a step of an agent role reaches its result, as the workflow definition says it."""

from dataclasses import dataclass
from enum import StrEnum

# The tool with which the model of a role asks the user inside its loop; the run stops until the
# user answers.
ASK_USER_TOOL = "ask_user"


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
    """How a role runs: its mode and, for a tool loop, its tools in the order the model reads them,
    the run parameters that hold the limits of the loop, and the size of its conversation in
    estimated tokens (None for no limit): the most of one tool result that the model reads, and the
    size above which older tool results are cleared."""

    mode: ExecutionMode
    tools: tuple[RoleTool, ...] = ()
    max_turns_parameter: str | None = None
    max_tool_calls_parameter: str | None = None
    result_max_tokens: int | None = None
    clear_above_tokens: int | None = None

    @property
    def asks_user(self) -> bool:
        """Whether the role may ask the user, and so stop the run, inside its loop."""
        return any(tool.name == ASK_USER_TOOL for tool in self.tools)
