"""What the corpus builder writes when it works with tools: the pages of its search that it keeps,
each named by the id that the search gave it, and what it hands in about the corpus as a whole."""

from __future__ import annotations

from pydantic import Field

from khoailanggraph.modules.artifacts.domain.content.items import SourceOrigin
from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey  # noqa: TC001 - pydantic reads the annotations of the model at run time
from khoailanggraph.modules.workflow.requirements_graph.definition.value_lists import (
    SOURCE_TYPE_VALUE_LIST,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    AgentNotes,
    HandedInOutput,
    ItemDraft,
    Rationale,
    Report,
    keys_of,
)


class SourceSelection(ItemDraft):
    """A page that the corpus keeps, named by its id; the step copies the page itself, so that
    the corpus holds only what the search found."""

    hit_id: str = Field(
        description=(
            "The id of the page, as the results of the search or the list of uploads give it, "
            "such as `H3`."
        )
    )
    source_type: ListedKey = Field(
        description=f"What kind of document this is: one of {keys_of(SOURCE_TYPE_VALUE_LIST)}."
    )
    relevance_reason: Rationale = Field(
        description="Why the stakeholders of the plan speak in this page, in one or two sentences."
    )


class SelectedSource(SourceSelection):
    """A kept page as the corpus holds it: the choice of the model and the page that the search
    found."""

    title: str
    url: str
    publisher: str
    year: str = ""
    excerpt: str
    text: str = ""
    origin: SourceOrigin = SourceOrigin.WEB


class CorpusSubmission(HandedInOutput):
    """What the corpus builder hands in after it kept the pages with its tools: the report to the
    user, why the corpus as a whole fits the plan, and its notes for the later steps."""

    report: Report
    selection_rationale: Rationale
    agent_notes: AgentNotes
