"""Where uploaded documents and export files are kept."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from pydantic import PositiveInt

from khoailanggraph.shared.quantities.size import Size
from khoailanggraph.shared.settings.config_file import InFile
from khoailanggraph.shared.settings.env import BACKEND_DIR, EnvSettings


class StorageSettings(EnvSettings):
    """The directories of stored files and the limits of an upload."""

    # Uploaded documents land under this directory as {uuid}.bin keys the API never returns;
    # an upload over the limit answers 422 too_large.
    documents_dir: Path = BACKEND_DIR / "data" / "documents"
    # The files of the exports land under this directory as {uuid}.bin keys the API never returns.
    exports_dir: Path = BACKEND_DIR / "data" / "exports"
    max_upload_size: Annotated[Size, InFile("storage.max_upload_size")]
    # The most that the body of a packed upload may unpack to.
    max_unpacked_size: Annotated[Size, InFile("storage.max_unpacked_size")]
    # The most characters of the text read from an uploaded document that are kept.
    max_document_chars: Annotated[PositiveInt, InFile("storage.max_document_chars")]
