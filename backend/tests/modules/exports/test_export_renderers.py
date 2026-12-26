"""The files of the exports, rendered from the content of an export."""

from __future__ import annotations

import csv
import io
import json
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.artifacts import layout_of
from khoailanggraph.modules.exports.domain.export_content import (
    ExportContent,
    ExportDocument,
    MatrixColumn,
    MatrixEntry,
    MatrixRow,
    NumberedItem,
    SourceArtifact,
    SourceItem,
    TraceabilityMatrix,
)
from khoailanggraph.modules.exports.infrastructure import renderers
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind
from support.named_ids import artifact_id_of, item_id_of

if TYPE_CHECKING:
    from khoailanggraph.modules.exports.domain.export import ExportFormat

ARTIFACT = SourceArtifact(
    id=artifact_id_of("a1"),
    kind=ArtifactKind("requirement_specification"),
    title="Requirement specification",
    summary="What the platform must do.",
    version=3,
    content={"purpose": "Find mentors.", "scope": "", "out_of_scope": ["Payments", "Chat"]},
)


def _numbered(
    key: str, number: str, depth: int, kind: str, content: dict[str, object]
) -> NumberedItem:
    item = SourceItem(
        id=item_id_of(key),
        parent_id=None,
        key=key,
        kind=ItemKind(kind),
        content=content,
        is_superseded=False,
    )
    return NumberedItem(item=item, outline_number=number, depth=depth)


def _item(key: str, number: str, depth: int, **content: object) -> NumberedItem:
    base = {"title": key, "statement": f"Statement of {key}"}
    return _numbered(key, number, depth, "spec_requirement", {**base, **content})


def _content(
    documents: tuple[ExportDocument, ...],
    matrix: TraceabilityMatrix | None = None,
    title: str = "T",
) -> ExportContent:
    return ExportContent(project_name="P", template_title=title, documents=documents, matrix=matrix)


DATA = ExportContent(
    project_name="Mentors",
    template_title="Requirement specification",
    documents=(
        ExportDocument(
            ARTIFACT,
            (
                _numbered(
                    "SEC-001",
                    "1",
                    1,
                    "section",
                    {"title": "Booking", "introduction": "How a session is booked."},
                ),
                _item("REQ-001", "1.1", 2, rationale="Students lose time", priority="must"),
            ),
        ),
    ),
)


def test_markdown_names_the_project_the_document_and_every_item() -> None:
    text = renderers.markdown(DATA, layout_of)

    lines = text.splitlines()
    assert lines[0] == "# Requirement specification"
    assert "Project: Mentors" in lines
    assert "## Requirement specification" in lines
    assert "_What the platform must do._" in lines
    assert "### 1 Booking (SEC-001)" in lines
    assert "#### 1.1 REQ-001 (REQ-001)" in lines
    assert "- **Statement**: Statement of REQ-001" in lines


def test_markdown_leaves_out_a_field_without_a_value_and_lists_a_list() -> None:
    text = renderers.markdown(DATA, layout_of)

    assert "**Scope**" not in text
    assert "- **Out of scope**:\n  - Payments\n  - Chat" in text


def test_a_heading_never_goes_deeper_than_six_levels() -> None:
    deep = ExportDocument(ARTIFACT, (_item("REQ-009", "1.1.1.1.1.1.1", 9),))

    text = renderers.markdown(_content((deep,)), layout_of)

    assert "####### " not in text
    assert "###### 1.1.1.1.1.1.1 REQ-009" in text


def test_json_holds_the_artifact_and_its_items() -> None:
    document = json.loads(renderers.json_file(DATA))

    assert document["project"] == "Mentors"
    [artifact] = document["artifacts"]
    assert artifact["version"] == 3
    assert [item["key"] for item in artifact["items"]] == ["SEC-001", "REQ-001"]
    assert set(artifact["items"][0]) == {"id", "key", "kind", "outline_number", "depth", "content"}


def test_the_items_table_has_a_column_for_every_field_of_the_kinds() -> None:
    rows = list(csv.reader(io.StringIO(renderers.items_csv(DATA, layout_of))))

    header = rows[0]
    assert header[:3] == ["key", "kind", "outline_number"]
    assert "introduction" in header
    assert "statement" in header
    requirement = dict(zip(header, rows[2], strict=True))
    assert requirement["statement"] == "Statement of REQ-001"
    assert requirement["introduction"] == ""


MATRIX = TraceabilityMatrix(
    columns=(MatrixColumn("a", "Story"), MatrixColumn("b", "Need")),
    rows=(
        MatrixRow(
            {
                "a": (MatrixEntry("US-1", "Book | pay"),),
                "b": (MatrixEntry("RAW-1", "Fast"), MatrixEntry("LN-1", "Safe")),
            }
        ),
        MatrixRow({"a": (), "b": ()}),
    ),
)


def test_the_matrix_is_a_table_with_the_titles_of_its_columns() -> None:
    data = _content((), MATRIX, "Table")

    rows = list(csv.reader(io.StringIO(renderers.matrix_csv(data))))

    assert rows == [
        ["Story", "Need"],
        ["US-1 Book | pay", "RAW-1 Fast; LN-1 Safe"],
        ["", ""],
    ]


def test_the_csv_file_is_the_matrix_when_the_content_shows_it_else_the_items() -> None:
    with_matrix = _content(DATA.documents, MATRIX)

    assert renderers.table_csv(with_matrix, layout_of) == renderers.matrix_csv(with_matrix)
    assert renderers.table_csv(DATA, layout_of) == renderers.items_csv(DATA, layout_of)


def test_the_matrix_in_markdown_does_not_break_its_cells() -> None:
    text = renderers.markdown(_content((), MATRIX, "Table"), layout_of)

    assert "| US-1 Book / pay | RAW-1 Fast; LN-1 Safe |" in text.splitlines()


def test_a_transcript_names_each_speaker_by_the_participants() -> None:
    transcript = ExportDocument(
        SourceArtifact(
            id=artifact_id_of("t"),
            kind=ArtifactKind("interview_transcript"),
            title="Interview with Lan",
            summary=None,
            version=2,
            content={
                "participants": [
                    {
                        "key": "interviewer",
                        "name": "Interviewer",
                        "role": "interviewer",
                        "item_id": None,
                    },
                    {"key": "PER-001", "name": "Lan", "role": "persona", "item_id": "p"},
                ],
                "status": "completed",
                "turn_count": 1,
                "stop_reason": "interviewer_stopped",
            },
        ),
        (
            _numbered(
                "PER-001#1",
                "1",
                1,
                "interview_message",
                {"speaker": "interviewer", "content": "How do you book?", "turn": 1},
            ),
            _numbered(
                "PER-001#2",
                "2",
                1,
                "interview_message",
                {"speaker": "PER-001", "content": "At the desk.", "turn": 1},
            ),
            _numbered(
                "PER-001#3",
                "3",
                1,
                "interview_message",
                {"speaker": "stranger", "content": "Hello", "turn": 2},
            ),
        ),
    )

    text = renderers.markdown(_content((transcript,), title="Interviews"), layout_of)

    assert "**Interviewer:** How do you book?" in text
    assert "**Lan:** At the desk." in text
    assert "**stranger:** Hello" in text


@pytest.mark.parametrize("fmt", list(renderers.FILE_TYPES))
def test_every_supported_format_renders_bytes(fmt: ExportFormat) -> None:
    content = renderers.render(fmt, _content(DATA.documents, MATRIX), layout_of)

    assert isinstance(content, bytes)
    assert content.endswith(b"\n")
