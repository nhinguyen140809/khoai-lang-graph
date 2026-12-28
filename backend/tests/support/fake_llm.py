"""The deterministic chat model of the tests and the keyless demo.

`FakeChatModel` is a real LangChain chat model: nodes bind their structured
output schema as a tool, the model answers with a tool call built from the
demo dataset, and LangChain parses it back into the schema — the exact path a
real provider takes. A step that runs as a tool loop binds its tools: the
model then writes the same demo answer one kind of item per turn, all of the
kind in one call of its add tool, and hands in the rest with the tool that ends
the loop.

The dataset dispatches on the schema name and on the markers nodes embed in
their prompts (PERSONA/ROLE/TURN/TRANSCRIPT OF), so the interview
loop stays deterministic across runs.

A run maps a role to `fake:demo` via its run config to use this model.
"""

from __future__ import annotations

import json
import re
import time
import typing
from typing import TYPE_CHECKING, Any, cast

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolCall, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import BaseModel, ConfigDict, PrivateAttr

from khoailanggraph.modules.workflow.requirements_graph.outputs.analysis_outputs import (
    AnalystOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.intent_router_output import (
    IntentDirectiveOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.persona_outputs import (
    GeneratorOutputV2,
    PersonaRevisionOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    BacklogOutput,
    EngineerOutput,
    PlannerOutput,
)
from khoailanggraph.shared.agents.context import EMPTY_INPUT

if TYPE_CHECKING:
    from collections.abc import Sequence

    from langchain_core.messages.ai import UsageMetadata


# Seconds that each call of the model waits before it answers: zero for the tests, raised by the
# demo server on request so that a run can be watched while it works.
_call_delay_seconds = 0.0


def set_call_delay(seconds: float) -> None:
    """Make every later call of the scripted model wait this long."""
    global _call_delay_seconds  # noqa: PLW0603 - one switch for the whole process
    _call_delay_seconds = max(seconds, 0.0)


# The key that LangChain passes to `bind_tools` when it asks for a structured answer.
STRUCTURED_OUTPUT_KEY = "ls_structured_output_format"
# The tool with which an agent asks the user inside its loop.
_ASK_TOOL = "ask_user"
_DECISIONS_TOOL = "decisions_overview"

# The whole answer of a tool loop, by the schema of what the loop hands in: the demo dataset
# answers it, and the model writes it call by call.
_LOOP_ANSWERS: dict[str, type[BaseModel]] = {
    "AnalysisSubmission": AnalystOutput,
    "SpecificationSubmission": EngineerOutput,
    "BacklogSubmission": BacklogOutput,
    "PlannerOutput": PlannerOutput,
    "IntentDirectiveOutput": IntentDirectiveOutput,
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


class DemoCalls:
    """Per-schema call history, shared through the demo object: the models that
    `bind_tools` clones hold the same history, so call numbers survive clones.
    It also holds the turns that a tool loop still has to send, since every turn
    of a loop binds its tools again."""

    __slots__ = ("counts", "loop_turns")

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.loop_turns: list[list[ToolCall]] = []

    def next_call(self, schema_name: str) -> int:
        self.counts[schema_name] = self.counts.get(schema_name, 0) + 1
        return self.counts[schema_name]


class FakeChatModel(BaseChatModel):
    """A chat model whose answers come from a demo dataset, never from a provider.

    The dataset object (and with it the per-schema call history) is shared by
    every clone `bind_tools` makes, so a run's calls count as one voice.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    demo: Any

    _bound_schema: type[BaseModel] | None = PrivateAttr(default=None)
    _loop_tools: tuple[type[BaseModel], ...] = PrivateAttr(default=())
    _in_loop: bool = PrivateAttr(default=False)

    @property
    def _llm_type(self) -> str:
        return "fake-demo"

    @property
    def answer_name(self) -> str:
        """The name of the answer that a request asks for: the schema bound, or what a loop hands
        in."""
        if self._bound_schema is not None:
            return self._bound_schema.__name__
        return _base_name(_submit_tool(self._loop_tools))

    @property
    def answer_form(self) -> dict[str, Any] | list[dict[str, Any]]:
        """The JSON schema of the answer, or those of the tools of a loop in their order."""
        if self._bound_schema is not None:
            return self._bound_schema.model_json_schema()
        return [tool.model_json_schema() for tool in self._loop_tools]

    def bind_tools(self, tools: Any, **kwargs: Any) -> FakeChatModel:
        """Remember the structured-output schema the caller binds, or the tools of a loop; a
        structured answer is asked with the format of the structured output."""
        clone = FakeChatModel(demo=self.demo, callbacks=self.callbacks)
        schemas = tuple(
            schema for schema in tools if isinstance(schema, type) and issubclass(schema, BaseModel)
        )
        hands_in = any(_base_name(schema) in _LOOP_ANSWERS for schema in schemas)
        # A loop that hands in nothing that the dataset answers whole, such as the search of the
        # corpus, is answered as one structured answer of its tool.
        if STRUCTURED_OUTPUT_KEY in kwargs or (len(schemas) == 1 and not hands_in):
            if len(schemas) != 1:
                msg = "FakeChatModel expects one Pydantic schema for a structured answer"
                raise ValueError(msg)
            clone._bound_schema = schemas[0]
        else:
            clone._loop_tools = schemas
            clone._in_loop = True
        return clone

    def _generate(
        self,
        messages: Sequence[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if _call_delay_seconds:
            time.sleep(_call_delay_seconds)
        if self._in_loop:
            return ChatResult(generations=[ChatGeneration(message=self._loop_turn(messages))])
        schema = self._bound_schema
        system = str(messages[0].content) if messages and messages[0].type == "system" else ""
        user = str(messages[-1].content) if messages else ""

        message: AIMessage
        if schema is None:
            message = AIMessage(content="Fake response without a bound schema.")
        else:
            name = schema.__name__
            answer = invoke_demo(self.demo, name, system, user)
            if answer is None:
                # A model that has the tools it needs answers in words and calls none.
                return ChatResult(
                    generations=[ChatGeneration(message=AIMessage(content="I have what I need."))]
                )
            model = schema.model_validate(answer)
            message = AIMessage(
                content="",
                tool_calls=[
                    {"name": name, "args": model.model_dump(mode="json"), "id": f"call_{name}"}
                ],
                usage_metadata={
                    "input_tokens": len(system + user) // 4,
                    "output_tokens": len(str(model.model_dump(mode="json"))) // 4,
                    "total_tokens": (len(system + user) + len(str(model.model_dump(mode="json"))))
                    // 4,
                },
            )
        if run_manager is not None and schema is not None:
            # A real provider streams the arguments of the tool call piece by piece.
            text = json.dumps(message.tool_calls[0]["args"], ensure_ascii=False)
            for start in range(0, len(text), 400):
                piece = text[start : start + 400]
                run_manager.on_llm_new_token(
                    piece,
                    chunk=ChatGenerationChunk(message=AIMessageChunk(content=piece)),
                )
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _loop_turn(self, messages: Sequence[BaseMessage]) -> AIMessage:
        """The next turn of a tool loop: on the first, the demo answer split into turns."""
        calls: DemoCalls | None = getattr(self.demo, "calls", None)
        if calls is None:
            msg = "a tool loop of the fake model needs the call history of the demo"
            raise ValueError(msg)
        if not any(_base_name(tool) in _LOOP_ANSWERS for tool in self._loop_tools):
            return AIMessage(content="I am done.")
        system = str(messages[0].content) if messages[0].type == "system" else ""
        # The task of the loop is the last message of the user before the first turn.
        task = str([message for message in messages if message.type == "human"][-1].content)
        turns = [message for message in messages if isinstance(message, AIMessage)]
        if not turns:
            read = _decisions_read_first(self.demo, self._loop_tools)
            asked = read or _asked_first(self.demo, self._loop_tools, system, task)
            calls.loop_turns = (
                [asked] if asked else _turns_of_loop(self.demo, self._loop_tools, system, task)
            )
        elif len(turns) == 1 and _only_reads_decisions(turns[0]):
            # What the user decided is the result of the first turn: the work is written with it.
            decided = str(messages[-1].content)
            calls.loop_turns = _turns_of_loop(
                self.demo, self._loop_tools, system, f"{task}\n{decided}"
            )
        elif len(turns) == 1 and _only_asks(turns[0]):
            # The answers of the user are the result of the first turn: the work is written from
            # them. A run that stopped for them goes on with a new model, so nothing of the first
            # turn is kept here.
            answers = str(messages[-1].content)
            calls.loop_turns = _turns_of_loop(
                self.demo, self._loop_tools, system, f"{task}\n{answers}"
            )
        corrected = _corrected_calls(self.demo, messages)
        if corrected:
            return AIMessage(content="", tool_calls=corrected)
        # A turn that calls a tool the model is not given, as in the last turn of a loop, is left
        # out.
        bound = {tool.__name__ for tool in self._loop_tools}
        while calls.loop_turns:
            turn = calls.loop_turns.pop(0)
            if all(call["name"] in bound for call in turn):
                return AIMessage(content="", tool_calls=turn, usage_metadata=_usage(messages, turn))
        return AIMessage(content="I have handed in my work.")


# A line of a refused call that names a field: its number and its path, such as `items[0].topic`.
_ISSUE_LINE = re.compile(r"^(\d+)\. `([^`]+)`", re.MULTILINE)
# The start of a path inside the items of a call that writes several, with the position.
_ITEM_PATH = re.compile(r"^items\[(\d+)\]")
# One step of such a path: a name, or the position in a list.
_PATH_STEP = re.compile(r"(\w+)|\[(\d+)\]")


def _usage(messages: Sequence[BaseMessage], turn: list[ToolCall]) -> UsageMetadata:
    """What a turn of a loop used, about four characters to a token as the structured answers
    count it."""
    read = sum(len(str(message.content)) for message in messages) // 4
    written = len(str([call["args"] for call in turn])) // 4
    return {"input_tokens": read, "output_tokens": written, "total_tokens": read + written}


def _corrected_calls(demo: Any, messages: Sequence[BaseMessage]) -> list[ToolCall]:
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
        if args is None:
            continue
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
            _set_at(args, path, values[number])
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


def _set_at(args: dict[str, Any], path: str, value: object) -> None:
    """Set the value at a path of the arguments of a call, such as `items[0].topic`."""
    steps: list[str | int] = [name or int(position) for name, position in _PATH_STEP.findall(path)]
    target: Any = args
    for step in steps[:-1]:
        target = target[step]
    target[steps[-1]] = value


def _asked_first(
    demo: Any, tools: Sequence[type[BaseModel]], system: str, task: str
) -> list[ToolCall]:
    """The turn that asks the user before the loop writes, when the loop may ask and the dataset
    gives questions; empty otherwise."""
    ask = next((tool for tool in tools if tool.__name__ == _ASK_TOOL), None)
    hook = _LOOP_QUESTIONS.get(_base_name(_submit_tool(tools)), "")
    if ask is None or not hasattr(demo, hook):
        return []
    questions = invoke_demo(demo, hook, system, task)
    if not questions or not questions.get("questions"):
        return []
    return [_tool_call(ask, questions, "ask_0")]


def _decisions_read_first(demo: Any, tools: Sequence[type[BaseModel]]) -> list[ToolCall]:
    """The turn that reads the decisions of the user before the loop writes, for a loop whose
    submission the dataset names in `reads_decisions`; such a loop asks nothing."""
    overview = next((tool for tool in tools if tool.__name__ == _DECISIONS_TOOL), None)
    reading = getattr(demo, "reads_decisions", ())
    if overview is None or _base_name(_submit_tool(tools)) not in reading:
        return []
    return [_tool_call(overview, {}, "read_0")]


def _only_reads_decisions(turn: AIMessage) -> bool:
    """Whether a turn of a loop only read the decisions of the user."""
    return bool(turn.tool_calls) and all(
        call["name"] == _DECISIONS_TOOL for call in turn.tool_calls
    )


def _only_asks(turn: AIMessage) -> bool:
    """Whether a turn of a loop only asked the user."""
    return bool(turn.tool_calls) and all(call["name"] == _ASK_TOOL for call in turn.tool_calls)


def _turns_of_loop(
    demo: Any, tools: Sequence[type[BaseModel]], system: str, task: str
) -> list[list[ToolCall]]:
    """The demo answer of the loop as its turns: the items of one kind per turn, in the order of
    the add tools, then the call that hands in the fields of the submission."""
    submit = _submit_tool(tools)
    whole = _whole_answer(_base_name(submit), task)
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
        section = _section_of(_draft_of(tool), sections)
        drafts = getattr(output, section) if section is not None else []
        if drafts:
            items = [draft.model_dump(mode="json") for draft in drafts]
            turns.append([_tool_call(tool, {"items": items}, f"{len(turns)}_0")])
    drop = next((tool for tool in tools if tool.__name__ == _DROP_TOOL), None)
    removes = getattr(output, "removes", [])
    if drop is not None and removes:
        turns.append([_tool_call(drop, {"keys": removes}, f"{len(turns)}_0")])
    handed_in = output.model_dump(mode="json", include=set(submit.model_fields))
    turns.append([_tool_call(submit, handed_in, f"{len(turns)}_0")])
    return turns


def _section_of(draft: type[BaseModel] | None, sections: dict[type[BaseModel], str]) -> str | None:
    """The field of the whole answer whose items a draft writes: the one of its own type, else one
    of a type that the draft extends, as a persona draft extends the persona of the answer."""
    if draft is None:
        return None
    if draft in sections:
        return sections[draft]
    return next((name for base, name in sections.items() if issubclass(draft, base)), None)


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


def _submit_tool(tools: Sequence[type[BaseModel]]) -> type[BaseModel]:
    """The tool of a loop that hands in its work."""
    return next(tool for tool in tools if _base_name(tool) in _LOOP_ANSWERS)


def _base_name(tool: type[BaseModel]) -> str:
    """The name of the schema that a tool of a loop is built on."""
    return tool.__mro__[1].__name__


def _tool_call(tool: type[BaseModel], args: dict[str, Any], number: str) -> ToolCall:
    return {"name": tool.__name__, "args": args, "id": f"call_{number}", "type": "tool_call"}


def invoke_demo(
    demo: Any,
    schema_name: str,
    system: str,
    user: str,
) -> dict[str, Any] | None:
    """Route one request to the demo dataset by schema name.

    The dataset carries its own call history (a `DemoCalls` on the demo
    object), so the number of a call counts every question of the run, no
    matter how many model clones answered it.
    """
    calls = getattr(demo, "calls", None)
    call_number = calls.next_call(schema_name) if calls is not None else 1
    handler = getattr(demo, schema_name, None)
    if handler is None:
        msg = f"the demo dataset has no answer for schema '{schema_name}'"
        raise LookupError(msg)
    answer = cast("dict[str, Any] | None", handler(system, user, call_number))
    if answer is None:
        return None
    return _with_reports(_with_titles(answer), schema_name)


# What each node says to the user in its report, as a scripted model writes it. The answers of the
# persona (`PersonaAnswerOutput`) have no report: they are the transcript, and the interviewer
# reports once, when it stops.
_REPORTS = {
    "PlannerOutput": "I read your idea and planned the interviews around who will use it.",
    "CorpusBuilderOutput": "I gathered the documents the interviewees will be based on.",
    "MinerOutput": "I read a document and noted what its stakeholders care about.",
    "GeneratorOutputV2": "I proposed the interviewees, each based on the evidence I found.",
    "PersonaRevisionOutput": "The interviewees stay as they are.",
    "GeneratorOutput": "I proposed the interviewees.",
    "AnalystOutput": "I turned the interviews into requirements and found a few open questions.",
    "EngineerOutput": "I wrote the specification from the analysis.",
    "BacklogOutput": "I turned the specification into a backlog of user stories.",
    "ValidatorOutput": "I checked the documents and listed what still needs a fix.",
    "IntentDirectiveOutput": "I will go back to the step your message is about.",
}


# The notes of the nodes that write some, as a scripted model writes them.
_NOTES = {
    "PlannerOutput": [
        {"kind": "doing", "text": "I am listing who the idea affects."},
        {"kind": "finding", "text": "The idea does not say who **approves** a session."},
    ],
}


# The notes of every other node that writes some: it says what it is doing, and nothing more.
_DEFAULT_NOTES = [{"kind": "doing", "text": "I am working through what I was given."}]


# What a node writes for the review that follows it, as a scripted model writes it.
_REVIEWS = {
    "GeneratorOutputV2": {
        "prompt": "I proposed the interviewees. Check that they cover the people who matter.",
        "options": [],
    },
    "AnalystOutput": {
        "prompt": (
            "I wrote the requirements analysis and found open questions. "
            "Check them, then approve it."
        ),
        "options": [
            {"key": "accept", "description": "The analysis goes on to the specification."},
            {
                "key": "reject_reanalyse",
                "description": "The analysis is written again, settling the open questions.",
                "suggested_feedback": "Settle the open questions in favour of the students.",
            },
        ],
        "questions": [],
    },
}


# What the documents say, for the outputs that may carry a summary of the artifact.
_SUMMARIES = {
    "PlannerOutput": "Three kinds of stakeholders and the topics to ask each of them about.",
    "AnalystOutput": "Students want fast booking, mentors want limits, an admin wants oversight.",
    "EngineerOutput": "The platform lets students find and book mentors, with verified profiles.",
    "BacklogOutput": "User stories for search, booking, mentor limits and moderation.",
}


def _with_reports(answer: dict[str, Any], schema_name: str) -> dict[str, Any]:
    """Give the answer of a node the `report` it must write, and a `summary` where it may."""
    if schema_name in _REPORTS:
        answer.setdefault("report", _REPORTS[schema_name])
    if schema_name in _SUMMARIES:
        answer.setdefault("summary", _SUMMARIES[schema_name])
    if schema_name in _REPORTS:
        answer.setdefault("notes", _NOTES.get(schema_name, _DEFAULT_NOTES))
    if schema_name in _REVIEWS:
        answer.setdefault("review", _REVIEWS[schema_name])
    return answer


# The drafts of an answer that carry a `title`, and the field a short name is cut from.
_TITLED_DRAFTS = {
    "raw_requirements": "statement",
    "analyzed_requirements": "statement",
    "latent_needs": "description",
    "assumptions": "statement",
    "ambiguity_issues": "description",
    "conflicts": "description",
    "issues": "description",
}
_TITLE_LIMIT = 60


def _short_name(text: str) -> str:
    """The first words of `text`, at most 60 characters, the way an agent names an item."""
    first = text.split(".", maxsplit=1)[0].strip()
    if len(first) <= _TITLE_LIMIT:
        return first
    cut = first[:_TITLE_LIMIT].rsplit(" ", 1)[0]
    return cut.rstrip(",;:")


def _with_titles(answer: dict[str, Any]) -> dict[str, Any]:
    """Give every draft of the scripted answer the `title` an agent must write."""
    for section, field in _TITLED_DRAFTS.items():
        for draft in answer.get(section, []):
            if isinstance(draft, dict) and "title" not in draft and field in draft:
                draft["title"] = _short_name(str(draft[field]))
    return answer
