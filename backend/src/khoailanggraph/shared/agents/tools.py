"""The tools of an agent, declared on the function that runs a call.

A tool is a tool of LangChain, so that the agent of LangChain runs it, with what the loop needs to
know of it: whether it reads or writes the work, and whether a call that it accepts ends the loop.
The function gets its arguments as the schema of the tool, already checked, and returns what the
model reads; it raises `ToolError` for a call that the model can correct.

    @read_tool(SearchWeb)
    def search(call: SearchWeb) -> str:
        ...

The name of the tool is the name of its schema, and its description is the docstring of the schema,
which the model reads with the fields.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from khoailanggraph.shared.agents.library_messages import FAILED_STATUS

if TYPE_CHECKING:
    from langchain_core.messages import InvalidToolCall
    from langchain_core.messages import ToolCall as LibraryToolCall

# The tool gives back what the model reads and, beside it, the arguments it ran with.
CONTENT_AND_ARTIFACT: Literal["content_and_artifact"] = "content_and_artifact"


class ToolErrorCode(StrEnum):
    """Why a call of a tool failed, as the model reads it."""

    # The arguments break the schema, are no JSON, or hold a value that the tool refuses.
    INVALID_ARGUMENT = "invalid_argument"
    # No tool, key or id of the name that the call gives.
    NOT_FOUND = "not_found"
    # The call reaches beyond what the role may do.
    NOT_ALLOWED = "not_allowed"
    # What the call changes was changed since it was read.
    CONFLICT = "conflict"
    # The call breaks a rule: of the entries, or of the loop, such as handing in the work twice.
    RULE_VIOLATION = "rule_violation"
    # The calls that the loop allows are used.
    LIMIT_REACHED = "limit_reached"
    # A service that the tool needs failed for a while.
    UNAVAILABLE = "unavailable"


class ToolError(Exception):
    """A tool could not do what the model asked: why, and what to do about it, for the model."""

    def __init__(self, code: ToolErrorCode, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint


def error_text(error: ToolError) -> str:
    """What the model reads of a failed call: `{"error": {"code", "message", "hint"}}`, so that the
    model and the trace tell the kinds of failure apart."""
    fields = {"code": error.code, "message": error.message, "hint": error.hint}
    return json.dumps({"error": {name: value for name, value in fields.items() if value}})


def failed_result(call: LibraryToolCall | InvalidToolCall, error: ToolError) -> ToolMessage:
    """The result of a call that failed, which keeps the code of the failure for the loop."""
    return ToolMessage(
        content=error_text(error),
        name=call.get("name") or "",
        tool_call_id=call.get("id") or "",
        status=FAILED_STATUS,
        artifact=error.code,
    )


def failure_code(result: ToolMessage) -> ToolErrorCode | None:
    """Why the call of `result` failed, or None when it worked."""
    if result.status != FAILED_STATUS:
        return None
    code = result.artifact
    return code if isinstance(code, ToolErrorCode) else ToolErrorCode.INVALID_ARGUMENT


class ToolAccess(StrEnum):
    """What a call does to the work, which decides when it runs among the calls of its turn."""

    # Changes nothing: runs after the writes written before it, and beside the other reads of its
    # turn when the tools of both are parallel.
    READ = "read"
    # Changes the work: runs after every call written before it, and the calls after it wait.
    WRITE = "write"


# Runs a call with its arguments as the model wrote them; gives what the model reads and the
# arguments as the schema of the tool.
type CallRunner = Callable[[Mapping[str, object]], tuple[str, BaseModel]]

# What a call that worked was about, from its arguments as the schema of the tool, such as the
# title of the document that it read: one line each, for the user. A tool without them says
# nothing of its calls.
type CallSubjects = Callable[[BaseModel], Sequence[str]]


def _no_subjects(call: BaseModel) -> Sequence[str]:
    del call
    return ()


@dataclass(frozen=True)
class CallTraits:
    """How the loop runs the calls of a tool besides their access: see the fields of
    `AgentTool`."""

    ends_loop: bool = False
    parallel: bool = False
    recorded: bool = False
    alone: bool = False
    counted: bool = True


class AgentTool(BaseTool):
    """A tool of an agent loop. Build one with `read_tool`, `write_tool` or `ask_tool`."""

    access: ToolAccess
    # A call that the tool accepts hands in the work and ends the loop.
    ends_loop: bool = False
    # Its calls may run at the same time as those of another parallel tool. A tool that reads
    # through something that one thread at a time may use, such as a database session, is not.
    parallel: bool = False
    # A call may give another result when it is made again: the tool reads data that may change
    # meanwhile, or calls an outside service. A loop with a store of calls keeps its results.
    recorded: bool = False
    # A call runs only when it is the one call of its turn: it stops the run until the user
    # answers, and a rerun of the step would run the other calls of the turn again.
    alone: bool = False
    # Its calls count toward the calls of the loop. A tool that keeps what the step hands in, such
    # as the pages that the searches found, does not: the loop can still keep them, and the tool
    # stays offered beside the hand-in once no calls are left.
    counted: bool = True
    arguments: type[BaseModel]
    runner: CallRunner
    subjects: CallSubjects = _no_subjects
    response_format: Literal["content_and_artifact"] = CONTENT_AND_ARTIFACT

    def __init__(
        self,
        *,
        arguments: type[BaseModel],
        access: ToolAccess,
        runner: CallRunner,
        traits: CallTraits,
        subjects: CallSubjects = _no_subjects,
    ) -> None:
        super().__init__(
            name=arguments.__name__,
            description=arguments.__doc__ or arguments.__name__,
            args_schema=arguments,
            access=access,
            ends_loop=traits.ends_loop,
            parallel=traits.parallel,
            recorded=traits.recorded,
            alone=traits.alone,
            counted=traits.counted,
            arguments=arguments,
            runner=runner,
            subjects=subjects,
        )

    def _run(self, *args: object, **kwargs: object) -> tuple[str, BaseModel]:
        """Run the call; LangChain gives the arguments that it checked against the schema."""
        del args
        return self.runner(kwargs)


def read_tool[ArgsT: BaseModel](
    arguments: type[ArgsT],
    *,
    parallel: bool = False,
    recorded: bool = False,
    subjects: Callable[[ArgsT], Sequence[str]] | None = None,
) -> Callable[[Callable[[ArgsT], str]], AgentTool]:
    """Declare `run` as a tool that changes nothing, with `arguments` as its schema. With
    `parallel`, its calls run beside those of the other parallel tools of their turn; leave it off
    when `run` reads through something that one thread at a time may use. With `recorded`, a loop
    with a store of calls keeps its results, so that a rerun of the step reads them again.
    `subjects` says what a call that worked was about, for the user."""
    traits = CallTraits(parallel=parallel, recorded=recorded)
    return _tool(arguments, ToolAccess.READ, traits, subjects)


def write_tool[ArgsT: BaseModel](
    arguments: type[ArgsT], *, ends_loop: bool = False, counted: bool = True
) -> Callable[[Callable[[ArgsT], str]], AgentTool]:
    """Declare `run` as a tool that changes the work, with `arguments` as its schema. With
    `ends_loop`, a call that the tool accepts hands in the work: it runs after the other calls of
    its turn, and the loop goes on when it raises a `ToolError`. Without `counted`, its calls do not
    count toward the calls of the loop."""
    return _tool(arguments, ToolAccess.WRITE, CallTraits(ends_loop=ends_loop, counted=counted))


def ask_tool[ArgsT: BaseModel](
    arguments: type[ArgsT],
) -> Callable[[Callable[[ArgsT], str]], AgentTool]:
    """Declare `run` as a tool that asks the user, with `arguments` as its schema: `run` may stop
    the run until the user answers, and gives the answer. A call runs only when it is the one
    call of its turn."""
    return _tool(arguments, ToolAccess.READ, CallTraits(alone=True))


def _tool[ArgsT: BaseModel](
    arguments: type[ArgsT],
    access: ToolAccess,
    traits: CallTraits,
    subjects: Callable[[ArgsT], Sequence[str]] | None = None,
) -> Callable[[Callable[[ArgsT], str]], AgentTool]:
    def declare(run: Callable[[ArgsT], str]) -> AgentTool:
        def runner(given: Mapping[str, object]) -> tuple[str, BaseModel]:
            call = arguments.model_validate(dict(given))
            return run(call), call

        def subjects_of(call: BaseModel) -> Sequence[str]:
            return subjects(call) if subjects is not None and isinstance(call, arguments) else ()

        return AgentTool(
            arguments=arguments,
            access=access,
            runner=runner,
            traits=traits,
            subjects=subjects_of,
        )

    return declare


def tools_by_name(tools: Sequence[AgentTool]) -> dict[str, AgentTool]:
    """The tools by the name that the model calls. Raises `ValueError` when two share a name."""
    named = {tool.name: tool for tool in tools}
    if len(named) != len(tools):
        msg = "two tools have the same name"
        raise ValueError(msg)
    return named
