"""The rules of the exports module, over fakes in memory: the template and format of a request,
the numbering of the items, the creation of an export and who may reach it and its file."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest

from khoailanggraph.modules.exports.application.export_access import ExportAccess
from khoailanggraph.modules.exports.application.export_content_reader import ExportContentReader
from khoailanggraph.modules.exports.application.export_creation import (
    ExportCreation,
    ExportRequest,
)
from khoailanggraph.modules.exports.application.export_file_writer import ExportFileWriter
from khoailanggraph.modules.exports.application.export_request_rules import (
    FORMAT_FIELD,
    TEMPLATE_FIELD,
    ExportRequestRules,
)
from khoailanggraph.modules.exports.domain import messages
from khoailanggraph.modules.exports.domain.export import (
    Export,
    ExportFormat,
    ExportPage,
    ExportStatus,
    StoredFile,
)
from khoailanggraph.modules.exports.domain.export_content import (
    ExportContent,
    ExportDocument,
    SourceArtifact,
    SourceDocument,
    SourceItem,
    TraceabilityMatrix,
    numbered_in_outline,
)
from khoailanggraph.modules.exports.domain.export_template import ExportTemplate, ExportTemplateKey
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind
from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.user_id import UserId
from support.named_ids import artifact_id_of, item_id_of

if TYPE_CHECKING:
    from collections.abc import Collection

NOW = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
SPECIFICATION = ArtifactKind("requirement_specification")
REQUIREMENT = ItemKind("spec_requirement")
TEMPLATE = ExportTemplate(
    key=ExportTemplateKey("requirement_specification"),
    title="Requirement specification",
    artifact_kinds=(SPECIFICATION,),
    formats=("markdown", "pdf"),
)
MATRIX_TEMPLATE = ExportTemplate(
    key=ExportTemplateKey("traceability_matrix"),
    title="Traceability matrix",
    artifact_kinds=(SPECIFICATION,),
    formats=("csv",),
    shows_traceability_matrix=True,
)
RENDERABLE = frozenset({ExportFormat.MARKDOWN, ExportFormat.CSV})


def _item(item_id: str, parent_id: str | None = None, *, superseded: bool = False) -> SourceItem:
    return SourceItem(
        id=item_id_of(item_id),
        parent_id=None if parent_id is None else item_id_of(parent_id),
        key=item_id.upper(),
        kind=REQUIREMENT,
        content={},
        is_superseded=superseded,
    )


ARTIFACT = SourceArtifact(
    id=artifact_id_of("a1"),
    kind=SPECIFICATION,
    title="Specification",
    summary=None,
    version=3,
    content={},
)


class FakeProjectDocuments:
    """The documents of one project, and the kinds that were asked for."""

    def __init__(self, documents: list[SourceDocument]) -> None:
        self.documents = documents
        self.asked_kinds: list[Collection[ArtifactKind]] = []

    async def of_kinds(
        self, project_id: ProjectId, kinds: Collection[ArtifactKind]
    ) -> list[SourceDocument]:
        self.asked_kinds.append(kinds)
        return [document for document in self.documents if document.artifact.kind in kinds]


class FakeTraceabilityMatrices:
    """A matrix without rows, and how often it was read."""

    def __init__(self) -> None:
        self.reads = 0

    async def of_project(self, project_id: ProjectId) -> TraceabilityMatrix:
        self.reads += 1
        return TraceabilityMatrix(columns=(), rows=())


class FakeExportRenderers:
    """Renders the title of the content, and keeps what it rendered."""

    formats = RENDERABLE

    def __init__(self) -> None:
        self.rendered: list[ExportContent] = []

    def render(self, export_format: ExportFormat, content: ExportContent) -> bytes:
        self.rendered.append(content)
        return content.template_title.encode()

    def file_extension(self, export_format: ExportFormat) -> str:
        return {ExportFormat.MARKDOWN: "md", ExportFormat.CSV: "csv"}[export_format]


class InMemoryExportFileStorage:
    """Keeps the files in memory, under keys it counts."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def save(self, content: bytes) -> str:
        key = f"file-{len(self.files)}"
        self.files[key] = content
        return key

    def path_of(self, key: str) -> Path | None:
        return Path(key) if key in self.files else None

    async def delete(self, key: str) -> None:
        self.files.pop(key, None)


class InMemoryExportRepository:
    """The exports in memory."""

    def __init__(self) -> None:
        self.exports: dict[UUID, Export] = {}

    async def add(self, export: Export) -> None:
        self.exports[export.id] = export

    async def by_id(self, export_id: UUID) -> Export | None:
        return self.exports.get(export_id)

    async def page_of_project(
        self, project_id: ProjectId, *, cursor: int, limit: int
    ) -> ExportPage:
        return ExportPage(list(self.exports.values())[cursor : cursor + limit], None)


def _rules() -> ExportRequestRules:
    templates = {template.key: template for template in (TEMPLATE, MATRIX_TEMPLATE)}
    return ExportRequestRules(lambda: templates, RENDERABLE)


def _creation(
    exports: InMemoryExportRepository,
    documents: FakeProjectDocuments,
    *,
    matrices: FakeTraceabilityMatrices | None = None,
) -> tuple[ExportCreation, FakeExportRenderers, InMemoryExportFileStorage]:
    renderers, files = FakeExportRenderers(), InMemoryExportFileStorage()
    creation = ExportCreation(
        exports,
        _rules(),
        ExportContentReader(documents, matrices or FakeTraceabilityMatrices()),
        ExportFileWriter(renderers, files),
        clock=lambda: NOW,
        new_id=uuid4,
    )
    return creation, renderers, files


def _request(template: str = TEMPLATE.key, format_name: str = "markdown") -> ExportRequest:
    return ExportRequest(
        project_id=ProjectId(uuid4()),
        project_name=None,
        requested_by=UserId(uuid4()),
        template=template,
        format_name=format_name,
    )


def _problem_of(template: str, format_name: str) -> tuple[ErrorCode, str, str]:
    with pytest.raises(AppError) as raised:
        _rules().checked(template, format_name)
    [problem] = raised.value.errors
    return raised.value.code, problem["field"], problem["message"]


def test_a_template_that_the_workflow_does_not_list_is_refused_at_the_template() -> None:
    assert _problem_of("budget", "markdown") == (
        ErrorCode.VALIDATION_FAILED,
        TEMPLATE_FIELD,
        messages.NOT_A_TEMPLATE,
    )


def test_a_format_that_the_template_does_not_list_names_the_formats_it_lists() -> None:
    code, field, message = _problem_of(TEMPLATE.key, "csv")

    assert (code, field) == (ErrorCode.VALIDATION_FAILED, FORMAT_FIELD)
    assert message == messages.TEMPLATE_FORMATS.format(formats="markdown, pdf")


def test_a_listed_format_that_no_renderer_makes_is_not_available() -> None:
    assert _problem_of(TEMPLATE.key, "pdf") == (
        ErrorCode.VALIDATION_FAILED,
        FORMAT_FIELD,
        messages.FORMAT_NOT_AVAILABLE,
    )


def test_a_valid_request_gives_its_template_and_format() -> None:
    checked = _rules().checked(TEMPLATE.key, "markdown")

    assert (checked.template, checked.export_format) == (TEMPLATE, ExportFormat.MARKDOWN)


def test_items_are_numbered_over_the_items_of_the_file() -> None:
    items = [_item("s1"), _item("r1", "s1"), _item("r2", "s1"), _item("s2"), _item("r3", "gone")]

    numbered = numbered_in_outline(items)

    assert [(entry.outline_number, entry.depth) for entry in numbered] == [
        ("1", 1),
        ("1.1", 2),
        ("1.2", 2),
        ("2", 1),
        ("3", 1),
    ]


def test_a_superseded_item_leaves_no_gap_in_the_numbers() -> None:
    source = SourceDocument(ARTIFACT, (_item("r1"), _item("old", superseded=True), _item("r2")))

    document = ExportDocument.of(source)

    assert [(entry.item.key, entry.outline_number) for entry in document.items] == [
        ("R1", "1"),
        ("R2", "2"),
    ]


async def test_an_export_is_ready_with_its_file_and_the_versions_it_holds() -> None:
    exports = InMemoryExportRepository()
    documents = FakeProjectDocuments([SourceDocument(ARTIFACT, (_item("r1"),))])
    creation, renderers, files = _creation(exports, documents)

    export = await creation.create(_request())

    assert export.status == ExportStatus.READY
    assert export.file_name == "requirement_specification.md"
    assert export.size_bytes == len(TEMPLATE.title.encode())
    assert export.storage_key in files.files
    assert [(entry.artifact_id, entry.version) for entry in export.included_artifacts] == [
        (artifact_id_of("a1"), 3)
    ]
    assert export.created_at == NOW
    assert exports.exports == {export.id: export}
    assert documents.asked_kinds == [TEMPLATE.artifact_kinds]
    assert renderers.rendered[0].project_name == messages.UNTITLED_PROJECT


async def test_only_a_template_that_shows_the_matrix_reads_it() -> None:
    documents = FakeProjectDocuments([SourceDocument(ARTIFACT, ())])
    matrices = FakeTraceabilityMatrices()
    creation, renderers, _files = _creation(
        InMemoryExportRepository(), documents, matrices=matrices
    )

    await creation.create(_request())
    await creation.create(_request(MATRIX_TEMPLATE.key, "csv"))

    assert matrices.reads == 1
    assert [content.matrix is None for content in renderers.rendered] == [True, False]


async def test_a_project_without_a_document_of_the_template_makes_no_export() -> None:
    exports = InMemoryExportRepository()
    creation, _renderers, files = _creation(exports, FakeProjectDocuments([]))

    with pytest.raises(AppError) as raised:
        await creation.create(_request())

    assert (raised.value.code, raised.value.detail) == (
        ErrorCode.INVALID_STATE,
        messages.NO_DOCUMENT_FOR_TEMPLATE,
    )
    assert exports.exports == {}
    assert files.files == {}


def _export(owner: UserId, *, storage_key: str | None, status: ExportStatus) -> Export:
    return Export(
        id=uuid4(),
        project_id=ProjectId(uuid4()),
        requested_by=owner,
        template=TEMPLATE.key,
        format=ExportFormat.MARKDOWN,
        status=status,
        file_name="requirement_specification.md",
        size_bytes=1,
        storage_key=storage_key,
        included_artifacts=(),
        created_at=NOW,
        updated_at=NOW,
    )


def _access(
    exports: InMemoryExportRepository, files: InMemoryExportFileStorage, owner: UserId
) -> ExportAccess:
    async def can_open_project(project_id: ProjectId, user_id: UserId) -> bool:
        return user_id == owner

    return ExportAccess(exports, files, can_open_project)


async def test_an_export_of_a_project_that_the_user_may_not_open_is_not_found() -> None:
    owner = UserId(uuid4())
    exports = InMemoryExportRepository()
    export = _export(owner, storage_key=None, status=ExportStatus.PENDING)
    await exports.add(export)
    access = _access(exports, InMemoryExportFileStorage(), owner)

    assert await access.open_export(export.id, owner) == export
    for export_id, user_id in ((export.id, UserId(uuid4())), (uuid4(), owner)):
        with pytest.raises(AppError) as raised:
            await access.open_export(export_id, user_id)
        assert raised.value.detail == messages.EXPORT_NOT_FOUND


async def test_the_file_of_an_export_is_found_only_when_ready_and_stored() -> None:
    owner = UserId(uuid4())
    files = InMemoryExportFileStorage()
    key = await files.save(b"file")
    access = _access(InMemoryExportRepository(), files, owner)

    ready = _export(owner, storage_key=key, status=ExportStatus.READY)
    assert access.file_of(ready) == Path(key)
    for export in (
        _export(owner, storage_key=key, status=ExportStatus.PENDING),
        _export(owner, storage_key="gone", status=ExportStatus.READY),
    ):
        with pytest.raises(AppError) as raised:
            access.file_of(export)
        assert raised.value.detail == messages.EXPORT_FILE_GONE


def test_a_ready_export_takes_the_file_that_was_stored() -> None:
    stored = StoredFile(file_name="spec.md", size_bytes=4, storage_key="key")

    export = Export.ready(
        export_id=uuid4(),
        project_id=ProjectId(uuid4()),
        requested_by=UserId(uuid4()),
        template=TEMPLATE.key,
        export_format=ExportFormat.MARKDOWN,
        stored_file=stored,
        included_artifacts=(),
        now=NOW,
    )

    assert export.is_ready()
    assert (export.file_name, export.size_bytes, export.ready_storage_key()) == (
        "spec.md",
        4,
        "key",
    )
    assert export.updated_at == NOW
