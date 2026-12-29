"""The loop in which a model calls tools: what it runs, what the model reads, and when it ends."""

from __future__ import annotations

import json
import threading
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
from khoailanggraph.shared.agents.loop import AgentLoop, HandInWords, LoopLimits, LoopWords
from khoailanggraph.shared.agents.loop_state import StopReason
from khoailanggraph.shared.agents.tools import (
    AgentTool,
    ToolError,
    ToolErrorCode,
    ask_tool,
    read_tool,
    write_tool,
)
from support.fake_model_client import FakeModelClient
from support.traces import attributes_of, kept_spans, named

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.agents.loop import LoopOutcome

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


# Waits this long for a call that runs at the same time; far longer than a test takes.
TOGETHER_SECONDS = 5


class Write(BaseModel):
    """Write a word down."""

    word: str


class FakeDesk:
    """The tools of the tests, which note every call that reached them."""

    def __init__(self, *, refuses: int = 0, wait_seconds: float = TOGETHER_SECONDS) -> None:
        self.calls: list[str] = []
        self._refusals = refuses
        self._wait_seconds = wait_seconds
        self.signal = threading.Event()

    def look(self, args: Look) -> str:
        if args.word == "wait":
            return f"together {self.signal.wait(self._wait_seconds)}"
        if args.word == "signal":
            self.signal.set()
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

    def write(self, args: Write) -> str:
        self.calls.append(f"write {args.word}")
        return "written"

    def tools(self) -> list[AgentTool]:
        return [write_tool(Submit, ends_loop=True)(self.submit), read_tool(Look)(self.look)]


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


def _results(messages: Sequence[ChatMessage]) -> list[tuple[str, str, str]]:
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


def _look_only(desk: FakeDesk, *, parallel: bool = True) -> list[AgentTool]:
    return [read_tool(Look, parallel=parallel)(desk.look)]


def _ending(outcome: LoopOutcome) -> tuple[StopReason, int, int]:
    return outcome.reason, outcome.turns, outcome.tool_calls


def test_the_model_reads_each_result_and_ends_the_loop_by_answering() -> None:
    desk = FakeDesk()
    both = _calls(_look("cd", "2"), _look("ef", "3"))
    chat = FakeModelClient(_calls(_look("ab")), both, _answer("Done."))

    outcome = AgentLoop(chat, _look_only(desk), ENOUGH, WORDS).run(_start())

    assert (*_ending(outcome), outcome.answer) == (StopReason.ANSWERED, 3, 3, "Done.")
    assert outcome.messages[-1] == _answer("Done.")
    assert sorted(desk.calls) == ["look ab", "look cd", "look ef"]
    assert _results(outcome.messages) == [
        ("1", "success", "about ab"),
        ("2", "success", "about cd"),
        ("3", "success", "about ef"),
    ]


def test_a_conversation_only_grows() -> None:
    chat = FakeModelClient(_calls(_look("ab")), _calls(_look("cd", "2")), _answer("Done."))

    AgentLoop(chat, _look_only(FakeDesk()), ENOUGH, WORDS).run(_start())

    for earlier, later in zip(chat.read, chat.read[1:], strict=False):
        assert later[: len(earlier)] == earlier


def _invalid(call_id: str = "1") -> AssistantMessage:
    return AssistantMessage(text="", unreadable_tool_calls=(UnreadableToolCall(call_id, None),))


@pytest.mark.parametrize(
    ("wrong", "text"),
    [
        (
            _calls(_look("a")),
            "invalid_argument: refused word: String should have at least 2 characters",
        ),
        (_calls(ToolCall("1", "Guess", {})), "not_found: use Look"),
        (_invalid(), "invalid_argument: refused : the arguments are not valid JSON"),
        (_calls(_look("missing")), "not_found: nothing has that name"),
    ],
    ids=["breaks the schema", "no such tool", "not JSON", "the tool cannot do it"],
)
def test_the_model_gets_its_error_back_and_goes_on(wrong: AssistantMessage, text: str) -> None:
    chat = FakeModelClient(wrong, _calls(_look("ab", "2")), _answer("Done."))

    outcome = AgentLoop(chat, _look_only(FakeDesk()), ENOUGH, WORDS).run(_start())

    assert _results(outcome.messages) == [("1", "error", text), ("2", "success", "about ab")]
    assert outcome.tool_calls == 1


class Tag(BaseModel):
    """Tag the words."""

    words: list[str]


def test_a_list_written_as_a_json_string_is_read_as_the_list() -> None:
    tagged: list[list[str]] = []

    def tag(args: Tag) -> str:
        tagged.append(args.words)
        return "tagged"

    chat = FakeModelClient(
        _calls(
            ToolCall("1", "Tag", {"words": '["ab", "cd"]'}),
            ToolCall("2", "Tag", {"words": '[{"no": "word"}]'}),
        ),
        _answer("Done."),
    )

    outcome = AgentLoop(chat, [read_tool(Tag)(tag)], ENOUGH, WORDS).run(_start())

    assert tagged == [["ab", "cd"]]
    results = _results(outcome.messages)
    assert [status for _, status, _ in results] == ["success", "error"]
    assert results[1][2] == "invalid_argument: refused words[0]: Input should be a valid string"


def test_a_wrong_call_does_not_stop_the_next_one_of_the_same_message() -> None:
    chat = FakeModelClient(
        _calls(_look("a"), _look("missing", "2"), _look("cd", "3")), _answer("Done.")
    )

    outcome = AgentLoop(chat, _look_only(FakeDesk()), ENOUGH, WORDS).run(_start())

    assert [status for _, status, _ in _results(outcome.messages)] == ["error", "error", "success"]


@pytest.mark.parametrize(
    ("reply", "error"),
    [(_calls(_look("broken")), ConnectionError), (RuntimeError("cancelled"), RuntimeError)],
    ids=["in a tool", "in the call of the model"],
)
def test_an_error_that_is_not_of_the_model_ends_the_loop(
    reply: AssistantMessage | Exception, error: type[Exception]
) -> None:
    with pytest.raises(error):
        AgentLoop(FakeModelClient(reply), _look_only(FakeDesk()), ENOUGH, WORDS).run(_start())


def test_the_work_is_handed_in_after_the_other_calls_of_the_message() -> None:
    desk = FakeDesk()
    chat = FakeModelClient(_calls(_submit("draft"), _look("ab")))

    outcome = AgentLoop(chat, desk.tools(), ENOUGH, WORDS).run(_start())

    assert desk.calls == ["look ab", "submit draft"]
    assert (*_ending(outcome), outcome.handed_in) == (
        StopReason.FINISHED,
        1,
        1,
        Submit(text="draft"),
    )


def test_a_write_runs_after_the_calls_before_it_and_before_those_after_it() -> None:
    desk = FakeDesk()
    tools = [*_look_only(desk), write_tool(Write)(desk.write)]
    turn = _calls(_look("ab"), ToolCall("2", "Write", {"word": "cd"}), _look("ef", "3"))

    AgentLoop(FakeModelClient(turn, _answer("Done.")), tools, ENOUGH, WORDS).run(_start())

    assert desk.calls == ["look ab", "write cd", "look ef"]


# A read that is not parallel waits for the one before it, so a short wait is enough to see it.
@pytest.mark.parametrize(
    ("parallel", "wait_seconds", "together"),
    [(True, TOGETHER_SECONDS, "True"), (False, 0.2, "False")],
)
def test_only_the_reads_of_parallel_tools_run_at_the_same_time(
    *, parallel: bool, wait_seconds: float, together: str
) -> None:
    turn = _calls(_look("wait"), _look("signal", "2"))

    outcome = AgentLoop(
        FakeModelClient(turn, _answer("Done.")),
        _look_only(FakeDesk(wait_seconds=wait_seconds), parallel=parallel),
        ENOUGH,
        WORDS,
    ).run(_start())

    assert _results(outcome.messages)[0] == ("1", "success", f"together {together}")


class Ask(BaseModel):
    """Ask the user."""

    question: str


ASKING_WORDS = LoopWords(
    refused=WORDS.refused,
    unknown_tool=WORDS.unknown_tool,
    no_calls_left=WORDS.no_calls_left,
    hand_in=WORDS.hand_in,
    ask_alone="ask alone",
)


def _asking(desk: FakeDesk) -> list[AgentTool]:
    def ask(args: Ask) -> str:
        desk.calls.append(f"ask {args.question}")
        return "answered"

    return [*desk.tools(), ask_tool(Ask)(ask)]


def test_a_question_beside_other_calls_is_refused_and_the_others_run() -> None:
    desk = FakeDesk()
    chat = FakeModelClient(
        _calls(_look("ab"), ToolCall("2", "Ask", {"question": "why"})), _answer("done")
    )

    outcome = AgentLoop(chat, _asking(desk), ENOUGH, ASKING_WORDS).run(_start())

    assert desk.calls == ["look ab"]
    assert _results(outcome.messages)[1] == ("2", "error", "rule_violation: ask alone")


def test_a_question_alone_in_its_turn_is_asked() -> None:
    desk = FakeDesk()
    chat = FakeModelClient(_calls(ToolCall("2", "Ask", {"question": "why"})), _answer("done"))

    outcome = AgentLoop(chat, _asking(desk), ENOUGH, ASKING_WORDS).run(_start())

    assert desk.calls == ["ask why"]
    assert _results(outcome.messages) == [("2", "success", "answered")]


def test_a_loop_with_a_tool_that_asks_needs_the_words_of_a_refused_question() -> None:
    with pytest.raises(ValueError, match="refused question"):
        AgentLoop(FakeModelClient(), _asking(FakeDesk()), ENOUGH, WORDS)


def test_the_loop_goes_on_when_the_work_is_refused() -> None:
    chat = FakeModelClient(_calls(_submit("draft")), _calls(_submit("better", "10")))

    outcome = AgentLoop(chat, FakeDesk(refuses=1).tools(), ENOUGH, WORDS).run(_start())

    assert _results(outcome.messages)[0] == ("9", "error", "rule_violation: a rule is broken")
    assert (outcome.reason, outcome.handed_in) == (StopReason.FINISHED, Submit(text="better"))


def test_the_loop_ends_after_its_last_turn_without_the_call_of_a_tool_it_was_not_given() -> None:
    chat = FakeModelClient(*[_calls(_look("ab"))] * 3)

    outcome = AgentLoop(chat, _look_only(FakeDesk()), LoopLimits(3, 10), WORDS).run([])

    assert _ending(outcome) == (StopReason.MAX_TURNS, 3, 2)


def test_the_model_is_told_before_its_last_turn() -> None:
    words = LoopWords(
        WORDS.refused, WORDS.unknown_tool, WORDS.no_calls_left, "hand it in now", WORDS.hand_in
    )
    chat = FakeModelClient(_calls(_look("ab")), _calls(_submit("draft")))

    AgentLoop(chat, FakeDesk().tools(), LoopLimits(2, 10), words).run(_start())

    assert [UserMessage("hand it in now") in read for read in chat.read] == [False, True]


def test_the_model_is_given_only_the_tool_that_hands_in_the_work_in_its_last_turn() -> None:
    chat = FakeModelClient(_calls(_look("ab")), _calls(_submit("draft")))

    AgentLoop(chat, FakeDesk().tools(), LoopLimits(2, 10), WORDS).run(_start())

    assert chat.tools_read == [["Submit", "Look"], ["Submit"]]


def test_a_tool_that_the_model_was_not_given_in_its_last_turn_does_not_run() -> None:
    desk = FakeDesk()
    chat = FakeModelClient(_calls(_look("ab")), _calls(_look("cd")))

    outcome = AgentLoop(chat, desk.tools(), LoopLimits(2, 10), WORDS).run(_start())

    assert desk.calls == ["look ab"]
    assert _results(outcome.messages)[-1] == ("1", "error", "limit_reached: no calls left")
    assert outcome.reason == StopReason.MAX_TURNS


def test_the_model_is_given_only_the_tool_that_hands_in_the_work_once_no_calls_are_left() -> None:
    chat = FakeModelClient(_calls(_look("ab")), _calls(_submit("draft")))

    AgentLoop(chat, FakeDesk().tools(), LoopLimits(5, 1), WORDS).run(_start())

    assert chat.tools_read[-1] == ["Submit"]


def test_a_loop_without_a_tool_that_hands_in_gives_no_tool_in_its_last_turn() -> None:
    chat = FakeModelClient(_calls(_look("ab")), _answer("Done."))

    AgentLoop(chat, _look_only(FakeDesk()), LoopLimits(2, 10), WORDS).run(_start())

    assert chat.tools_read == [["Look"], []]


def test_calls_over_the_limit_get_an_error_result_and_the_loop_ends() -> None:
    desk = FakeDesk()
    chat = FakeModelClient(_calls(_look("ab"), _look("cd", "2"), _look("ef", "3")))

    outcome = AgentLoop(chat, _look_only(desk), LoopLimits(5, 2), WORDS).run(_start())

    assert sorted(desk.calls) == ["look ab", "look cd"]
    assert _results(outcome.messages)[-1] == ("3", "error", "limit_reached: no calls left")
    assert _ending(outcome) == (StopReason.MAX_TOOL_CALLS, 1, 2)


def test_the_work_can_still_be_handed_in_when_no_calls_are_left() -> None:
    desk = FakeDesk()
    chat = FakeModelClient(_calls(_look("ab")), _calls(_look("cd")), _calls(_submit("draft")))

    outcome = AgentLoop(chat, desk.tools(), LoopLimits(5, 1), WORDS).run([])

    assert desk.calls == ["look ab", "submit draft"]
    assert (outcome.reason, outcome.turns) == (StopReason.FINISHED, 3)


def test_a_tool_that_is_not_counted_still_runs_and_is_offered_when_no_calls_are_left() -> None:
    desk = FakeDesk()
    keep = write_tool(Write, counted=False)(desk.write)
    chat = FakeModelClient(
        _calls(_look("ab")),
        _calls(ToolCall("2", "Write", {"word": "cd"}), ToolCall("3", "Write", {"word": "ef"})),
        _calls(_submit("draft")),
    )

    outcome = AgentLoop(chat, [*desk.tools(), keep], LoopLimits(5, 1), WORDS).run(_start())

    assert desk.calls == ["look ab", "write cd", "write ef", "submit draft"]
    assert chat.tools_read[1:] == [["Submit", "Write"], ["Submit", "Write"]]
    assert (outcome.reason, outcome.tool_calls) == (StopReason.FINISHED, 1)


def test_two_tools_cannot_share_a_name() -> None:
    with pytest.raises(ValueError, match="the same name"):
        AgentLoop(
            FakeModelClient(), [*_look_only(FakeDesk()), *_look_only(FakeDesk())], ENOUGH, WORDS
        )


def test_the_work_is_not_taken_while_another_call_of_the_message_failed() -> None:
    desk = FakeDesk()
    chat = FakeModelClient(
        _calls(_look("missing"), _submit("draft")), _calls(_look("ab", "2"), _submit("fixed", "10"))
    )

    outcome = AgentLoop(chat, desk.tools(), ENOUGH, WORDS).run(_start())

    assert _results(outcome.messages)[:2] == [
        ("1", "error", "not_found: nothing has that name"),
        ("9", "error", "rule_violation: fix the errors first"),
    ]
    assert desk.calls == ["look missing", "look ab", "submit fixed"]
    assert (outcome.turns, outcome.handed_in) == (2, Submit(text="fixed"))


def test_the_work_is_taken_when_only_the_calls_ran_out() -> None:
    chat = FakeModelClient(_calls(_look("ab"), _look("cd", "2"), _submit("draft")))

    outcome = AgentLoop(chat, FakeDesk().tools(), LoopLimits(5, 1), WORDS).run(_start())

    assert _results(outcome.messages)[1] == ("2", "error", "limit_reached: no calls left")
    assert outcome.handed_in == Submit(text="draft")


def test_only_the_first_work_of_a_message_is_taken() -> None:
    desk = FakeDesk()
    chat = FakeModelClient(_calls(_submit("first", "1"), _submit("second", "2")))

    outcome = AgentLoop(chat, desk.tools(), ENOUGH, WORDS).run(_start())

    assert desk.calls == ["submit first"]
    assert _results(outcome.messages)[1] == ("2", "error", "rule_violation: handed in already")
    assert outcome.handed_in == Submit(text="first")


def test_a_loop_that_can_be_ended_by_a_tool_needs_the_words_of_a_refused_work() -> None:
    words = LoopWords(WORDS.refused, WORDS.unknown_tool, WORDS.no_calls_left)

    with pytest.raises(ValueError, match="refused hand-in"):
        AgentLoop(FakeModelClient(), FakeDesk().tools(), ENOUGH, words)


def test_every_call_of_a_tool_is_traced_with_what_the_model_read() -> None:
    chat = FakeModelClient(_calls(_look("ab"), ToolCall("2", "Guess", {})), _answer("Done."))

    with kept_spans() as spans:
        AgentLoop(chat, _look_only(FakeDesk()), ENOUGH, WORDS).run(_start())
        traced = {
            str(found["gen_ai.tool.name"]): found
            for found in (attributes_of(span) for span in named(spans, "execute_tool "))
        }

    assert sorted(traced) == ["Guess", "Look"]
    assert traced["Look"]["gen_ai.tool.call.result"] == "about ab"
    assert "error.type" not in traced["Look"]
    assert json.loads(str(traced["Guess"]["gen_ai.tool.call.result"])) == {
        "error": {"code": "not_found", "message": "use Look"}
    }
    assert traced["Guess"]["error.type"] == "not_found"


def test_an_error_carries_the_hint_of_the_tool() -> None:
    chat = FakeModelClient(_calls(_look("missing")), _answer("Done."))

    outcome = AgentLoop(chat, _look_only(FakeDesk()), ENOUGH, WORDS).run(_start())

    (result,) = [message for message in outcome.messages if isinstance(message, ToolResult)]
    assert json.loads(result.text) == {
        "error": {"code": "not_found", "message": "nothing has that name", "hint": "list the words"}
    }
