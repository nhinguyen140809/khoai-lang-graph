"""The loop in which a model calls tools: what it runs, what the model reads, and when it ends."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from pydantic import BaseModel, Field

from khoailanggraph.shared.agents.chat_messages import (
    AssistantMessage,
    ChatMessage,
    ToolCall,
    ToolResult,
    UnreadableToolCall,
    UserMessage,
)
from khoailanggraph.shared.agents.loop import (
    AgentLoop,
    HandInWords,
    LoopLimits,
    LoopOutcome,
    LoopTool,
    LoopWords,
    StopReason,
    Tool,
    ToolError,
    ToolErrorCode,
)
from support.traces import attributes_of, kept_spans, named

if TYPE_CHECKING:
    from collections.abc import Callable

WORDS = LoopWords(
    refused=lambda issues: f"refused {issues[0].path}: {issues[0].reason}",
    unknown_tool=lambda names: f"use {'/'.join(names)}",
    no_calls_left="no calls left",
    hand_in=HandInWords(after_errors="fix the errors first", again="handed in already"),
)
ENOUGH = LoopLimits(max_turns=10, max_tool_calls=10)


class Look(BaseModel):
    """Look something up."""

    word: str = Field(min_length=2)


class Submit(BaseModel):
    """Hand in the work."""

    text: str


class Script:
    """A model that answers with the given messages in turn, and keeps what it was sent."""

    def __init__(self, *replies: AssistantMessage) -> None:
        self.replies = list(replies)
        self.read: list[list[ChatMessage]] = []

    def __call__(self, messages: list[ChatMessage]) -> AssistantMessage:
        self.read.append(list(messages))
        return self.replies.pop(0)


class Desk:
    """The tools of the tests, which note every call that reached them."""

    def __init__(self, *, refuses: int = 0) -> None:
        self.calls: list[str] = []
        self._refusals = refuses

    def look(self, args: Look) -> str:
        self.calls.append(f"look {args.word}")
        if args.word == "missing":
            raise ToolError(ToolErrorCode.NOT_FOUND, "nothing has that name", "list the words")
        if args.word == "broken":
            msg = "the database is gone"
            raise ConnectionError(msg)
        return f"about {args.word}"

    def submit(self, args: Submit) -> str:
        self.calls.append(f"submit {args.text}")
        if self._refusals:
            self._refusals -= 1
            raise ToolError(ToolErrorCode.RULE_VIOLATION, "a rule is broken")
        return "accepted"

    def tools(self) -> list[LoopTool]:
        return [Tool(Submit, self.submit, ends_loop=True), Tool(Look, self.look)]


def _look(word: str, call_id: str = "1") -> ToolCall:
    return ToolCall(call_id, "Look", {"word": word})


def _submit(text: str, call_id: str = "9") -> ToolCall:
    return ToolCall(call_id, "Submit", {"text": text})


def _calls(*calls: ToolCall) -> AssistantMessage:
    return AssistantMessage(text="", tool_calls=calls)


def _answer(text: str) -> AssistantMessage:
    return AssistantMessage(text=text)


def _start() -> list[ChatMessage]:
    return [UserMessage("start")]


def _results(messages: list[ChatMessage]) -> list[tuple[str, str, str]]:
    """Each result as `(call id, status, text)`; the text of an error is `code: message`."""
    return [
        (message.call_id, "error" if message.failed else "success", _text_of(message))
        for message in messages
        if isinstance(message, ToolResult)
    ]


def _text_of(result: ToolResult) -> str:
    if not result.failed:
        return result.text
    error = json.loads(result.text)["error"]
    return f"{error['code']}: {error['message']}"


def _look_only(desk: Desk) -> list[LoopTool]:
    return [Tool(Look, desk.look)]


def test_the_model_reads_each_result_and_ends_the_loop_by_answering() -> None:
    desk, messages = Desk(), _start()
    both = _calls(_look("cd", "2"), _look("ef", "3"))
    chat = Script(_calls(_look("ab")), both, _answer("Done."))

    outcome = AgentLoop(chat, _look_only(desk), ENOUGH, WORDS).run(messages)

    assert outcome == LoopOutcome(StopReason.ANSWERED, turns=3, tool_calls=3, answer="Done.")
    assert messages[-1] == _answer("Done.")
    assert desk.calls == ["look ab", "look cd", "look ef"]
    assert _results(messages) == [
        ("1", "success", "about ab"),
        ("2", "success", "about cd"),
        ("3", "success", "about ef"),
    ]


def test_a_conversation_only_grows() -> None:
    chat = Script(_calls(_look("ab")), _calls(_look("cd", "2")), _answer("Done."))

    AgentLoop(chat, _look_only(Desk()), ENOUGH, WORDS).run(_start())

    for earlier, later in zip(chat.read, chat.read[1:], strict=False):
        assert later[: len(earlier)] == earlier


def _invalid(call_id: str = "1") -> AssistantMessage:
    return AssistantMessage(text="", unreadable_tool_calls=(UnreadableToolCall(call_id, None),))


@pytest.mark.parametrize(
    ("wrong", "text", "calls_made"),
    [
        (
            _calls(_look("a")),
            "invalid_argument: refused word: String should have at least 2 characters",
            1,
        ),
        (_calls(ToolCall("1", "Guess", {})), "not_found: use Look", 1),
        (_invalid(), "invalid_argument: refused : the arguments are not valid JSON", 1),
        (_calls(_look("missing")), "not_found: nothing has that name", 2),
    ],
    ids=["breaks the schema", "no such tool", "not JSON", "the tool cannot do it"],
)
def test_the_model_gets_its_error_back_and_goes_on(
    wrong: AssistantMessage, text: str, calls_made: int
) -> None:
    desk, messages = Desk(), _start()
    chat = Script(wrong, _calls(_look("ab", "2")), _answer("Done."))

    outcome = AgentLoop(chat, _look_only(desk), ENOUGH, WORDS).run(messages)

    assert _results(messages) == [("1", "error", text), ("2", "success", "about ab")]
    assert outcome.tool_calls == calls_made


def test_a_wrong_call_does_not_stop_the_next_one_of_the_same_message() -> None:
    desk, messages = Desk(), _start()
    chat = Script(_calls(_look("a"), _look("missing", "2"), _look("cd", "3")), _answer("Done."))

    AgentLoop(chat, _look_only(desk), ENOUGH, WORDS).run(messages)

    assert [status for _, status, _ in _results(messages)] == ["error", "error", "success"]


def _fail(_messages: list[ChatMessage]) -> AssistantMessage:
    msg = "the run was cancelled"
    raise RuntimeError(msg)


@pytest.mark.parametrize(
    ("chat", "error"),
    [(Script(_calls(_look("broken"))), ConnectionError), (_fail, RuntimeError)],
    ids=["in a tool", "in the call of the model"],
)
def test_an_error_that_is_not_of_the_model_ends_the_loop(
    chat: Callable[[list[ChatMessage]], AssistantMessage], error: type[Exception]
) -> None:
    with pytest.raises(error):
        AgentLoop(chat, _look_only(Desk()), ENOUGH, WORDS).run(_start())


def test_the_work_is_handed_in_after_the_other_calls_of_the_message() -> None:
    desk, messages = Desk(), _start()
    chat = Script(_calls(_submit("draft"), _look("ab")))

    outcome = AgentLoop(chat, desk.tools(), ENOUGH, WORDS).run(messages)

    assert desk.calls == ["look ab", "submit draft"]
    assert outcome == LoopOutcome(StopReason.FINISHED, 1, 1, handed_in=Submit(text="draft"))


def test_the_loop_goes_on_when_the_work_is_refused() -> None:
    desk, messages = Desk(refuses=1), _start()
    chat = Script(_calls(_submit("draft")), _calls(_submit("better", "10")))

    outcome = AgentLoop(chat, desk.tools(), ENOUGH, WORDS).run(messages)

    assert _results(messages)[0] == ("9", "error", "rule_violation: a rule is broken")
    assert (outcome.reason, outcome.handed_in) == (StopReason.FINISHED, Submit(text="better"))


def test_the_loop_ends_after_its_last_turn() -> None:
    chat = Script(*[_calls(_look("ab"))] * 3)

    outcome = AgentLoop(chat, _look_only(Desk()), LoopLimits(3, 10), WORDS).run([])

    assert outcome == LoopOutcome(StopReason.MAX_TURNS, turns=3, tool_calls=3)


def test_the_model_is_told_before_its_last_turn() -> None:
    words = LoopWords(
        WORDS.refused, WORDS.unknown_tool, WORDS.no_calls_left, "hand it in now", WORDS.hand_in
    )
    chat = Script(_calls(_look("ab")), _calls(_submit("draft")))

    AgentLoop(chat, Desk().tools(), LoopLimits(2, 10), words).run(_start())

    assert [UserMessage("hand it in now") in read for read in chat.read] == [False, True]


def test_calls_over_the_limit_get_an_error_result_and_the_loop_ends() -> None:
    desk, messages = Desk(), _start()
    chat = Script(_calls(_look("ab"), _look("cd", "2"), _look("ef", "3")))

    outcome = AgentLoop(chat, _look_only(desk), LoopLimits(5, 2), WORDS).run(messages)

    assert desk.calls == ["look ab", "look cd"]
    assert _results(messages)[-1] == ("3", "error", "limit_reached: no calls left")
    assert outcome == LoopOutcome(StopReason.MAX_TOOL_CALLS, turns=1, tool_calls=2)


def test_the_work_can_still_be_handed_in_when_no_calls_are_left() -> None:
    desk = Desk()
    chat = Script(_calls(_look("ab")), _calls(_look("cd")), _calls(_submit("draft")))

    outcome = AgentLoop(chat, desk.tools(), LoopLimits(5, 1), WORDS).run([])

    assert desk.calls == ["look ab", "submit draft"]
    assert (outcome.reason, outcome.turns) == (StopReason.FINISHED, 3)


def test_two_tools_cannot_share_a_name() -> None:
    with pytest.raises(ValueError, match="the same name"):
        AgentLoop(Script(), [*_look_only(Desk()), *_look_only(Desk())], ENOUGH, WORDS)


def test_the_work_is_not_taken_while_another_call_of_the_message_failed() -> None:
    desk, messages = Desk(), _start()
    chat = Script(
        _calls(_look("missing"), _submit("draft")), _calls(_look("ab", "2"), _submit("fixed", "10"))
    )

    outcome = AgentLoop(chat, desk.tools(), ENOUGH, WORDS).run(messages)

    assert _results(messages)[:2] == [
        ("1", "error", "not_found: nothing has that name"),
        ("9", "error", "rule_violation: fix the errors first"),
    ]
    assert desk.calls == ["look missing", "look ab", "submit fixed"]
    assert (outcome.turns, outcome.handed_in) == (2, Submit(text="fixed"))


def test_the_work_is_taken_when_only_the_calls_ran_out() -> None:
    desk, messages = Desk(), _start()
    chat = Script(_calls(_look("ab"), _look("cd", "2"), _submit("draft")))

    outcome = AgentLoop(chat, desk.tools(), LoopLimits(5, 1), WORDS).run(messages)

    assert _results(messages)[1] == ("2", "error", "limit_reached: no calls left")
    assert outcome.handed_in == Submit(text="draft")


def test_only_the_first_work_of_a_message_is_taken() -> None:
    desk, messages = Desk(), _start()
    chat = Script(_calls(_submit("first", "1"), _submit("second", "2")))

    outcome = AgentLoop(chat, desk.tools(), ENOUGH, WORDS).run(messages)

    assert desk.calls == ["submit first"]
    assert _results(messages)[1] == ("2", "error", "rule_violation: handed in already")
    assert outcome.handed_in == Submit(text="first")


def test_a_loop_that_can_be_ended_by_a_tool_needs_the_words_of_a_refused_work() -> None:
    words = LoopWords(WORDS.refused, WORDS.unknown_tool, WORDS.no_calls_left)

    with pytest.raises(ValueError, match="refused hand-in"):
        AgentLoop(Script(), Desk().tools(), ENOUGH, words)


def test_every_call_of_a_tool_is_traced_with_what_the_model_read() -> None:
    chat = Script(_calls(_look("ab"), ToolCall("2", "Guess", {})), _answer("Done."))

    with kept_spans() as spans:
        AgentLoop(chat, _look_only(Desk()), ENOUGH, WORDS).run(_start())
        traced = [attributes_of(found) for found in named(spans, "execute_tool ")]

    assert [found["gen_ai.tool.name"] for found in traced] == ["Look", "Guess"]
    assert traced[0]["gen_ai.tool.call.result"] == "about ab"
    assert "error.type" not in traced[0]
    assert json.loads(str(traced[1]["gen_ai.tool.call.result"])) == {
        "error": {"code": "not_found", "message": "use Look"}
    }
    assert traced[1]["error.type"] == "not_found"


def test_an_error_carries_the_hint_of_the_tool() -> None:
    messages = _start()
    chat = Script(_calls(_look("missing")), _answer("Done."))

    AgentLoop(chat, _look_only(Desk()), ENOUGH, WORDS).run(messages)

    (result,) = [message for message in messages if isinstance(message, ToolResult)]
    assert json.loads(result.text) == {
        "error": {"code": "not_found", "message": "nothing has that name", "hint": "list the words"}
    }
