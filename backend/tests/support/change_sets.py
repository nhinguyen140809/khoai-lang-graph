"""A change set over a project in memory, for the tests of what a change does and refuses."""

from __future__ import annotations

from itertools import count
from typing import TYPE_CHECKING

from khoailanggraph.domain.change_set import ChangeSet
from khoailanggraph.domain.entries import ArtifactEntry, ItemEntry
from khoailanggraph.domain.keys import SchemaItemKeys
from khoailanggraph.domain.links import SECTION_KIND
from khoailanggraph.modules.workflow.requirements_engineering import latest_definition
from khoailanggraph.shared.types.workflow_kinds import ArtifactKind, ItemKind, LinkType
from support.in_memory_entries import InMemoryEntryLookup, InMemoryKeyNumbers

if TYPE_CHECKING:
    from collections.abc import Mapping

PROJECT = "project-1"
OTHER_PROJECT = "project-2"

PLAN = ArtifactKind("elicitation_plan")
ANALYSIS = ArtifactKind("requirements_analysis")
BACKLOG = ArtifactKind("product_backlog")
CATALOG = ArtifactKind("persona_catalog")
TRANSCRIPT = ArtifactKind("interview_transcript")

RAW = ItemKind("raw_requirement")
ASSUMPTION = ItemKind("assumption")
SECTION = SECTION_KIND
STORY = ItemKind("backlog_item")
PERSONA = ItemKind("persona")
MESSAGE = ItemKind("interview_message")

DEPENDS_ON = LinkType("depends_on")
CONCERNS = LinkType("concerns")

TRANSCRIPT_CONTENT: dict[str, object] = {
    "participants": [
        {"item_id": "PER-001", "key": "PER-001", "name": "Lan", "role": "persona"},
        {"item_id": None, "key": "interviewer", "name": "Interviewer", "role": "interviewer"},
    ],
    "status": "in_progress",
    "turn_count": 0,
    "stop_reason": None,
    "data_coverage": [],
    "top_findings": [],
    "follow_ups": [],
}

REPORT_CONTENT: dict[str, object] = {"iteration": 1, "status": "pass", "checks": []}


def raw_content(title: str, topic: str | None = None) -> dict[str, object]:
    return {"title": title, "statement": f"The user wants the {title} thing.", "topic": topic}


def assumption_content(title: str, status: str = "unverified") -> dict[str, object]:
    return {
        "title": title,
        "statement": f"The {title} thing holds.",
        "reasoning": "Nobody said otherwise.",
        "impact_if_wrong": "The thing is built again.",
        "impact": 1,
        "validation_plan": "",
        "validation_status": status,
    }


def section_content(title: str) -> dict[str, object]:
    return {"title": title, "introduction": None}


def backlog_content(title: str, item_type: str = "user_story") -> dict[str, object]:
    is_story = item_type == "user_story"
    return {
        "item_type": item_type,
        "title": title,
        "as_a": "student" if is_story else None,
        "i_want": "a mentor" if is_story else None,
        "so_that": "I learn" if is_story else None,
        "acceptance_criteria": [],
        "priority": "must",
        "story_points": None,
        "delivery_status": "todo",
    }


def message_content(words: str) -> dict[str, object]:
    return {
        "turn": 1,
        "speaker": "PER-001",
        "content": words,
        "iteration": 0,
        "topic": None,
        "message_kind": "answer",
        "follows_up_on": None,
        "covers": [],
    }


class SavedProject(InMemoryEntryLookup):
    """The saved entries of a project: one artifact of each kind that a test needs, by its kind."""

    def __init__(self) -> None:
        super().__init__()
        self.add_artifact(PLAN, {"topics": ["Matching"], "stakeholder_types": ["student"]})
        for kind in (ANALYSIS, BACKLOG, CATALOG):
            self.add_artifact(kind)

    def add_artifact(
        self,
        kind: ArtifactKind,
        content: Mapping[str, object] | None = None,
        *,
        artifact_id: str | None = None,
        project_id: str = PROJECT,
        subject_id: str | None = None,
    ) -> ArtifactEntry:
        artifact = ArtifactEntry(
            artifact_id or kind,
            project_id,
            kind,
            kind.title(),
            content or {},
            subject_id=subject_id,
        )
        self.artifacts[artifact.id] = artifact
        return artifact

    def add_item(  # noqa: PLR0913 - the fields of an item
        self,
        key: str,
        kind: ItemKind,
        content: Mapping[str, object],
        *,
        artifact_id: str = ANALYSIS,
        parent: str | None = None,
        project_id: str = PROJECT,
    ) -> ItemEntry:
        """An item whose id is its key, last under its parent."""
        siblings = [item for item in self.items_of(artifact_id) if item.parent_id == parent]
        item = ItemEntry(
            key, project_id, artifact_id, kind, key, content, parent, position=len(siblings) + 1
        )
        self.items[item.id] = item
        return item

    def add_raw(self, key: str) -> ItemEntry:
        return self.add_item(key, RAW, raw_content(key))

    def add_section(self, key: str, parent: str | None = None) -> ItemEntry:
        return self.add_item(key, SECTION, section_content(key), parent=parent)

    def add_backlog_item(
        self, key: str, item_type: str = "user_story", parent: str | None = None
    ) -> ItemEntry:
        content = backlog_content(key, item_type)
        return self.add_item(key, STORY, content, artifact_id=BACKLOG, parent=parent)


# The last number of each counter in a project that a test filled: far above its own keys.
LAST_NUMBER = 100
COUNTERS = ("RAW", "ASM", "SEC", "PER", "backlog")


def change_set_over(saved: SavedProject) -> ChangeSet:
    ids = count(1)
    numbers = InMemoryKeyNumbers({(PROJECT, counter): LAST_NUMBER for counter in COUNTERS})
    return ChangeSet(
        saved,
        latest_definition().documents.rules(),
        SchemaItemKeys(numbers),
        lambda: f"new-{next(ids)}",
    )


def places(changes: ChangeSet, artifact_id: str, parent: str | None = None) -> list[str]:
    """The keys of the items under a parent, in their order."""
    return [item.key for item in changes.entries.items_under(artifact_id, parent)]
