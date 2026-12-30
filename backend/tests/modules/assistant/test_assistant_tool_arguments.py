"""A tool of the assistant takes its own arguments, which are checked before it reads."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest
from pydantic import BaseModel, ValidationError

from khoailanggraph.modules.assistant.infrastructure.tools import READ_TOOLS, ToolContext
from khoailanggraph.modules.assistant.infrastructure.tools.registry import assistant_read_tool

if TYPE_CHECKING:
    from collections.abc import Sequence

# The tools never read the context in these tests.
NO_CONTEXT = cast("ToolContext", object())


class _SearchArguments(BaseModel):
    query: str
    kinds: list[str] = []


async def _search(_ctx: ToolContext, arguments: _SearchArguments) -> str:
    return f"{arguments.query} in {', '.join(arguments.kinds) or 'every kind'}"


def _query_of(arguments: _SearchArguments) -> Sequence[str]:
    return (arguments.query,)


SEARCH = assistant_read_tool("search", "Finds items.", _SearchArguments, _search, _query_of)


async def test_a_tool_reads_with_its_own_arguments() -> None:
    answer = await SEARCH.run(NO_CONTEXT, {"query": "export", "kinds": ["persona"]})

    assert answer == "export in persona"
    assert SEARCH.subjects({"query": "export"}) == ("export",)


async def test_arguments_that_do_not_fit_the_model_are_refused() -> None:
    with pytest.raises(ValidationError):
        await SEARCH.run(NO_CONTEXT, {"kinds": ["persona"]})


def test_the_reads_by_key_keep_one_key_argument() -> None:
    by_key = [tool for tool in READ_TOOLS if tool.name != "search_items"]

    assert all(set(tool.arguments.model_fields) == {"key"} for tool in by_key)
