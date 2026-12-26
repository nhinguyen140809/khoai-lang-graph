"""The text of a version in the tables: a text that is not read yet stays out of the texts of the
project until the worker keeps it."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from khoailanggraph.modules.documents.domain.document import (
    DocumentFormat,
    DocumentText,
    DocumentVersion,
    TextStatus,
    UploadedDocument,
    VersionContent,
)
from khoailanggraph.modules.documents.infrastructure.repositories import SyncSqlDocumentRepository
from khoailanggraph.modules.documents.infrastructure.tables import (
    DocumentVersionRow,
    UploadedDocumentRow,
)
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId

if TYPE_CHECKING:
    from pathlib import Path

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)


def test_a_pending_text_joins_the_texts_of_the_project_once_the_worker_keeps_it(
    tmp_path: Path,
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'documents.db'}")
    Base.metadata.create_all(engine)
    project_id, document_id, version_id = ProjectId(uuid4()), uuid4(), uuid4()
    with Session(engine) as session:
        session.add(
            UploadedDocumentRow(
                id=document_id,
                project_id=project_id,
                title="Survey",
                filename="survey.md",
                format=DocumentFormat.MD,
                latest_version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.add(
            DocumentVersionRow(
                id=version_id,
                document_id=document_id,
                version=1,
                size_bytes=8,
                text_extract="",
                storage_key="survey.bin",
                text_status=TextStatus.PENDING,
                created_at=NOW,
            )
        )
        session.commit()
        repository = SyncSqlDocumentRepository(session)
        pending = repository.version_by_id(version_id)
        texts_before = repository.latest_texts_of_project(project_id)

        assert pending is not None
        repository.save_version(pending.with_text("# Survey"))
        session.commit()

        assert texts_before == []
        assert repository.latest_texts_of_project(project_id) == [
            DocumentText(title="Survey", filename="survey.md", text="# Survey")
        ]
        assert repository.version_by_id(version_id) == DocumentVersion(
            id=version_id,
            document_id=document_id,
            version=1,
            content=VersionContent(
                size_bytes=8,
                text="# Survey",
                storage_key="survey.bin",
                text_status=TextStatus.READY,
            ),
            created_at=NOW,
        )
        assert repository.by_id(document_id) == UploadedDocument(
            id=document_id,
            project_id=project_id,
            title="Survey",
            filename="survey.md",
            format=DocumentFormat.MD,
            latest_version=1,
            created_at=NOW,
            updated_at=NOW,
        )
    engine.dispose()
