"""The integrity rules fire the way the docs promise (docs/DATA_SHAPE §8)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
from khoailanggraph.modules.artifacts.domain.errors import IntegrityError, RuleName, Violation
from khoailanggraph.modules.artifacts.domain.rules.content_rules import validate_content
from khoailanggraph.modules.artifacts.domain.rules.link_rules import LinkCandidate, check_link
from khoailanggraph.modules.artifacts.domain.rules.placement_rules import (
    MAX_SECTION_DEPTH,
    check_item_in_artifact,
    check_item_tree,
    check_parent,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind, LinkType
from support.change_sets import ANALYSIS, PERSONA, PROJECT, RAW, SECTION, STORY
from support.named_ids import artifact_id_of, item_id_of

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        LinkTypeDefinition,
    )

VALID_PERSONA: dict[str, Any] = {
    "name": "Minh — 3rd-year CS student",
    "stakeholder_type": "Student",
    "occupation": "Student",
    "age_range": "20-22",
    "evaluative_dimension": "simplicity and speed of booking",
    "grounded_in": ["OBS-001"],
    "background": "A busy undergraduate.",
    "typical_day": "Lectures all day.",
    "expertise": "Basic programming",
    "current_workarounds": ["Asks seniors"],
    "vocabulary": ["quick chat"],
    "goals": ["Find a mentor"],
    "interests": ["Internships"],
    "constraints": ["Full course load"],
    "priorities": ["Relevant matches"],
    "concerns": ["Mentors who never reply"],
    "behavioral_tendencies": "Direct, concise answers.",
    "scores": [
        {
            "aspect": "tech_comfort",
            "title": "Comfort with technology",
            "score": 5,
            "rationale": "Uses his phone for everything.",
            "group": "Standard characteristics",
        }
    ],
    "evidence": [
        {
            "observation": "OBS-001",
            "source": "SRC-001",
            "quote": (
                "61% said they would stop using a tool that needs more "
                "than a few taps to book a chat."
            ),
        }
    ],
    "interview_status": "not_started",
    "face": None,
}


def placed(
    key: str, kind: ItemKind, parent: str | None = None, content: dict[str, object] | None = None
) -> ItemEntry:
    return ItemEntry(
        item_id_of(key),
        PROJECT,
        artifact_id_of(ANALYSIS),
        kind,
        key,
        content or {},
        None if parent is None else item_id_of(parent),
    )


ANALYSIS_KIND = ArtifactKind("requirements_analysis")


def make_link(
    source_id: str,
    target_id: str,
    *,
    link_type: str = "derived_from",
    source_kind: str = "spec_requirement",
    target_kind: str = "spec_requirement",
) -> LinkCandidate:
    return LinkCandidate(
        link_type=LinkType(link_type),
        source_id=item_id_of(source_id),
        source_kind=ItemKind(source_kind),
        target_id=item_id_of(target_id),
        target_kind=ItemKind(target_kind),
    )


VALID_ASSUMPTION: dict[str, Any] = {
    "title": "One administrator vets every mentor",
    "statement": "A single administrator reviews every mentor application.",
    "reasoning": "Nobody described a review team.",
    "impact_if_wrong": "Mentor onboarding would need a second reviewer.",
    "impact": 5,
    "validation_status": "unverified",
    "validation_plan": "Ask the administrator who vets mentors today.",
}


@pytest.fixture
def value_lists() -> dict[str, Any]:
    return wf.latest_definition().documents.value_lists()


@pytest.fixture
def link_types() -> dict[LinkType, LinkTypeDefinition]:
    return wf.latest_definition().documents.link_types()


class TestValidateContent:
    def test_accepts_a_valid_persona(self, value_lists: dict[str, Any]) -> None:
        assert validate_content(ItemKind("persona"), VALID_PERSONA, value_lists=value_lists) == []

    def test_rejects_an_unknown_field(self, value_lists: dict[str, Any]) -> None:
        content = {**VALID_PERSONA, "mood": "cheerful"}

        violations = validate_content(ItemKind("persona"), content, value_lists=value_lists)

        assert any("mood" in violation.message for violation in violations)

    def test_rejects_a_wrong_enum_value(self, value_lists: dict[str, Any]) -> None:
        content = {**VALID_PERSONA, "interview_status": "paused"}

        violations = validate_content(ItemKind("persona"), content, value_lists=value_lists)

        assert any(violation.path == "interview_status" for violation in violations)

    def test_value_list_fields_take_the_keys_of_their_list(
        self, value_lists: dict[str, Any]
    ) -> None:
        spec = {
            "statement": "The system shall search mentors.",
            "type": "functional",
            "quality_category": None,
            "priority": "not-a-priority",
            "rationale": "The core need.",
        }

        violations = validate_content(
            ItemKind("analyzed_requirement"), spec, value_lists=value_lists
        )

        assert any(violation.path == "priority" for violation in violations)

    def test_value_from_fields_take_the_values_of_the_named_artifact(
        self, value_lists: dict[str, Any]
    ) -> None:
        plan_values = {"elicitation_plan.stakeholder_types": ["Student", "Mentor"]}
        content = {**VALID_PERSONA, "stakeholder_type": "Wizard"}

        violations = validate_content(
            ItemKind("persona"), content, value_lists=value_lists, plan_values=plan_values
        )

        assert any(violation.rule == "plan values" for violation in violations)

    def test_a_missing_referenced_artifact_accepts_only_null(
        self, value_lists: dict[str, Any]
    ) -> None:
        content = {**VALID_PERSONA, "stakeholder_type": "Student"}

        violations = validate_content(
            ItemKind("persona"), content, value_lists=value_lists, plan_values={}
        )

        assert any(violation.rule == "plan values" for violation in violations)

    def test_an_assumption_at_impact_4_or_5_says_how_it_is_confirmed(
        self, value_lists: dict[str, Any]
    ) -> None:
        assert (
            validate_content(ItemKind("assumption"), VALID_ASSUMPTION, value_lists=value_lists)
            == []
        )

        for blank in ("", "   "):
            content = {**VALID_ASSUMPTION, "validation_plan": blank}

            violations = validate_content(ItemKind("assumption"), content, value_lists=value_lists)

            assert any(violation.rule == "assumption plan" for violation in violations)
            assert any(violation.path == "validation_plan" for violation in violations)

    def test_an_assumption_below_impact_4_may_have_no_plan(
        self, value_lists: dict[str, Any]
    ) -> None:
        content = {**VALID_ASSUMPTION, "impact": 3, "validation_plan": ""}

        assert validate_content(ItemKind("assumption"), content, value_lists=value_lists) == []


class TestPlacementRules:
    def test_an_item_kind_outside_its_artifact_is_rejected(self) -> None:
        artifacts = wf.latest_definition().documents.artifact_kinds()

        assert check_item_in_artifact(ItemKind("spec_requirement"), ANALYSIS_KIND, artifacts) != []
        assert check_item_in_artifact(ItemKind("raw_requirement"), ANALYSIS_KIND, artifacts) == []

    @pytest.mark.parametrize(
        ("parent", "kind", "content", "is_allowed"),
        [
            (None, RAW, {}, True),
            ("section", RAW, {}, True),
            ("persona", RAW, {}, False),
            ("epic", STORY, {"item_type": "user_story"}, True),
            ("epic", STORY, {"item_type": "epic"}, False),
            ("user_story", STORY, {"item_type": "user_story"}, False),
            ("epic", RAW, {}, False),
        ],
    )
    def test_parents_are_sections_or_epics(
        self, parent: str | None, kind: ItemKind, content: dict[str, object], *, is_allowed: bool
    ) -> None:
        parents = {
            "section": placed("parent", SECTION),
            "persona": placed("parent", PERSONA),
            "epic": placed("parent", STORY, content={"item_type": "epic"}),
            "user_story": placed("parent", STORY, content={"item_type": "user_story"}),
        }

        violations = check_parent(None if parent is None else parents[parent], kind, content)

        assert (violations == []) is is_allowed


class TestTreeRule:
    def test_an_item_is_not_inside_itself(self) -> None:
        items = [placed("a", SECTION, "b"), placed("b", SECTION, "a"), placed("c", RAW, "a")]

        violations = check_item_tree(items)

        assert [violation.message for violation in violations] == [
            "a would be inside itself",
            "b would be inside itself",
        ]

    def test_only_the_levels_of_sections_count(self) -> None:
        """An item in the deepest section is fine, a section there is not."""
        names = [f"s{level}" for level in range(1, MAX_SECTION_DEPTH + 1)]
        sections = [
            placed(name, SECTION, parent)
            for name, parent in zip(names, [None, *names], strict=False)
        ]
        inside = placed("raw", RAW, names[-1])

        assert check_item_tree([*sections, inside]) == []
        assert [
            violation.rule
            for violation in check_item_tree([*sections, placed("deep", SECTION, names[-1])])
        ] == [RuleName.TREE]


class TestLinks:
    def test_self_link_and_sections_are_rejected(
        self, link_types: dict[LinkType, LinkTypeDefinition]
    ) -> None:
        violations = check_link(make_link("REQ-001", "REQ-001"), link_types=link_types)
        assert any(violation.rule == "no self link" for violation in violations)

        violations = check_link(
            make_link("SEC-001", "REQ-001", source_kind="section"),
            link_types=link_types,
        )
        assert any(violation.rule == "link endpoints" for violation in violations)


def test_integrity_error_joins_violations() -> None:
    raiseable = IntegrityError(
        [
            Violation(RuleName.CONTENT, "enum mismatch", path="priority"),
            Violation(RuleName.PLAN_VALUES, "no"),
        ]
    )
    message = str(raiseable)

    assert "content at priority" in message
    assert "plan values" in message
