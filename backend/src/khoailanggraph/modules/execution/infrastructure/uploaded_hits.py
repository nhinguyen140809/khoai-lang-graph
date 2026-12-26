"""The documents that the user uploaded to a project, as search hits of the research of a run."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from khoailanggraph.modules.documents.adapters import sync_documents_facade
from khoailanggraph.modules.workflow import upload_hit

if TYPE_CHECKING:
    from sqlalchemy import Engine

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.search.contract import SearchHit


def uploaded_documents_as_hits(engine: Engine, project_id: ProjectId) -> list[SearchHit]:
    """The latest text of each live uploaded document of the project, as the search hits that
    the workflow takes for uploads. It opens a session of its own, since the tools of a run are
    called from its graph."""
    with Session(engine) as session:
        texts = sync_documents_facade(session).latest_texts_of_project(project_id)
    return [upload_hit(text.title, text.filename, text.text) for text in texts]
