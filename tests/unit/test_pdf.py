"""KG3: the small PDF writer Themi's exports use."""

from __future__ import annotations

import io
import struct

import pypdf

from themi.drawing.pdf import Document, jpeg_size


def read(doc: Document) -> pypdf.PdfReader:
    return pypdf.PdfReader(io.BytesIO(doc.bytes()))


def test_text_reads_back_with_its_punctuation() -> None:
    doc = Document()
    doc.text("Allie · 6-month checklist", size=15, bold=True)
    doc.text("Blows “raspberries” (sticks tongue out) \\ back", right="not yet")
    text = read(doc).pages[0].extract_text()
    assert "Allie · 6-month checklist" in text
    assert "Blows “raspberries” (sticks tongue out) \\ back" in text and "not yet" in text


def test_a_long_line_wraps_and_a_full_page_starts_another() -> None:
    assert len(Document.wrap("word " * 60, 10, 200)) > 3
    doc = Document()
    for n in range(80):
        doc.text(f"line {n}")
    reader = read(doc)
    assert len(reader.pages) == 2 and "line 79" in reader.pages[1].extract_text()


def a_jpeg(width: int, height: int) -> bytes:
    """Just enough of a JPEG for its frame header: start, an APP0, the SOF0."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, height, width, 3) + b"\x00" * 9
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def test_a_jpeg_is_placed_and_anything_else_is_not() -> None:
    assert jpeg_size(a_jpeg(640, 480)) == (640, 480, 3)
    assert jpeg_size(b"\x89PNG\r\n") is None
    doc = Document()
    assert doc.image(a_jpeg(640, 480))
    assert not doc.image(b"not a picture")
    assert len(doc.page.images) == 1 and doc.page.images[0].width == 220
