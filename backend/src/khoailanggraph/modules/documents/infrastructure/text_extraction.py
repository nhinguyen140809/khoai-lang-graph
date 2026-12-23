"""Reading the plain text of an upload, one extractor for each format that the documents take. A
new format is a new extractor in `TEXT_EXTRACTORS`, with its value in `DocumentFormat`."""

from __future__ import annotations

import contextlib
import json
from typing import TYPE_CHECKING

from khoailanggraph.modules.documents.domain.document import DocumentFormat
from khoailanggraph.shared.html_text import page_text
from khoailanggraph.shared.text import tidy_lines

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.documents.application.ports import TextExtractor

# How the bytes of an upload are read as text; a byte that is not UTF-8 becomes a replacement mark.
_ENCODING = "utf-8"
_ON_BAD_BYTE = "replace"
# The indent of a JSON upload, so that its nesting can be read.
_JSON_INDENT = 2


def _decoded(payload: bytes) -> str:
    return payload.decode(_ENCODING, errors=_ON_BAD_BYTE)


def plain_text_of_text(payload: bytes) -> str:
    """A text or markdown file, as it comes, with its lines tidied."""
    return tidy_lines(_decoded(payload))


def plain_text_of_html(payload: bytes) -> str:
    """A web page, as the words that a reader of the page sees."""
    return tidy_lines(page_text(_decoded(payload)))


def plain_text_of_json(payload: bytes) -> str:
    """A JSON file, indented; a file that is not valid JSON is read as text."""
    raw = _decoded(payload)
    with contextlib.suppress(ValueError):
        raw = json.dumps(json.loads(raw), ensure_ascii=False, indent=_JSON_INDENT)
    return tidy_lines(raw)


TEXT_EXTRACTORS: Mapping[DocumentFormat, TextExtractor] = {
    DocumentFormat.TXT: plain_text_of_text,
    DocumentFormat.MD: plain_text_of_text,
    DocumentFormat.HTML: plain_text_of_html,
    DocumentFormat.JSON: plain_text_of_json,
}
