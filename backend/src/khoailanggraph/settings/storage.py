"""Where uploaded documents and export files are kept."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003 - pydantic reads the annotation at run time
from typing import Annotated

from khoailanggraph.settings.config_file import InFile
from khoailanggraph.settings.env import BACKEND_DIR, EnvSettings
from khoailanggraph.shared.types.size import Size  # noqa: TC001 - pydantic reads the annotation at run time


class StorageSettings(EnvSettings):
    """The directories of stored files and the size limit of an upload."""

    # Uploaded documents land under this directory as {uuid}.bin keys the API never returns;
    # an upload over the limit answers 422 too_large.
    documents_dir: Path = BACKEND_DIR / "data" / "documents"
    # The files of the exports land under this directory as {uuid}.bin keys the API never returns.
    exports_dir: Path = BACKEND_DIR / "data" / "exports"
    max_upload_size: Annotated[Size, InFile("storage.max_upload_size")]
