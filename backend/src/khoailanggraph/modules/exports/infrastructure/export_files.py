"""Where the files of the exports are kept."""

from __future__ import annotations

from khoailanggraph.modules.exports.application.ports import ExportFileStorage
from khoailanggraph.shared.file_storage import FileStore


class LocalExportFileStorage(FileStore, ExportFileStorage):
    """The files of one directory of the local disk, as the storage of the files of the exports."""
