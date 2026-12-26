"""What a worker deletes the stored files of a deleted project with."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.infrastructure.document_files import (
    DOCUMENT_FILES_JOB,
    LocalDocumentFileStorage,
)
from khoailanggraph.modules.exports.infrastructure.export_files import (
    EXPORT_FILES_JOB,
    LocalExportFileStorage,
)
from khoailanggraph.shared.files.file_deletion import FileDeletionHandler

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.shared.jobs import JobHandler, JobKind
    from khoailanggraph.shared.settings.storage import StorageSettings


def file_deletion_handlers(storage: StorageSettings) -> Mapping[JobKind, JobHandler]:
    """The handler of each kind of file deletion, over the directory of its files."""
    return {
        DOCUMENT_FILES_JOB: FileDeletionHandler(LocalDocumentFileStorage(storage.documents_dir)),
        EXPORT_FILES_JOB: FileDeletionHandler(LocalExportFileStorage(storage.exports_dir)),
    }


def file_deletion_limits(max_at_once: int) -> Mapping[JobKind, int]:
    """How many deletions of each kind a worker does at once."""
    return {DOCUMENT_FILES_JOB: max_at_once, EXPORT_FILES_JOB: max_at_once}
