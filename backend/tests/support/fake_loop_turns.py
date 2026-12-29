"""How the fake chat model plays a tool loop: the demo answer of the loop split into turns, the
reads and the questions that come first, and the calls that it writes again when they were
refused."""

from __future__ import annotations

import json
import re
import typing
from typing import TYPE_CHECKING, Any

from langchain_core.messages import AIMessage, BaseMessage, ToolCall, ToolMessage
from pydantic import BaseModel

from khoailanggraph.modules.workflow.requirements_graph.outputs.analysis_outputs import (
    AnalystOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.intent_router_output import (
    IntentDirectiveOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.interview_outputs import (
    InterviewerTurnOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    ItemDraft,
    OutputModel,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.persona_outputs import (
    GeneratorOutputV2,
    PersonaRevisionOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.validation_outputs import (
    ValidatorOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    BacklogOutput,
    CorpusBuilderOutput,
    EngineerOutput,
    MinerOutput,
    PlannerOutput,
)
from khoailanggraph.shared.agents.context import EMPTY_INPUT
from support.demo_answers import invoke_demo

if TYPE_CHECKING:
    from collections.abc import Sequence

    from langchain_core.messages.ai import UsageMetadata


# The tool with which an agent asks the user inside its loop.
_ASK_TOOL = "ask_user"
_DECISIONS_TOOL = "decisions_overview"

# The whole answer of a tool loop, by the schema of what the loop hands in: the demo dataset
# answers it, and the model writes it call by call.
_LOOP_ANSWERS: dict[str, type[BaseModel]] = {
    "MinerSubmission": MinerOutput,
    "CorpusSubmission": CorpusBuilderOutput,
    "ValidatorSubmission": ValidatorOutput,
    "AnalysisSubmission": AnalystOutput,
    "SpecificationSubmission": EngineerOutput,
    "BacklogSubmission": BacklogOutput,
    "PlannerOutput": PlannerOutput,
    "IntentDirectiveOutput": IntentDirectiveOutput,
    "InterviewerTurnOutput": InterviewerTurnOutput,
    "PersonaSubmission": GeneratorOutputV2,
}

# The whole answer of a loop that changes the items that the project has, by the schema of what
# the loop hands in, with the section of the prompt that lists those items: the dataset answers it
# when the section is not empty.
_LOOP_REVISIONS: dict[str, tuple[type[BaseModel], str]] = {
    "PersonaSubmission": (PersonaRevisionOutput, "current_personas"),
}

# The tool with which a loop drops items that nothing replaces.
_DROP_TOOL = "change_supersede"

# The schema under which a demo dataset gives the questions that the agent of a loop asks first,
# by the schema of what the loop hands in; a dataset without it asks nothing.
_LOOP_QUESTIONS: dict[str, str] = {
    "SpecificationSubmission": "EngineerQuestions",
    "PlannerOutput": "PlannerQuestions",
    "IntentDirectiveOutput": "RouterQuestions",
    "PersonaSubmission": "PersonaQuestions",
}


def results_of(turn: AIMessage, messages: Sequence[BaseMessage]) -> list[str]:
    """What the calls of one turn of a loop returned."""
    ids = {call["id"] for call in turn.tool_calls}
    return [
        str(message.content)
        for message in messages
        if isinstance(message, ToolMessage) and message.tool_call_id in ids
    ]


# A line of a refused call that names a field: its number and its path, such as `items[0].topic`.
_ISSUE_LINE = re.compile(r"^(\d+)\. `([^`]+)`", re.MULTILINE)
# The start of a path inside the items of a call that writes several, with the position.
_ITEM_PATH = re.compile(r"^items\[(\d+)\]")
# One step of such a path: a name, or the position in a list.
_PATH_STEP = re.compile(r"(\w+)|\[(\d+)\]")


def next_turn_of_bound_tools(
    loop_turns: list[list[ToolCall]], tools: Sequence[type[BaseModel]]
) -> list[ToolCall] | None:
    """Take the next of the planned turns of a loop that calls only the tools the model is given;
    a turn that calls another tool, as the last turn of a loop is given fewer tools, is left out.
    None when no planned turn is left."""
    bound = {tool.__name__ for tool in tools}
    while loop_turns:
        turn = loop_turns.pop(0)
        if all(call["name"] in bound for call in turn):
            return turn
    return None


def usage(messages: Sequence[BaseMessage], turn: list[ToolCall]) -> UsageMetadata:
    """What a turn of a loop used, about four characters to a token as the structured answers
    count it."""
    read = sum(len(str(message.content)) for message in messages) // 4
    written = len(str([call["args"] for call in turn])) // 4
    return {"input_tokens": read, "output_tokens": written, "total_tokens": read + written}


def corrected_calls(demo: Any, messages: Sequence[BaseMessage]) -> list[ToolCall]:
    """The calls of the last turn that were refused, sent again with the values the dataset
    chooses for the fields they name; a call with a field it chooses nothing for, or none for a
    field that may not be null, is left out."""
    if not hasattr(demo, "Choices"):
        return []
    last_turn = next(
        (message for message in reversed(messages) if isinstance(message, AIMessage)), None
    )
    if last_turn is None:
        return []
    sent = {call["id"]: call for call in last_turn.tool_calls}
    corrected: list[ToolCall] = []
    for message in messages[messages.index(last_turn) + 1 :]:
        if not isinstance(message, ToolMessage) or message.status != "error":
            continue
        call = sent.get(message.tool_call_id)
        refusal = str(json.loads(str(message.content))["error"]["message"])
        fields = dict(_ISSUE_LINE.findall(refusal))
        if call is None or not fields:
            continue
        chosen = invoke_demo(demo, "Choices", "", refusal) or {"choices": []}
        values = {str(choice["number"]): choice["value"] for choice in chosen["choices"]}
        args = _args_again(call["args"], fields, values, may_be_null="null" in refusal)
        if args is not None:
            corrected.append({**call, "args": args, "id": f"{call['id']}_again"})
    return corrected


def _args_again(
    sent: dict[str, Any],
    fields: dict[str, str],
    values: dict[str, object],
    *,
    may_be_null: bool,
) -> dict[str, Any] | None:
    """The arguments of a refused call with the values chosen for the fields that its refusal
    names. A field that may not be null and fits no value leaves out the item that holds it;
    None when nothing is left to send."""
    if not set(fields) <= set(values):
        return None
    args: dict[str, Any] = json.loads(json.dumps(sent))
    left_out = {
        _item_of(path)
        for number, path in fields.items()
        if values[number] is None and not may_be_null
    }
    for number, path in fields.items():
        if _item_of(path) not in left_out:
            _put_at(args, path, values[number])
    if None in left_out:
        return None
    if left_out:
        args["items"] = [
            item for position, item in enumerate(args["items"]) if position not in left_out
        ]
    return args if args.get("items", True) else None


def _item_of(path: str) -> int | None:
    """The position of the item of a call that writes several, which a path such as
    `items[0].topic` names; None for a path outside the items."""
    match = _ITEM_PATH.match(path)
    return int(match.group(1)) if match else None


def _put_at(args: dict[str, Any], path: str, value: object) -> None:
    """Put `value` at the path of a field in the arguments of a call, such as `items[0].topic`."""
    steps: list[str | int] = [name or int(number) for name, number in _PATH_STEP.findall(path)]
    holder: Any = args
    for step in steps[:-1]:
        holder = holder[step]
    holder[steps[-1]] = value


def asked_first(
    demo: Any, tools: Sequence[type[BaseModel]], system: str, task: str
) -> list[ToolCall]:
    """The turn that asks the user before the loop writes, when the loop may ask and the dataset
    gives questions; empty otherwise."""
    ask = next((tool for tool in tools if tool.__name__ == _ASK_TOOL), None)
    hook = _LOOP_QUESTIONS.get(base_name(submit_tool(tools)), "")
    if ask is None or not hasattr(demo, hook):
        return []
    questions = invoke_demo(demo, hook, system, task)
    if not questions or not questions.get("questions"):
        return []
    return [_tool_call(ask, questions, "ask_0")]


# What a loop reads first, by the schema of what it hands in, when its prompt no longer holds what
# the demo dataset answers from: the kind of the items it lists, in the detailed format.
_LIST_TOOL = "entries_list"
_LOOP_READS: dict[str, tuple[str, ...]] = {
    "PersonaSubmission": ("stakeholder_observation",),
    "ValidatorSubmission": ("spec_requirement", "backlog_item"),
}


def items_read_first(tools: Sequence[type[BaseModel]]) -> list[ToolCall]:
    """The calls that list the items that the demo answer of the loop is written from; empty for
    a loop that reads nothing first."""
    listing = next((tool for tool in tools if tool.__name__ == _LIST_TOOL), None)
    kinds = _LOOP_READS.get(base_name(submit_tool(tools)), ())
    if listing is None:
        return []
    return [
        _tool_call(listing, {"kind": kind, "response_format": "detailed"}, f"list_{index}")
        for index, kind in enumerate(kinds)
    ]


def decisions_read_first(demo: Any, tools: Sequence[type[BaseModel]]) -> list[ToolCall]:
    """The turn that reads the decisions of the user before the loop writes, for a loop whose
    submission the dataset names in `reads_decisions`; such a loop asks nothing."""
    overview = next((tool for tool in tools if tool.__name__ == _DECISIONS_TOOL), None)
    reading = getattr(demo, "reads_decisions", ())
    if overview is None or base_name(submit_tool(tools)) not in reading:
        return []
    return [_tool_call(overview, {}, "read_0")]


def only_reads_decisions(turn: AIMessage) -> bool:
    """Whether a turn of a loop only read the decisions of the user."""
    return bool(turn.tool_calls) and all(
        call["name"] == _DECISIONS_TOOL for call in turn.tool_calls
    )


def only_asks(turn: AIMessage) -> bool:
    """Whether a turn of a loop only asked the user."""
    return bool(turn.tool_calls) and all(call["name"] == _ASK_TOOL for call in turn.tool_calls)


def turns_of_loop(
    demo: Any, tools: Sequence[type[BaseModel]], system: str, task: str
) -> list[list[ToolCall]]:
    """The demo answer of the loop as its turns: the items of one kind in one call per turn, in the
    order of the add tools, then the call that hands in the fields of the submission."""
    submit = submit_tool(tools)
    whole = _whole_answer(base_name(submit), task)
    answer = invoke_demo(demo, whole.__name__, system, task)
    if answer is None:
        return []
    output = whole.model_validate(answer)
    sections = {
        typing.get_args(field.annotation)[0]: name
        for name, field in whole.model_fields.items()
        if typing.get_origin(field.annotation) is list
        and isinstance(typing.get_args(field.annotation)[0], type)
        and issubclass(typing.get_args(field.annotation)[0], BaseModel)
    }
    turns: list[list[ToolCall]] = []
    for tool in tools:
        draft = _draft_of(tool)
        section = _section_of(draft, sections)
        drafts = getattr(output, section) if draft is not None and section is not None else []
        if draft is not None and drafts:
            fields = set(draft.model_fields)
            items = [item.model_dump(mode="json", include=fields) for item in drafts]
            turns.append([_tool_call(tool, {"items": items}, f"{len(turns)}_0")])
    drop = next((tool for tool in tools if tool.__name__ == _DROP_TOOL), None)
    removes = getattr(output, "removes", [])
    if drop is not None and removes:
        turns.append([_tool_call(drop, {"keys": removes}, f"{len(turns)}_0")])
    handed_in = output.model_dump(mode="json", include=set(submit.model_fields))
    turns.append([_tool_call(submit, handed_in, f"{len(turns)}_0")])
    return turns


# The bases that every draft of a loop and every item of a whole answer share, and that do not
# tell one kind of item from another.
_GENERIC_BASES = frozenset({BaseModel, OutputModel, ItemDraft})


def _section_of(draft: type[BaseModel] | None, sections: dict[type[BaseModel], str]) -> str | None:
    """The field of the whole answer whose items a draft writes: the one of its own type, else one
    whose type the draft extends, as a persona draft extends the persona of the answer, or one built
    on the same model of the domain, such as an observation that the whole answer gives with its
    document and the draft without it."""
    if draft is None:
        return None
    if draft in sections:
        return sections[draft]
    return next((name for item, name in sections.items() if _drafts_alike(draft, item)), None)


def _drafts_alike(draft: type[BaseModel], item: type[BaseModel]) -> bool:
    """Whether a draft writes the items of a list of the whole answer: the draft is built on the
    item, or both are built on one model of the domain."""
    return issubclass(draft, item) or any(
        issubclass(item, base)
        for base in draft.__mro__
        if issubclass(base, BaseModel) and base not in _GENERIC_BASES and base is not draft
    )


def _draft_of(tool: type[BaseModel]) -> type[BaseModel] | None:
    """The draft that each item of a tool that writes several items follows, if the tool is one."""
    field = tool.model_fields.get("items")
    if field is None:
        return None
    (draft,) = typing.get_args(field.annotation) or (None,)
    return draft if isinstance(draft, type) and issubclass(draft, BaseModel) else None


def _whole_answer(submission: str, task: str) -> type[BaseModel]:
    """The schema of the whole demo answer of a loop: its revision when the prompt lists items of
    the project that the loop changes."""
    revision = _LOOP_REVISIONS.get(submission)
    if revision is not None and f"<{revision[1]}>\n{EMPTY_INPUT}\n" not in task:
        return revision[0]
    return _LOOP_ANSWERS[submission]


def submit_tool(tools: Sequence[type[BaseModel]]) -> type[BaseModel]:
    """The tool of a loop that hands in its work."""
    return next(tool for tool in tools if is_submit_tool(tool))


def is_submit_tool(tool: type[BaseModel]) -> bool:
    """Whether a tool hands in the work of a loop whose whole answer the dataset gives."""
    return base_name(tool) in _LOOP_ANSWERS


def base_name(tool: type[BaseModel]) -> str:
    """The name of the schema that a tool of a loop is built on."""
    return tool.__mro__[1].__name__


def _tool_call(tool: type[BaseModel], args: dict[str, Any], number: str) -> ToolCall:
    return {"name": tool.__name__, "args": args, "id": f"call_{number}", "type": "tool_call"}
