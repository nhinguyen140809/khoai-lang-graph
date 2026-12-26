"""Reading the plain text of a PDF upload, page by page, until it has the characters that a
document keeps."""

from __future__ import annotations

from io import BytesIO

from pypdf import PdfReader

from khoailanggraph.modules.documents.application.ports import TextExtractor, UnreadableFileError
from khoailanggraph.shared.texts.plain_text import tidy_lines

# A PDF file names itself within its first bytes: the mark, and how far into the file readers
# look for it.
_PDF_MARK = b"%PDF-"
_MARK_WINDOW = 1024
# The password that a PDF has when it may be opened by anyone and only its editing is locked.
_NO_PASSWORD = ""
# Between the text of two pages.
_PAGE_BREAK = "\n\n"


def _texts_of_pages(reader: PdfReader, max_chars: int) -> list[str]:
    """The text of the pages in order, up to the page at which they hold `max_chars`."""
    texts: list[str] = []
    read_chars = 0
    for page in reader.pages:
        if read_chars >= max_chars:
            break
        page_text = page.extract_text()
        texts.append(page_text)
        read_chars += len(page_text)
    return texts


class PdfExtractor(TextExtractor):
    """The text of a PDF that holds text; a scanned page, which is only a picture, gives none."""

    def recognizes(self, payload: bytes) -> bool:  # noqa: PLR6301 - implements a port
        """Whether the PDF mark is at the start of the file."""
        return _PDF_MARK in payload[:_MARK_WINDOW]

    def plain_text(self, payload: bytes, max_chars: int) -> str:  # noqa: PLR6301 - implements a port
        """The text of the pages in order, read until it holds `max_chars`. A PDF that only its
        password opens cannot be read."""
        try:
            reader = PdfReader(BytesIO(payload))
            locked = reader.is_encrypted and not reader.decrypt(_NO_PASSWORD)
            texts = [] if locked else _texts_of_pages(reader, max_chars)
        # A damaged file can fail anywhere in the parser.
        except Exception as damaged:
            raise UnreadableFileError from damaged
        if locked:
            raise UnreadableFileError
        return tidy_lines(_PAGE_BREAK.join(texts))[:max_chars]
