"""What the validator writes: its verdict on the documents, its checks and the issues it found."""

from __future__ import annotations

from pydantic import Field

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationVerdict,  # noqa: TC001 - pydantic resolves the annotations of a model at run time
)
from khoailanggraph.modules.artifacts.domain.content.issues import IssueSeverity  # noqa: TC001 - pydantic resolves the annotations of a model at run time
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    ItemTitle,
    NarratedOutput,
    OutputModel,
    Report,
    keys_of,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    LinkRef,  # noqa: TC001
)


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


class ValidatorOutput(NarratedOutput):  # noqa: D101 - older than the rule
    report: Report
    status: ValidationVerdict
    checks: list[ValidationCheckDraft] = Field(
        description=(
            "Every check that you made, one entry each, so that a pass says what it passed. "
            "Cover completeness, consistency, testability and traceability."
        )
    )
    issues: list[ValidationIssueDraft]
