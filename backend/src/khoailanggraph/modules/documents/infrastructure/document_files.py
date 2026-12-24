"""Where the bytes of the uploaded documents are kept."""

from __future__ import annotations

from khoailanggraph.modules.documents.application.ports import DocumentFileStore
from khoailanggraph.platform.file_store import FileStore


class LocalDocumentFileStore(FileStore, DocumentFileStore):
    """The files of one directory of the local disk, as the store of the bytes of the
    documents."""
