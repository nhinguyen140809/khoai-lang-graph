"""Reading the plain text of a Word upload (DOCX), paragraph by paragraph and table by table,
until it has the characters that a document keeps."""

from __future__ import annotations

import zipfile
from io import BytesIO

from docx import Document
from docx.table import Table

from khoailanggraph.modules.documents.application.ports import TextExtractor, UnreadableFileError
from khoailanggraph.shared.texts.plain_text import tidy_lines

# A DOCX file is a ZIP package whose body is this part.
_BODY_PART = "word/document.xml"
# Between two cells of a table row, and between two blocks of the body.
_CELL_SEPARATOR = " | "
_BLOCK_BREAK = "\n"


def _body_size(payload: bytes) -> int | None:
    """The unpacked size of the body of the package; None when the bytes are not a DOCX
    package."""
    try:
        with zipfile.ZipFile(BytesIO(payload)) as package:
            return package.getinfo(_BODY_PART).file_size
    except (zipfile.BadZipFile, KeyError):
        return None


def _rows_of(table: Table) -> list[str]:
    return [_CELL_SEPARATOR.join(cell.text for cell in row.cells) for row in table.rows]


class DocxExtractor(TextExtractor):
    """The text of a Word document: its paragraphs, and the rows of its tables with their cells
    on one line. A body that unpacks to more than `max_unpacked_size` bytes is refused, so that a
    small package cannot fill the memory once unpacked."""

    def __init__(self, max_unpacked_size: int) -> None:
        self._max_unpacked_size = max_unpacked_size

    def recognizes(self, payload: bytes) -> bool:  # noqa: PLR6301 - implements a port
        """Whether the bytes are a ZIP package with the body of a Word document."""
        return _body_size(payload) is not None

    def plain_text(self, payload: bytes, max_chars: int) -> str:
        """The blocks of the body in order, read until they hold `max_chars`."""
        body_size = _body_size(payload)
        if body_size is None or body_size > self._max_unpacked_size:
            raise UnreadableFileError
        try:
            blocks: list[str] = []
            read_chars = 0
            for block in Document(BytesIO(payload)).iter_inner_content():
                if read_chars >= max_chars:
                    break
                lines = _rows_of(block) if isinstance(block, Table) else [block.text]
                blocks.extend(lines)
                read_chars += sum(len(line) for line in lines)
        # A damaged file can fail anywhere in the parser.
        except Exception as damaged:
            raise UnreadableFileError from damaged
        return tidy_lines(_BLOCK_BREAK.join(blocks))[:max_chars]
