"""What a project holds now, for the router to choose the step that a message needs.

The router gets names and titles, not documents: enough to know what a message refers to and what
is missing. The words of a web page or of an upload take no part in the routing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, NewType

from khoailanggraph.modules.artifacts.domain.content.items.persona import InterviewStatus
from khoailanggraph.modules.artifacts.domain.kinds.keys import key_prefixes, keys_in
from khoailanggraph.modules.artifacts.domain.kinds.links import SECTION_KIND
from khoailanggraph.modules.workflow.requirements_graph.context.open_issues import (
    is_open_question,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.kinds import (
    AMBIGUITY_ISSUE,
    ANALYZED_REQUIREMENT,
    BACKLOG_ITEM,
    CONFLICT,
    ELICITATION_PLAN,
    PERSONA,
    PERSONA_CATALOG,
    PRODUCT_BACKLOG,
    REQUIREMENT_SPECIFICATION,
    REQUIREMENTS_ANALYSIS,
    RESEARCH_CORPUS,
    SOURCE_DOCUMENT,
    SPEC_REQUIREMENT,
    VALIDATION_ISSUE,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    all_items,
    of_kind,
    without_superseded,
)
from khoailanggraph.shared.agents.context import EMPTY_INPUT
from khoailanggraph.shared.narrowing import texts_in
from khoailanggraph.shared.texts.plain_text import shorten

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

    from khoailanggraph.modules.workflow.application.ports import (
        EntryReader,
        ItemRecord,
    )

# The key of a stage in the workflow definition.
StageKey = NewType("StageKey", str)

# The longest name or title in the overview.
TITLE_LENGTH = 120
# The items of these kinds are in documents that the router does not read.
UNREAD_KINDS = (SECTION_KIND, VALIDATION_ISSUE)
UNREAD_PREFIXES = tuple(f"{prefix}-" for kind in UNREAD_KINDS for prefix in key_prefixes(kind))
INTERVIEW_WORDS = {
    InterviewStatus.NOT_STARTED: "not interviewed yet",
    InterviewStatus.IN_PROGRESS: "interview under way",
    InterviewStatus.COMPLETED: "interviewed",
}


@dataclass(frozen=True)
class ProjectHoldings:
    """What the project holds. The mappings go from the key of an item to what it says."""

    topics: Sequence[str] = ()
    stakeholder_types: Sequence[str] = ()
    # The types that no document speaks for; None until the personas were first written.
    uncovered_types: Sequence[str] | None = None
    documents: int = 0
    unread_uploads: Sequence[str] = ()
    personas: Mapping[str, str] = field(default_factory=dict)
    analyzed_requirements: int = 0
    open_points: Mapping[str, str] = field(default_factory=dict)
    specification: Mapping[str, str] = field(default_factory=dict)
    backlog: Mapping[str, str] = field(default_factory=dict)
    stage: StageKey = StageKey("")
    # The keys of the items that are not listed, such as the superseded and the settled ones.
    other_keys: Collection[str] = ()

    def listed_keys(self) -> set[str]:
        """The keys of the items that are listed one by one."""
        return {*self.personas, *self.open_points, *self.specification, *self.backlog}

    def missing_keys(self, text: str) -> list[str]:
        """The keys that the text names and the project does not have. A key of a kind that is not
        read here is left out, because nothing is known about it."""
        known = {*self.listed_keys(), *self.other_keys}
        return [
            key for key in keys_in(text) if key not in known and not key.startswith(UNREAD_PREFIXES)
        ]

    def prompt_inputs(self, messages: str) -> dict[str, str]:
        """What the router reads about the project beside the messages."""
        return {
            "missing_keys": ", ".join(self.missing_keys(messages)) or EMPTY_INPUT,
            "project": self.overview(),
            "specification": index_lines(self.specification),
            "backlog": index_lines(self.backlog),
        }

    def overview(self) -> str:
        """The plan, the documents, the personas and the analysis, for the prompt."""
        uncovered = (
            "not known yet" if self.uncovered_types is None else _listed(self.uncovered_types)
        )
        return "\n".join(
            [
                f"- topics of the plan: {_listed(self.topics)}",
                f"- kinds of stakeholders of the plan: {_listed(self.stakeholder_types)}",
                f"- kinds of stakeholders that no document speaks for: {uncovered}",
                f"- documents read: {self.documents or 'none'}",
                f"- uploaded documents not read yet: {_listed(self.unread_uploads)}",
                *_section("personas", self.personas),
                f"- analyzed requirements: {self.analyzed_requirements or 'none'}",
                *_section("open ambiguities and conflicts", self.open_points),
                f"- the run was last at: {self.stage or 'the start'}",
            ]
        )


@dataclass(frozen=True)
class ProjectReading:
    """What a project holds, with the id of each item that the router may name."""

    holdings: ProjectHoldings
    item_ids: Mapping[str, str]


def read_project(
    entries: EntryReader, project_id: str, *, stage: StageKey, unread_uploads: Sequence[str]
) -> ProjectReading:
    """Read the items that count now; a superseded one says what is no longer so."""
    plan = entries.read_artifact(project_id, ELICITATION_PLAN)
    catalog = entries.read_artifact(project_id, PERSONA_CATALOG)

    held = {
        kind: all_items(entries, entries.read_artifact(project_id, kind))
        for kind in (
            RESEARCH_CORPUS,
            REQUIREMENTS_ANALYSIS,
            REQUIREMENT_SPECIFICATION,
            PRODUCT_BACKLOG,
        )
    }
    held[PERSONA_CATALOG] = all_items(entries, catalog)
    live = {kind: without_superseded(items) for kind, items in held.items()}

    analysis = live[REQUIREMENTS_ANALYSIS]
    personas = of_kind(live[PERSONA_CATALOG], PERSONA)
    open_points = [
        item
        for item in [*of_kind(analysis, AMBIGUITY_ISSUE), *of_kind(analysis, CONFLICT)]
        if is_open_question(item)
    ]
    specification = of_kind(live[REQUIREMENT_SPECIFICATION], SPEC_REQUIREMENT)
    backlog = of_kind(live[PRODUCT_BACKLOG], BACKLOG_ITEM)
    return ProjectReading(
        holdings=ProjectHoldings(
            topics=texts_in(((plan and plan["content"]) or {}).get("topics")),
            stakeholder_types=texts_in(((plan and plan["content"]) or {}).get("stakeholder_types")),
            uncovered_types=(
                None
                if catalog is None
                else texts_in(catalog["content"].get("uncovered_stakeholder_types"))
            ),
            documents=len(of_kind(live[RESEARCH_CORPUS], SOURCE_DOCUMENT)),
            unread_uploads=[shorten(name, TITLE_LENGTH) for name in unread_uploads],
            personas={item["key"]: _persona_line(item) for item in personas},
            analyzed_requirements=len(of_kind(analysis, ANALYZED_REQUIREMENT)),
            open_points=_texts(open_points, "title"),
            specification=_texts(specification, "statement", max_chars=None),
            backlog=_texts(backlog, "title", max_chars=None),
            stage=stage,
            other_keys={item["key"] for items in held.values() for item in items},
        ),
        item_ids={
            item["key"]: item["item_id"]
            for item in [*personas, *open_points, *specification, *backlog]
        },
    )


def index_lines(entries: Mapping[str, str]) -> str:
    """One line for each entry, its key first."""
    return "\n".join(f"{key} {text}" for key, text in entries.items()) or "(none yet)"


def _persona_line(item: ItemRecord) -> str:
    content = item["content"]
    name = shorten(str(content["name"]), TITLE_LENGTH)
    heard = INTERVIEW_WORDS[
        InterviewStatus(str(content.get("interview_status") or InterviewStatus.NOT_STARTED))
    ]
    return f"{name} ({content['stakeholder_type']}), {heard}"


def _texts(
    items: Iterable[ItemRecord], name: str, max_chars: int | None = TITLE_LENGTH
) -> dict[str, str]:
    texts = {item["key"]: str(item["content"].get(name, "")) for item in items}
    if max_chars is None:
        return texts
    return {key: shorten(text, max_chars) for key, text in texts.items()}


def _listed(values: Iterable[str]) -> str:
    return "; ".join(values) or "none"


def _section(title: str, entries: Mapping[str, str]) -> list[str]:
    if not entries:
        return [f"- {title}: none"]
    return [f"- {title}:", *(f"  - {key} {text}" for key, text in entries.items())]
