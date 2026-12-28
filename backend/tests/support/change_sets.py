"""A change set over a project in memory, for the tests of what a change does and refuses."""

from __future__ import annotations

from dataclasses import replace
from itertools import count
from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry
from khoailanggraph.modules.artifacts.domain.kinds.keys import SchemaItemKeys
from khoailanggraph.modules.artifacts.domain.kinds.links import SECTION_KIND
from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.modules.workflow import latest_definition
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind, LinkType
from support.in_memory_entries import InMemoryEntryLookup, InMemoryKeyNumbers
from support.named_ids import artifact_id_of, item_id_of, project_id_of

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId

PROJECT = project_id_of("project-1")
OTHER_PROJECT = project_id_of("project-2")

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


def persona_content(
    name: str, grounded_in: list[str], interview_status: str = "not_started"
) -> dict[str, object]:
    return {
        "name": name,
        "stakeholder_type": "Student",
        "evaluative_dimension": "speed of booking",
        "grounded_in": grounded_in,
        "background": f"{name} studies at the university.",
        "expertise": "Booking a room.",
        "goals": ["Book fast"],
        "interests": ["Rooms"],
        "constraints": ["Classes all day"],
        "priorities": ["speed"],
        "concerns": ["Lost time"],
        "behavioral_tendencies": "Answers briefly.",
        "evidence": [
            {"observation": key, "source": "SRC-001", "quote": "I wait too long."}
            for key in grounded_in
        ],
        "interview_status": interview_status,
    }


def ambiguity_content(title: str, status: str = "open") -> dict[str, object]:
    return {
        "title": title,
        "description": f"The {title} thing can be read two ways.",
        "ambiguity_type": "vague_term",
        "ambiguous_text": title,
        "clarifying_question": f"What does {title} mean?",
        "status": status,
        "resolution": None,
    }


def conflict_content(title: str, status: str = "open") -> dict[str, object]:
    return {
        "title": title,
        "description": f"Two wishes about {title} cannot both hold.",
        "conflict_type": "goal",
        "severity": "medium",
        "proposed_resolutions": [],
        "status": status,
        "resolution": None,
    }


def spec_requirement_content(
    title: str,
    acceptance_criteria: list[str],
    requirement_type: str = "functional",
    fit_criterion: str | None = None,
) -> dict[str, object]:
    return {
        "title": title,
        "statement": f"The system shall {title}.",
        "type": requirement_type,
        "quality_category": None,
        "priority": "must",
        "rationale": "The users asked for it.",
        "acceptance_criteria": acceptance_criteria,
        "fit_criterion": fit_criterion,
        "verification_method": "test",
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
        artifact_id: ArtifactId | None = None,
        project_id: ProjectId = PROJECT,
        subject_id: ItemId | None = None,
    ) -> ArtifactEntry:
        artifact = ArtifactEntry(
            artifact_id or artifact_id_of(kind),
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
        artifact_id: ArtifactId | None = None,
        parent: str | None = None,
        project_id: ProjectId = PROJECT,
    ) -> ItemEntry:
        """An item whose id is named by its key, last under the item with the key `parent`, in
        the artifact of the analysis unless `artifact_id` is given."""
        in_artifact = artifact_id or artifact_id_of(ANALYSIS)
        parent_id = None if parent is None else item_id_of(parent)
        siblings = [item for item in self.items_of(in_artifact) if item.parent_id == parent_id]
        item = ItemEntry(
            item_id_of(key),
            project_id,
            in_artifact,
            kind,
            key,
            content,
            parent_id,
            position=len(siblings) + 1,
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
        return self.add_item(
            key, STORY, content, artifact_id=artifact_id_of(BACKLOG), parent=parent
        )

    def supersede(self, key: str) -> None:
        """Mark a saved item as one that another item took the place of."""
        item_id = item_id_of(key)
        self.items[item_id] = replace(self.items[item_id], review_status=ReviewStatus.SUPERSEDED)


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
        lambda: UUID(int=next(ids)),
    )


def places(changes: ChangeSet, artifact: ArtifactKind, parent: ItemId | None = None) -> list[str]:
    """The keys of the items under a parent in the artifact of a kind, in their order."""
    return [item.key for item in changes.entries.items_under(artifact_id_of(artifact), parent)]
