"""Where the bytes of the uploaded documents are kept."""

from __future__ import annotations

from khoailanggraph.modules.documents.application.ports import DocumentFileStorage
from khoailanggraph.shared.files.file_storage import FileStorage
from khoailanggraph.shared.jobs import JobKind

# What deletes the files of the documents of a project after its rows are gone.
DOCUMENT_FILES_JOB = JobKind("delete_document_files")


class LocalDocumentFileStorage(FileStorage, DocumentFileStorage):
    """The files of one directory of the local disk, as the store of the bytes of the
    documents."""
