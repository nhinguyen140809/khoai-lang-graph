"""What the validator writes: its verdict on the documents, its checks and the issues it found."""

from __future__ import annotations

from copy import copy
from typing import TYPE_CHECKING, Literal

from pydantic import Field, create_model, model_validator

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationVerdict,  # noqa: TC001 - pydantic resolves the annotations of a model at run time
)
from khoailanggraph.modules.artifacts.domain.content.issues import IssueSeverity  # noqa: TC001 - pydantic resolves the annotations of a model at run time
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    HandedInOutput,
    ItemDraft,
    ItemTitle,
    Notes,
    OutputModel,
    Report,
    keys_of,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    LinkRef,  # noqa: TC001
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.shared.types.open_types import ModelFields, RuntimeType


class ValidationIssueDraft(OutputModel):  # noqa: D101 - older than the rule
    ref: str
    title: ItemTitle
    category: str
    severity: IssueSeverity
    description: str
    suggestion: str | None
    flags: list[LinkRef]


class ValidationCheckDraft(OutputModel):  # noqa: D101 - older than the rule
    check: str = Field(
        description=(
            "What you checked, in the output language, such as that every requirement can be "
            "tested or that every story implements a requirement."
        )
    )
    result: str = Field(
        description="How the check came out: one of " + keys_of("check_result") + "."
    )
    note: str = Field(description="One sentence, in the output language, that says why.")


class ValidationIssueItemDraft(ValidationIssueDraft, ItemDraft):
    """An issue as a loop writes it, one of the items of a call."""


class ValidatorSubmission(HandedInOutput):
    """What the validator hands in after it wrote its issues with its tools: the verdict, the
    checks that it made and the report to the user."""

    report: Report
    status: ValidationVerdict
    checks: list[ValidationCheckDraft] = Field(
        description=(
            "Every check that you made, one entry each, so that a pass says what it passed. "
            "Cover completeness, consistency, testability and traceability."
        )
    )


class ValidatorOutput(ValidatorSubmission):
    """The whole verdict in one answer: the submission and its issues."""

    notes: Notes
    issues: list[ValidationIssueDraft]


def validator_submission_for(
    check_results: Sequence[str], refusal: Callable[[ValidatorSubmission], str | None]
) -> type[ValidatorSubmission]:
    """What the validator hands in, whose checks come out as one of `check_results`. It is refused
    with the words that `refusal` gives while the issues that the step wrote so far do not support
    it, so that the model writes what is missing first."""

    def _supported(self: ValidatorSubmission) -> ValidatorSubmission:
        refused = refusal(self)
        if refused is not None:
            raise ValueError(refused)
        return self

    one_result: RuntimeType = Literal[tuple(check_results)]
    check = create_model(
        ValidationCheckDraft.__name__,
        __base__=ValidationCheckDraft,
        result=(one_result, copy(ValidationCheckDraft.model_fields["result"])),
    )
    validators: ModelFields = {"_supported": model_validator(mode="after")(_supported)}
    return create_model(
        ValidatorSubmission.__name__,
        __base__=ValidatorSubmission,
        __validators__=validators,
        checks=(list[check], copy(ValidatorSubmission.model_fields["checks"])),
    )
