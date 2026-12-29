"""The validator as a loop: when it may hand in its verdict."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationVerdict,
)
from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.nodes.validator_loop import (
    submission_refusal,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.validation_outputs import (
    ValidatorSubmission,
)

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import ItemRecord

UNTESTABLE = {"REQ-004": "no acceptance criterion"}


def _issue(key: str, severity: str, flags: list[str]) -> ItemRecord:
    return {
        "item_id": f"id-{key}",
        "kind": kinds.VALIDATION_ISSUE,
        "key": key,
        "version": 1,
        "review_status": ReviewStatus.DRAFT,
        "content": {"title": "A gap", "severity": severity},
        "links": [{"link_type": kinds.FLAGS, "targets": flags, "quotes": {}}],
    }


def _submission(status: ValidationVerdict) -> ValidatorSubmission:
    answer: dict[str, Any] = {
        "report": "The documents were checked.",
        "status": status,
        "checks": [],
        "notes": [{"kind": "doing", "text": "I am checking the documents."}],
    }
    return ValidatorSubmission.model_validate(answer)


def test_a_verdict_is_refused_while_a_requirement_that_cannot_be_tested_has_no_issue() -> None:
    refused = submission_refusal(_submission(ValidationVerdict.FAIL), [], UNTESTABLE)

    assert refused is not None
    assert "REQ-004 has no acceptance criterion" in refused


def test_a_pass_is_refused_while_a_serious_issue_is_written() -> None:
    issues = [_issue("VAL-001", "high", ["REQ-004"])]

    refused = submission_refusal(_submission(ValidationVerdict.PASS), issues, UNTESTABLE)

    assert refused is not None
    assert "VAL-001" in refused


def test_a_verdict_that_the_issues_support_is_handed_in() -> None:
    issues = [_issue("VAL-001", "high", ["REQ-004"])]

    assert submission_refusal(_submission(ValidationVerdict.FAIL), issues, UNTESTABLE) is None
    assert submission_refusal(_submission(ValidationVerdict.PASS), [], {}) is None
