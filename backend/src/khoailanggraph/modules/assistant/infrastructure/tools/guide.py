"""The read of the guide: the pages that tell a user how to use the app, one for each task.

The pages are the files of the guide, so a new page is offered as soon as it is there.
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.shared import catalogs
from khoailanggraph.shared.text import truncate

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .registry import ToolContext

# The page that defines words. The read of a term gives one word of it at a time.
_CONCEPTS = "concepts"


def concepts_page() -> str:
    """The page with the words of the app that no schema explains."""
    return catalogs.guide_page(_CONCEPTS)


@lru_cache(maxsize=1)
def task_pages() -> Mapping[str, str]:
    """The pages about a task, each name with its title."""
    return {
        name: catalogs.guide_page(name).splitlines()[0].removeprefix("# ")
        for name in catalogs.guide_pages()
        if name != _CONCEPTS
    }


def page_list() -> str:
    """The pages to choose from, each name with its title."""
    return ", ".join(f"{name} ({title})" for name, title in task_pages().items())


async def read_guide(ctx: ToolContext, key: str | None) -> str:  # noqa: RUF029 - every tool is awaited
    """One page of the guide, or the list of the pages when the key names none."""
    name = (key or "").strip().lower()
    if name not in task_pages():
        return f"The guide has these pages: {page_list()}."
    return truncate(catalogs.guide_page(name).strip(), ctx.limits.assistant_read_max_chars)
