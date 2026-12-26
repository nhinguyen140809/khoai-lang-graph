"""Reading the plain text of an upload, one extractor for each format that the documents take. A
new format is a value in `DocumentFormat` and its extractor: in `TEXT_EXTRACTORS` for a text
format, in `extractors_by_format` for one that is read with a library."""

from __future__ import annotations

import contextlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.application.ports import TextExtractor
from khoailanggraph.modules.documents.domain.document import DocumentFormat
from khoailanggraph.modules.documents.infrastructure.extraction.docx_extraction import DocxExtractor
from khoailanggraph.modules.documents.infrastructure.extraction.pdf_extraction import PdfExtractor
from khoailanggraph.shared.texts.html_text import page_text
from khoailanggraph.shared.texts.plain_text import tidy_lines

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

# How the bytes of an upload are read as text; a byte that is not UTF-8 becomes a replacement mark.
_ENCODING = "utf-8"
_ON_BAD_BYTE = "replace"
# The indent of a JSON upload, so that its nesting can be read.
_JSON_INDENT = 2
# A text file holds no NUL byte, while most binary files do within their first bytes: the start
# of the file that is looked at, and the byte.
_SNIFFED_BYTES = 8192
_NUL = b"\x00"


@dataclass(frozen=True, slots=True)
class TextFileExtractor(TextExtractor):
    """A file of a text format, which `to_text` turns from what is written into what a reader
    sees."""

    to_text: Callable[[str], str]

    def recognizes(self, payload: bytes) -> bool:  # noqa: PLR6301 - implements a port
        """Whether the start of the file holds no NUL byte, as a text file does."""
        return _NUL not in payload[:_SNIFFED_BYTES]

    def plain_text(self, payload: bytes, max_chars: int) -> str:
        """The text of the file, with its lines tidied, cut at `max_chars`."""
        return tidy_lines(self.to_text(payload.decode(_ENCODING, errors=_ON_BAD_BYTE)))[:max_chars]


def _as_written(text: str) -> str:
    return text


def _indented_json(text: str) -> str:
    """The JSON indented, so that its nesting can be read; text that is not JSON as it is."""
    with contextlib.suppress(ValueError):
        return json.dumps(json.loads(text), ensure_ascii=False, indent=_JSON_INDENT)
    return text


TEXT_EXTRACTORS: Mapping[DocumentFormat, TextExtractor] = {
    DocumentFormat.TXT: TextFileExtractor(_as_written),
    DocumentFormat.MD: TextFileExtractor(_as_written),
    DocumentFormat.HTML: TextFileExtractor(page_text),
    DocumentFormat.JSON: TextFileExtractor(_indented_json),
}


def extractors_by_format(max_unpacked_size: int) -> Mapping[DocumentFormat, TextExtractor]:
    """The extractor of each format: the text formats of `TEXT_EXTRACTORS`, PDF, and Word with
    the most that its body may unpack to."""
    return {
        **TEXT_EXTRACTORS,
        DocumentFormat.PDF: PdfExtractor(),
        DocumentFormat.DOCX: DocxExtractor(max_unpacked_size),
    }
