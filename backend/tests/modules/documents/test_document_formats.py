"""The text of a PDF or a Word upload: read in order, cut at the characters that a document
keeps, and refused when the file cannot be read."""

from __future__ import annotations

import zipfile
from io import BytesIO

import pytest
from docx import Document
from pypdf import PdfWriter

from khoailanggraph.modules.documents.application.ports import UnreadableFileError
from khoailanggraph.modules.documents.infrastructure.extraction.docx_extraction import DocxExtractor
from khoailanggraph.modules.documents.infrastructure.extraction.pdf_extraction import PdfExtractor
from support.documents import pdf_of

MAX_CHARS = 1000
MAX_UNPACKED_SIZE = 10_000


def _docx_of(paragraphs: list[str], rows: list[list[str]]) -> bytes:
    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    for row, cells in zip(table.rows, rows, strict=True):
        for cell, text in zip(row.cells, cells, strict=True):
            cell.text = text
    written = BytesIO()
    document.save(written)
    return written.getvalue()


def test_the_pages_of_a_pdf_are_read_in_order() -> None:
    payload = pdf_of(["Survey of students", "61 percent stop after a week"])

    assert PdfExtractor().recognizes(payload)
    assert PdfExtractor().plain_text(payload, MAX_CHARS) == (
        "Survey of students\n\n61 percent stop after a week"
    )


def test_the_text_of_a_pdf_is_cut_at_the_most_characters() -> None:
    payload = pdf_of(["first page", "second page", "third page"])

    assert PdfExtractor().plain_text(payload, 7) == "first p"


def test_a_damaged_pdf_cannot_be_read() -> None:
    payload = b"%PDF-1.4\nthis is not a PDF body"

    assert PdfExtractor().recognizes(payload)
    with pytest.raises(UnreadableFileError):
        PdfExtractor().plain_text(payload, MAX_CHARS)


def test_a_pdf_that_only_its_password_opens_cannot_be_read() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("secret")
    written = BytesIO()
    writer.write(written)

    with pytest.raises(UnreadableFileError):
        PdfExtractor().plain_text(written.getvalue(), MAX_CHARS)


def test_a_file_without_the_pdf_mark_is_not_a_pdf() -> None:
    assert not PdfExtractor().recognizes(b"MZ\x90\x00 an executable")


def test_the_paragraphs_and_table_rows_of_a_word_document_are_read_in_order() -> None:
    payload = _docx_of(
        ["Interview notes", "Users want reminders"], [["Need", "Votes"], ["Reminders", "12"]]
    )

    assert DocxExtractor(MAX_UNPACKED_SIZE).recognizes(payload)
    assert DocxExtractor(MAX_UNPACKED_SIZE).plain_text(payload, MAX_CHARS) == (
        "Interview notes\nUsers want reminders\nNeed | Votes\nReminders | 12"
    )


def test_the_text_of_a_word_document_is_cut_at_the_most_characters() -> None:
    payload = _docx_of(["Interview notes", "Users want reminders"], [["a", "b"]])

    assert DocxExtractor(MAX_UNPACKED_SIZE).plain_text(payload, 9) == "Interview"


def test_a_zip_package_without_a_word_body_is_not_a_word_document() -> None:
    written = BytesIO()
    with zipfile.ZipFile(written, "w") as package:
        package.writestr("sheet.xml", "<sheet/>")

    assert not DocxExtractor(MAX_UNPACKED_SIZE).recognizes(written.getvalue())


def test_a_word_body_that_unpacks_too_large_cannot_be_read() -> None:
    written = BytesIO()
    with zipfile.ZipFile(written, "w", compression=zipfile.ZIP_DEFLATED) as package:
        package.writestr("word/document.xml", b"\x00" * (MAX_UNPACKED_SIZE + 1))

    with pytest.raises(UnreadableFileError):
        DocxExtractor(MAX_UNPACKED_SIZE).plain_text(written.getvalue(), MAX_CHARS)
