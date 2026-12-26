"""Writing a document that a project has only one of."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import ArtifactRef
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
        StepContext,
    )
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind


def write_single_artifact(  # noqa: PLR0913 - the step, the place and the words of the document
    step: StepContext,
    project_id: str,
    kind: ArtifactKind,
    *,
    title: str,
    content: dict[str, object],
    summary: str | None = None,
) -> ArtifactRef:
    """Create the document, or write a new version of the one the project has."""
    current = step.entries.read_artifact(project_id, kind)
    changes = step.changes
    if current is None:
        return changes.create_artifact(
            project_id, kind, title=title, content=content, summary=summary
        )
    written = changes.update_artifact_content(current["artifact_id"], content)
    if summary is None:
        return written
    return changes.set_artifact_summary(written["artifact_id"], summary)
