"""Where the files of the exports are kept."""

from __future__ import annotations

from khoailanggraph.modules.exports.application.ports import ExportFileStorage
from khoailanggraph.shared.files.file_storage import FileStorage
from khoailanggraph.shared.jobs import JobKind

# What deletes the files of the exports of a project after its rows are gone.
EXPORT_FILES_JOB = JobKind("delete_export_files")


class LocalExportFileStorage(FileStorage, ExportFileStorage):
    """The files of one directory of the local disk, as the storage of the files of the exports."""
