"""Writing a document that a project has only one of."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from khoailanggraph.agents.requirements_engineering.ports import ArtifactSink
    from khoailanggraph.agents.requirements_engineering.state import ArtifactRef

# The documents that are written as a whole and may be written again.
SingleKind = Literal["elicitation_plan", "research_corpus", "persona_catalog"]


def write_single_artifact(  # noqa: PLR0913 - the sink, the place and the words of the document
    sink: ArtifactSink,
    project_id: str,
    kind: SingleKind,
    *,
    title: str,
    content: dict[str, object],
    summary: str | None = None,
) -> ArtifactRef:
    """Create the document, or write a new version of the one the project has."""
    current = sink.read_artifact(project_id, kind)
    if current is None:
        return sink.create_artifact(project_id, kind, title=title, content=content, summary=summary)
    written = sink.update_artifact_content(current["artifact_id"], content)
    if summary is None:
        return written
    return sink.set_artifact_summary(written["artifact_id"], summary)
