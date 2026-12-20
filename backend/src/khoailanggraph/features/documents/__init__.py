"""Source documents: the files a project member uploads as research input.

The documents feature owns the upload pipeline (bytes on disk, extracted
text in the database); the research stage of the workflow draws on the
extracted text exactly as it draws on live-search hits.
"""

from khoailanggraph.features.documents.service import list_documents

__all__ = ["list_documents"]
