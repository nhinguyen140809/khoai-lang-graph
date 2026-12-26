"""The erasers of the data of a project, in the order in which a deletion runs them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.infrastructure.project_data_eraser import (
    ArtifactsProjectDataEraser,
)
from khoailanggraph.modules.assistant.infrastructure.project_data_eraser import (
    AssistantProjectDataEraser,
)
from khoailanggraph.modules.documents.infrastructure.project_data_eraser import (
    DocumentsProjectDataEraser,
)
from khoailanggraph.modules.exports.infrastructure.project_data_eraser import (
    ExportsProjectDataEraser,
)
from khoailanggraph.modules.runs.infrastructure.project_data_eraser import RunsProjectDataEraser
from khoailanggraph.modules.threads.infrastructure.project_data_eraser import (
    ThreadsProjectDataEraser,
)
from khoailanggraph.modules.trace_links.infrastructure.project_data_eraser import (
    TraceLinksProjectDataEraser,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.projects.infrastructure.dependencies import (
        ProjectDataEraserFactory,
    )


def project_data_erasers() -> Sequence[ProjectDataEraserFactory]:
    """The erasers of a project, each built over the session of the deletion. A module whose rows
    refer to the rows of another comes before it: the assistant and the runs before the threads.
    The files of the documents and the exports are deleted by jobs after the commit, so their
    place in the order is only that of their rows."""
    return [
        AssistantProjectDataEraser,
        RunsProjectDataEraser,
        TraceLinksProjectDataEraser,
        ArtifactsProjectDataEraser,
        ThreadsProjectDataEraser,
        DocumentsProjectDataEraser,
        ExportsProjectDataEraser,
    ]
