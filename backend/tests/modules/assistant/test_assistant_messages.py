"""The sample messages of the assistant: the tools find in the sample project what each answer is to
say, and the measuring script judges an answer as the entry says. No model is called."""

from __future__ import annotations

import re
from collections import Counter
from typing import TYPE_CHECKING, Any

import pytest

from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.accounts.infrastructure.tables import UserRow
from khoailanggraph.modules.artifacts.domain.content.registry import schema_dict
from khoailanggraph.modules.assistant import DecisionKind, ToolName
from khoailanggraph.modules.assistant.adapters import AssistantSettings
from khoailanggraph.modules.assistant.infrastructure.tools import ToolContext, run_tool
from khoailanggraph.modules.assistant.infrastructure.tools.reads import known_tools
from khoailanggraph.modules.projects.infrastructure.tables import ProjectRow
from khoailanggraph.modules.workflow import RunConfig
from khoailanggraph.modules.workflow.definition.catalogs import command_catalog
from support.scripts import load_script

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from pydantic import JsonValue

script = load_script("measure_assistant")
PROJECT, MESSAGES = script.read_file()
ANSWERED = [message for message in MESSAGES if message.kind == DecisionKind.GENERAL]


def _named(message: Any) -> str:
    return str(message.key)


@pytest.fixture
async def sample() -> AsyncIterator[Any]:
    async with script.sample_project(PROJECT, MESSAGES) as opened:
        yield opened


def test_the_messages_cover_every_kind_and_have_their_own_keys() -> None:
    assert {message.kind for message in MESSAGES} == {kind.value for kind in DecisionKind}
    assert max(Counter(message.key for message in MESSAGES).values()) == 1


@pytest.mark.parametrize("message", MESSAGES, ids=_named)
def test_an_entry_names_tools_and_commands_that_exist(message: Any) -> None:
    assert {tool for tool, _key in message.reads} <= set(ToolName)
    assert set(message.commands or ()) <= set(command_catalog())
    for pattern in [*message.says, *message.never_says]:
        re.compile(pattern)
    if message.kind != DecisionKind.GENERAL:
        assert not message.reads
        assert message.commands is None, "only an answer has commands"


def test_the_sample_project_uses_the_fields_of_the_documents() -> None:
    documents = PROJECT["documents"]
    for entry in [*documents, *(item for document in documents for item in document["items"])]:
        assert set(entry["content"]) <= set(schema_dict(entry["kind"])["properties"])


def _arguments(tool: str, text: str) -> dict[str, JsonValue]:
    """The text of an entry as the first argument of the tool: the key of a read, the query of a
    search."""
    first_argument = next(iter(known_tools()[tool].arguments.model_fields))
    return {first_argument: text}


@pytest.mark.parametrize("message", ANSWERED, ids=_named)
async def test_the_tools_find_what_the_reply_is_to_say(sample: Any, message: Any) -> None:
    async with sample.sessions() as session:
        project = await session.get_one(ProjectRow, sample.project_id)
        context = ToolContext(
            session,
            project,
            await session.get_one(UserRow, project.owner_id),
            default_budget_usd=None,
            run_config=RunConfig(models={}, review_checkpoints=[]),
            limits=AssistantSettings(),
        )
        found = [
            await run_tool(tool, context, _arguments(tool, text)) for tool, text in message.reads
        ]

    known = "\n".join([message.message, *found])
    for pattern in message.says:
        assert re.search(pattern, known, re.IGNORECASE), f"nothing read says {pattern}"


async def test_a_message_gets_a_reply_from_the_sample_project(sample: Any) -> None:
    """With the scripted model: the script asks the real assistant, tools and all."""
    message = next(message for message in MESSAGES if message.key == "known_key")

    answer = await script.ask(sample, message, get_settings())

    assert answer.kind == DecisionKind.GENERAL
    assert answer.tools == ("read_item",)


GOOD = {
    "kind": "general",
    "text": "REQ-099 does not exist.",
    "tools": ("read_item", "search_items"),
    "commands": ("open_item",),
}


@pytest.mark.parametrize(
    ("changed", "wrong"),
    [
        ({}, []),
        ({"tools": ("read_item", "search_items", "latest_run")}, []),
        ({"text": "req-099 is missing."}, []),
        ({"kind": "workflow"}, ["kind"]),
        ({"tools": ("read_item",)}, ["reads"]),
        ({"text": "I found nothing."}, ["words"]),
        ({"text": "REQ-099 is missing, so take REQ-001."}, ["words"]),
        ({"commands": ()}, ["commands"]),
        ({"commands": ("open_item", "open_settings")}, ["commands"]),
    ],
)
def test_a_reply_is_judged_part_by_part(changed: dict[str, Any], wrong: list[str]) -> None:
    message = script.Message(
        key="k",
        message="Open REQ-099.",
        kind="general",
        reads=[("read_item", "REQ-099"), ("search_items", "x")],
        says=["REQ-099"],
        never_says=["REQ-001"],
        commands=["open_item"],
    )
    verdict = script.judge(message, script.Answer(**{**GOOD, **changed}))
    assert [part for part in script.PARTS if not getattr(verdict, part)] == wrong


def test_what_an_entry_leaves_out_is_not_judged() -> None:
    message = script.Message(key="k", message="Hello", kind="workflow")
    answer = script.Answer(kind="workflow", commands=("open_item",))
    assert script.judge(message, answer) == script.Verdict(
        kind=True, reads=True, words=True, commands=True
    )
