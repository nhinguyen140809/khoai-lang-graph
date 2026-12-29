"""The stakeholder miner as a loop: an observation is written only with a quote of its document."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

import pytest

from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.nodes.stakeholder_miner_loop import (
    observation_drafts,
)
from khoailanggraph.shared.agents.tools import ToolError

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import ItemRecord

TEXT = "Commuters circle the lots\nevery morning. They park off campus when nothing is free."

DOCUMENT: ItemRecord = {
    "item_id": "id-SRC-002",
    "kind": kinds.SOURCE_DOCUMENT,
    "key": "SRC-002",
    "version": 1,
    "review_status": ReviewStatus.DRAFT,
    "content": {
        "title": "Parking survey",
        "url": "https://example.org/survey",
        "publisher": "Campus",
        "year": "2026",
        "excerpt": TEXT[:20],
        "text": TEXT,
        "origin": "web",
        "relevance_reason": "Students speak about parking.",
    },
    "links": [],
}


def _observation(evidence: str, group: str = "commuter  students") -> dict[str, Any]:
    return {
        "ref": "o1",
        "stakeholder_name": group,
        "description": "Students who drive to campus.",
        "dimension": "time to find a spot",
        "evidence": evidence,
    }


def test_a_quote_is_kept_as_the_document_writes_it_with_the_group_named_as_before() -> None:
    (observation,) = observation_drafts(cast("Any", None), DOCUMENT, ["Commuter students"])
    draft = observation.draft.model_validate(
        _observation("commuters circle the lots every morning.")
    )

    prepared = observation.prepared(draft)

    assert prepared.model_dump(include={"evidence", "stakeholder_name"}) == {
        "evidence": "Commuters circle the lots every morning.",
        "stakeholder_name": "Commuter students",
    }
    assert observation.content_of(prepared)["source"] == "SRC-002"


def test_a_quote_that_the_document_does_not_hold_is_refused_with_its_nearest_sentence() -> None:
    (observation,) = observation_drafts(cast("Any", None), DOCUMENT, [])
    draft = observation.draft.model_validate(_observation("They park far away when it is full."))

    with pytest.raises(ToolError) as refused:
        observation.prepared(draft)

    assert "SRC-002" in str(refused.value)
    assert "They park off campus when nothing is free." in str(refused.value)
