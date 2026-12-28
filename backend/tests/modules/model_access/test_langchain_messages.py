"""The messages of the app as LangChain sends them, and a message of the model as the app reads
it."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from khoailanggraph.modules.model_access.infrastructure.langchain_messages import (
    langchain_messages,
)
from khoailanggraph.shared.agents import chat_messages as app
from khoailanggraph.shared.agents.library_messages import assistant_message


def test_each_message_of_the_app_becomes_the_message_of_its_role() -> None:
    sent = langchain_messages(
        [
            app.SystemMessage("Sort."),
            app.UserMessage("This."),
            app.AssistantMessage(text='{"bin": "paper"}'),
            app.ToolResult(call_id="1", text="found"),
            app.ToolResult(call_id="2", text="gone", failed=True),
        ]
    )

    assert sent == [
        SystemMessage(content="Sort."),
        HumanMessage(content="This."),
        AIMessage(content='{"bin": "paper"}'),
        ToolMessage(content="found", tool_call_id="1", status="success"),
        ToolMessage(content="gone", tool_call_id="2", status="error"),
    ]


def test_a_message_of_the_model_goes_back_as_the_model_wrote_it() -> None:
    reasoning = {"type": "thinking", "thinking": "Look first.", "signature": "abc"}
    reply = AIMessage(
        content=[reasoning, {"type": "text", "text": "Looking."}],
        tool_calls=[{"name": "Look", "args": {"word": "ab"}, "id": "1"}],
    )

    message = assistant_message(reply)

    assert message.text == "Looking."
    assert message.tool_calls == (app.ToolCall("1", "Look", {"word": "ab"}),)
    assert langchain_messages([message]) == [reply]
    assert langchain_messages([message])[0] is reply


def test_a_call_whose_arguments_cannot_be_read_keeps_its_error() -> None:
    call = {
        "name": "Look",
        "args": "{",
        "id": "1",
        "error": "bad JSON",
        "type": "invalid_tool_call",
    }
    reply = AIMessage.model_validate({"content": "", "invalid_tool_calls": [call]})

    message = assistant_message(reply)

    assert message.tool_calls == ()
    assert message.unreadable_tool_calls == (app.UnreadableToolCall("1", "bad JSON"),)


def test_a_call_that_the_app_wrote_is_sent_as_a_call_of_the_model() -> None:
    written = app.AssistantMessage(text="", tool_calls=(app.ToolCall("7", "Look", {"word": "ab"}),))

    (sent,) = langchain_messages([written])

    assert isinstance(sent, AIMessage)
    assert [(call["id"], call["name"], call["args"]) for call in sent.tool_calls] == [
        ("7", "Look", {"word": "ab"})
    ]


MARK = {"cache_control": {"type": "ephemeral"}}


def test_without_a_cache_mark_the_stable_start_is_not_marked() -> None:
    sent = langchain_messages([app.SystemMessage("Sort.", stable_prefix_chars=5)])

    assert sent == [SystemMessage(content="Sort.")]


def test_the_stable_starts_of_the_first_two_messages_end_with_the_mark() -> None:
    sent = langchain_messages(
        [
            app.SystemMessage("Sort.", stable_prefix_chars=5),
            app.UserMessage("Plan. Task.", stable_prefix_chars=5),
        ],
        MARK,
    )

    assert sent == [
        SystemMessage(content=[{"type": "text", "text": "Sort.", **MARK}]),
        HumanMessage(
            content=[{"type": "text", "text": "Plan.", **MARK}, {"type": "text", "text": " Task."}]
        ),
    ]


def test_in_a_conversation_of_several_turns_the_last_message_is_marked_too() -> None:
    sent = langchain_messages(
        [
            app.SystemMessage("Sort.", stable_prefix_chars=5),
            app.UserMessage("Task."),
            app.AssistantMessage(text="Looking."),
            app.ToolResult(call_id="1", text="found"),
        ],
        MARK,
    )

    assert sent[1] == HumanMessage(content="Task.")
    assert sent[-1] == ToolMessage(
        content=[{"type": "text", "text": "found", **MARK}], tool_call_id="1", status="success"
    )
