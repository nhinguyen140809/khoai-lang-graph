"""What the export routes take from their request."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from khoailanggraph.platform.file_store import FileStore
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time


def export_files(settings: deps.CurrentSettings) -> FileStore:
    """Where the files of the exports are kept."""
    return FileStore(settings.storage.exports_dir)


ExportFiles = Annotated[FileStore, Depends(export_files)]
