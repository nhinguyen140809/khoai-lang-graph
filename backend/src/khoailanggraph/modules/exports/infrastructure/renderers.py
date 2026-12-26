"""The files of the exports, rendered from the content of an export: no database, no files.

Each format is one function of the content: the content says whether the file shows the
traceability matrix or the documents, and the schema of each kind says how its fields read.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from khoailanggraph.modules.exports.application.ports import ExportRenderers
from khoailanggraph.modules.exports.domain.export import ExportFormat
from khoailanggraph.modules.exports.domain.export_content import (
    ExportContent,
    ExportDocument,
    MatrixEntry,
    NumberedItem,
    TraceabilityMatrix,
)
from khoailanggraph.shared.types.media_types import MediaType

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.artifacts import KindLayout
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind

# The layout of the content of a kind, as the artifacts derive it from its schema.
type KindLayouts = Callable[[ArtifactKind | ItemKind], KindLayout]
# The encoding of every file.
FILE_ENCODING = "utf-8"
# The deepest heading that Markdown has.
DEEPEST_HEADING = 6
# What joins the entries of a list, and the fields of an object, on one line.
LIST_JOINER, FIELD_JOINER = "; ", ", "
# The columns of the items table before the fields of the kinds.
ITEM_COLUMNS = ("key", "kind", "outline_number")
# The fields of a participant of a conversation: what its messages name it by, and its name.
PARTICIPANT_KEY_FIELD, PARTICIPANT_NAME_FIELD = "key", "name"


# - values -


def _text(value: object) -> str:
    """A value of a field on one line of text."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return LIST_JOINER.join(_text(entry) for entry in value)
    if isinstance(value, dict):
        return FIELD_JOINER.join(f"{key}: {_text(entry)}" for key, entry in value.items())
    return str(value)


def _lines(label: str, value: object, indent: str = "") -> list[str]:
    """A field as markdown: one line, or a list of lines for a list."""
    if value in (None, "", [], {}):
        return []
    if isinstance(value, list) and all(isinstance(entry, str) for entry in value):
        return [f"{indent}- **{label}**:", *(f"{indent}  - {entry}" for entry in value)]
    return [f"{indent}- **{label}**: {_text(value)}"]


# - markdown -


def _heading(depth: int, text: str) -> str:
    return f"{'#' * min(depth, DEEPEST_HEADING)} {text}"


def _field_value(content: Mapping[str, object], field_name: str | None) -> object:
    return None if field_name is None else content.get(field_name)


def _participant_names(document: ExportDocument, layout: KindLayout) -> dict[str, str]:
    """The name of each participant of a conversation, by the key its messages name it by."""
    listed = _field_value(document.artifact.content, layout.participants_field)
    if not isinstance(listed, list):
        return {}
    return {
        str(person[PARTICIPANT_KEY_FIELD]): str(person[PARTICIPANT_NAME_FIELD])
        for person in listed
        if isinstance(person, dict)
    }


def _transcript(document: ExportDocument, layout: KindLayout, layouts: KindLayouts) -> list[str]:
    """The messages of a conversation, each a line that starts with the name of its speaker."""
    names = _participant_names(document, layout)
    lines = []
    for numbered in document.items:
        message = numbered.item
        message_layout = layouts(message.kind)
        speaker = _text(_field_value(message.content, message_layout.role_field))
        said = _text(_field_value(message.content, message_layout.title_field))
        lines.append(f"**{names.get(speaker, speaker)}:** {said}\n")
    return lines


def _document_markdown(document: ExportDocument, layouts: KindLayouts) -> list[str]:
    artifact = document.artifact
    layout = layouts(artifact.kind)
    out = [_heading(2, artifact.title), ""]
    if artifact.summary:
        out += [f"_{artifact.summary}_", ""]
    for field in layout.fields:
        out += _lines(field.title, artifact.content.get(field.name))
    if out[-1] != "":
        out.append("")
    if layout.is_transcript:
        return [*out, *_transcript(document, layout, layouts)]
    for numbered in document.items:
        item = numbered.item
        item_layout = layouts(item.kind)
        label = f"{numbered.outline_number} {_item_title(numbered, item_layout)} ({item.key})"
        out += [_heading(numbered.depth + 2, label), ""]
        for field in item_layout.fields:
            if field.name != item_layout.title_field:
                out += _lines(field.title, item.content.get(field.name))
        out.append("")
    return out


def _item_title(numbered: NumberedItem, layout: KindLayout) -> str:
    item = numbered.item
    value = _field_value(item.content, layout.title_field)
    return value if isinstance(value, str) and value.strip() else item.key


def markdown(content: ExportContent, layouts: KindLayouts) -> str:
    """The documents as one Markdown file, an artifact after another; for a template that shows
    the matrix, the matrix as a table."""
    out = [f"# {content.template_title}", "", f"Project: {content.project_name}", ""]
    if content.matrix is not None:
        return "\n".join([*out, *_matrix_markdown(content.matrix)]).rstrip() + "\n"
    for document in content.documents:
        out += _document_markdown(document, layouts)
    return "\n".join(out).rstrip() + "\n"


def _cell(entries: Sequence[MatrixEntry]) -> str:
    return LIST_JOINER.join(f"{entry.key} {entry.title}".strip() for entry in entries)


def _matrix_markdown(matrix: TraceabilityMatrix) -> list[str]:
    titles = [column.title for column in matrix.columns]
    keys = [column.key for column in matrix.columns]
    out = ["| " + " | ".join(titles) + " |", "|" + "---|" * len(titles)]
    out += [
        "| " + " | ".join(_cell(row.cells.get(key, ())).replace("|", "/") for key in keys) + " |"
        for row in matrix.rows
    ]
    return [*out, ""]


# - json -


def _json_artifact(document: ExportDocument) -> dict[str, object]:
    artifact = document.artifact
    return {
        "id": str(artifact.id),
        "kind": artifact.kind,
        "title": artifact.title,
        "summary": artifact.summary,
        "version": artifact.version,
        "content": dict(artifact.content),
        "items": [_json_item(numbered) for numbered in document.items],
    }


def _json_item(numbered: NumberedItem) -> dict[str, object]:
    item = numbered.item
    return {
        "id": str(item.id),
        "key": item.key,
        "kind": item.kind,
        "outline_number": numbered.outline_number,
        "depth": numbered.depth,
        "content": dict(item.content),
    }


def json_file(content: ExportContent) -> str:
    """The documents as JSON: the artifacts with their items and what they say."""
    payload = {
        "project": content.project_name,
        "template": content.template_title,
        "artifacts": [_json_artifact(document) for document in content.documents],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


# - csv -


def _csv(rows: list[list[str]]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    return buffer.getvalue()


def items_csv(content: ExportContent, layouts: KindLayouts) -> str:
    """The items of the documents as a table: their key, place and every field of their kind."""
    numbered_items = [numbered for document in content.documents for numbered in document.items]
    kinds = list(dict.fromkeys(numbered.item.kind for numbered in numbered_items))
    names = list(dict.fromkeys(field.name for kind in kinds for field in layouts(kind).fields))
    rows = [[*ITEM_COLUMNS, *names]]
    rows += [
        [
            numbered.item.key,
            numbered.item.kind,
            numbered.outline_number,
            *(_text(numbered.item.content.get(name)) for name in names),
        ]
        for numbered in numbered_items
    ]
    return _csv(rows)


def matrix_csv(content: ExportContent) -> str:
    """The traceability matrix as a table: one column for each level, one row for each chain."""
    matrix = content.matrix or TraceabilityMatrix(columns=(), rows=())
    keys = [column.key for column in matrix.columns]
    rows = [[column.title for column in matrix.columns]]
    rows += [[_cell(row.cells.get(key, ())) for key in keys] for row in matrix.rows]
    return _csv(rows)


def table_csv(content: ExportContent, layouts: KindLayouts) -> str:
    """The traceability matrix as a table when the content shows it, else the items."""
    return items_csv(content, layouts) if content.matrix is None else matrix_csv(content)


# - the formats -

type Renderer = Callable[[ExportContent, KindLayouts], str]


def _without_layouts(renderer: Callable[[ExportContent], str]) -> Renderer:
    """A renderer whose file shows no field of a kind, so it needs no layout."""
    return lambda content, _layouts: renderer(content)


@dataclass(frozen=True, slots=True)
class FileType:
    """How the file of a format is sent and named, and what writes it."""

    media_type: MediaType
    # The extension of the file name, without its dot.
    extension: str
    renderer: Renderer


# The formats that can be made; a template may list more (pdf, docx), which are refused.
FILE_TYPES: Mapping[ExportFormat, FileType] = MappingProxyType(
    {
        ExportFormat.MARKDOWN: FileType(MediaType.MARKDOWN, "md", markdown),
        ExportFormat.CSV: FileType(MediaType.CSV, "csv", table_csv),
        ExportFormat.JSON: FileType(MediaType.JSON, "json", _without_layouts(json_file)),
    }
)


def render(export_format: ExportFormat, content: ExportContent, layouts: KindLayouts) -> bytes:
    """The file of the content in a format that `FILE_TYPES` lists, its fields laid out as
    `layouts` says."""
    return FILE_TYPES[export_format].renderer(content, layouts).encode(FILE_ENCODING)


class FileRenderers(ExportRenderers):
    """The renderers of this module, one function for each format, with the layouts of the kinds
    that the artifacts give."""

    formats = frozenset(FILE_TYPES)

    def __init__(self, layouts: KindLayouts) -> None:
        self._layouts = layouts

    def render(self, export_format: ExportFormat, content: ExportContent) -> bytes:
        """The file of the content in the format."""
        return render(export_format, content, self._layouts)

    def file_extension(self, export_format: ExportFormat) -> str:  # noqa: PLR6301 - implements a port
        """The extension of the file name of the format, without its dot."""
        return FILE_TYPES[export_format].extension
