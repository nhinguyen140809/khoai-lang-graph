"""Says who speaks in the pages that a search found, so that the agent sees at once whether it found
the people of the study or only text about them.

A model gives every page a label and copies the words that show it. A label without words that are
really in the page does not count. Labels only order the pages, they never remove one, because the
model can be wrong.
"""

from __future__ import annotations

import json
import re
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

import structlog
from pydantic import Field, ValidationError

from khoailanggraph.modules.workflow.requirements_graph.definition import workflow_definition
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import OutputModel
from khoailanggraph.shared.agents.chat_messages import SystemMessage, UserMessage
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
        AgentSettings,
    )
    from khoailanggraph.shared.agents.chat_messages import AssistantMessage
    from khoailanggraph.shared.agents.model_client import Chat

logger = structlog.get_logger(__name__)


class Voice(StrEnum):
    """Who speaks in a page."""

    FIRST_HAND = "first_hand"
    REPORTED = "reported"
    # The model gave no label, or could not show the words for it.
    UNKNOWN = "unknown"
    NONE = "none"
    # Whoever speaks, it is not about the study.
    OFF_TOPIC = "off_topic"


# The voices of the people of the study, heard or reported. They need a quote.
HEARD = frozenset({Voice.FIRST_HAND, Voice.REPORTED})
# What comes first. A study is worth as much as a post, so the search keeps deciding between them.
_RANK = {
    Voice.FIRST_HAND: 0,
    Voice.REPORTED: 0,
    Voice.UNKNOWN: 1,
    Voice.NONE: 2,
    Voice.OFF_TOPIC: 3,
}


class PageLabel(OutputModel):
    """The label of one page."""

    number: int = Field(description="The number of the page.")
    on_topic: bool = Field(
        description=(
            "Whether the page is about the situation of the product idea, for these people or for "
            "people like them."
        )
    )
    voice: Literal[Voice.FIRST_HAND, Voice.REPORTED, Voice.NONE, Voice.UNKNOWN]
    quote: str = Field(
        default="",
        description=(
            "For `first_hand` and `reported`: one run of five to twelve words, copied exactly "
            "from the text of the page, in which the people speak or are reported. Otherwise empty."
        ),
    )


class PageLabels(OutputModel):
    """Say who speaks in each page."""

    pages: list[PageLabel]


GRADING_TASK = load_text(workflow_definition.GRAPH_PACKAGE, "_page_grading", 1)
PAGES = load_text(workflow_definition.GRAPH_PACKAGE, "_searched_pages", 1)


def voices_of(
    chat: Chat,
    idea: str,
    query: str,
    pages: Sequence[Mapping[str, object]],
    limits: AgentSettings,
) -> list[Voice]:
    """Who speaks in each of the pages, in their order. `chat` asks the model (bound to
    `PageLabels`). An answer that cannot be read leaves every page unknown."""
    if not pages:
        return []
    length = limits.page_grading_max_page_chars
    texts = [f"{page['title']} {str(page['text'])[:length]}" for page in pages]
    lines = [
        json.dumps(
            {"number": number, "publisher": page["publisher"], "text": text}, ensure_ascii=False
        )
        for number, (page, text) in enumerate(zip(pages, texts, strict=True), start=1)
    ]
    brief = fill(PAGES, {"idea": idea, "query": query, "pages": "\n".join(lines)})
    labels = _labels_in(chat([SystemMessage(GRADING_TASK), UserMessage(brief)]))
    fewest = limits.page_grading_min_quote_words
    return [_proven(labels.get(number), text, fewest) for number, text in enumerate(texts, start=1)]


def best_first[PageT](pages: Sequence[PageT], voices: Sequence[Voice]) -> list[tuple[PageT, Voice]]:
    """The pages with their voices, the most useful voice first and otherwise in their order."""
    return sorted(zip(pages, voices, strict=True), key=lambda graded: _RANK[graded[1]])


def _labels_in(reply: AssistantMessage) -> dict[int, PageLabel]:
    for call in reply.tool_calls:
        try:
            return {
                label.number: label for label in PageLabels.model_validate(call.arguments).pages
            }
        except ValidationError as exc:
            logger.warning("page labels refused", error=exc.errors()[0]["msg"])
    return {}


def _proven(label: PageLabel | None, text: str, min_quote_words: int) -> Voice:
    """The voice of a label, or unknown when it needs a quote that the text does not have."""
    if label is None:
        return Voice.UNKNOWN
    if not label.on_topic:
        return Voice.OFF_TOPIC
    quote = _words(label.quote)
    proven = len(quote.split()) >= min_quote_words and f" {quote} " in f" {_words(text)} "
    return label.voice if proven or label.voice not in HEARD else Voice.UNKNOWN


def _words(text: str) -> str:
    """The words alone, so that marks, case and line breaks do not matter in a comparison."""
    return " ".join(re.findall(r"\w+", text.casefold()))
