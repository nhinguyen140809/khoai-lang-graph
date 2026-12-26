"""The erasers of the data of a project, in the order in which a deletion runs them."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.infrastructure.project_data_eraser import (
    ArtifactsProjectDataEraser,
)
from khoailanggraph.modules.assistant.infrastructure.project_data_eraser import (
    AssistantProjectDataEraser,
)
from khoailanggraph.modules.documents.infrastructure.document_files import (
    LocalDocumentFileStorage,
)
from khoailanggraph.modules.documents.infrastructure.project_data_eraser import (
    DocumentsProjectDataEraser,
)
from khoailanggraph.modules.exports.infrastructure.export_files import LocalExportFileStorage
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
    from khoailanggraph.shared.settings.storage import StorageSettings


def project_data_erasers(
    storage: StorageSettings,
) -> Sequence[ProjectDataEraserFactory]:
    """The erasers of a project, each built over the session of the deletion. A module whose rows
    refer to the rows of another comes before it: the assistant and the runs before the threads.
    The modules that keep files come last, so that a failure before them loses no file."""
    return [
        AssistantProjectDataEraser,
        RunsProjectDataEraser,
        TraceLinksProjectDataEraser,
        ArtifactsProjectDataEraser,
        ThreadsProjectDataEraser,
        partial(DocumentsProjectDataEraser, files=LocalDocumentFileStorage(storage.documents_dir)),
        partial(ExportsProjectDataEraser, files=LocalExportFileStorage(storage.exports_dir)),
    ]
