"""What the requirement engineer writes besides its requirements, however its role runs: the frame
of the specification, and the open questions of the analysis that the specification settles."""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from khoailanggraph.modules.artifacts.domain.errors import StaleItemError
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
from khoailanggraph.modules.workflow.requirements_graph.context.open_issues import (
    is_open_question,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
        ResolutionDraft,
        SpecificationSubmission,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext

logger = structlog.get_logger(__name__)

# The title of the specification of a project, which the step creates when there is none yet.
SPECIFICATION_TITLE = "Requirement specification"


def frame_of(submission: SpecificationSubmission) -> dict[str, object]:
    """The content of the specification apart from its requirements: its purpose, its scope, what
    is out of scope, and the definitions of its terms."""
    return {
        "purpose": submission.purpose,
        "scope": submission.scope,
        "out_of_scope": submission.out_of_scope,
        "definitions": [item.model_dump(mode="json") for item in submission.definitions],
    }


def close_resolved(
    step: StepContext,
    analysis_items: Sequence[ItemRecord],
    resolutions: Sequence[ResolutionDraft],
) -> None:
    """The questions this specification answers are closed on the analysis itself.

    An ambiguity left open is a hole the validator reports again in every iteration and a tester
    can never fill, so the requirement that settles it records the decision where the question was
    raised. A question that is not open (already resolved, dismissed, or written by another run) is
    left as it is.
    """
    open_questions: dict[str, ItemRecord] = {
        str(entry["key"]): entry for entry in analysis_items if is_open_question(entry)
    }
    for resolution in resolutions:
        entry = open_questions.get(str(resolution.ambiguity))
        if entry is None:
            logger.warning(
                "resolution of a question that is not open",
                ambiguity=resolution.ambiguity,
            )
            continue
        try:
            step.changes.update_item_content(
                str(entry["item_id"]),
                {"status": "resolved", "resolution": str(resolution.resolution)},
                reason=ChangeReason.GENERATED,
                expected_version=int(entry["version"]),
            )
        except StaleItemError:
            logger.warning(
                "question changed while the step closed it",
                ambiguity=resolution.ambiguity,
            )
