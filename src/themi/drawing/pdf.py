"""A small PDF writer for pages Themi exports (KG3's checklist for the visit, KG4's story):
lines of text in the standard Helvetica fonts, wrapped to the page, and JPEG photos. No
dependency: PDF's own text operators, and a JPEG goes in as it is (DCTDecode).

Text is Windows-1252, the standard fonts' encoding; a character outside it shows as "?"."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field

WIDTH, HEIGHT = 612.0, 792.0  # US Letter, in points
MARGIN = 48.0
AVERAGE = 0.5  # Helvetica's average width, in ems, for wrapping (bold a little wider)


@dataclass
class _Text:
    x: float
    y: float
    text: str
    size: float
    bold: bool
    grey: bool


@dataclass
class _Image:
    x: float
    y: float
    width: float
    height: float
    jpeg: bytes
    pixels: tuple[int, int, int]  # width, height, components


@dataclass
class Page:
    texts: list[_Text] = field(default_factory=list)
    images: list[_Image] = field(default_factory=list)


def jpeg_size(data: bytes) -> tuple[int, int, int] | None:
    """A JPEG's width, height and colour components, from its frame header; None if it
    isn't a JPEG this writer can place."""
    if not data.startswith(b"\xff\xd8"):
        return None
    at = 2
    while at + 4 <= len(data):
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        length = struct.unpack(">H", data[at + 2 : at + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2) and at + 10 <= len(data):
            height, width = struct.unpack(">HH", data[at + 5 : at + 9])
            return width, height, data[at + 9]
        at += 2 + length
    return None


class Document:
    """Text flows down the page from the top, starting a new page when it's full."""

    def __init__(self) -> None:
        self.pages: list[Page] = []
        self.y = 0.0
        self.new_page()

    @property
    def page(self) -> Page:
        return self.pages[-1]

    def new_page(self) -> None:
        self.pages.append(Page())
        self.y = HEIGHT - MARGIN

    def room(self, height: float) -> None:
        if self.y - height < MARGIN:
            self.new_page()

    def gap(self, points: float) -> None:
        self.y -= points

    @staticmethod
    def wrap(text: str, size: float, width: float, bold: bool = False) -> list[str]:
        per_line = max(8, int(width / (size * (AVERAGE + (0.05 if bold else 0)))))
        lines: list[str] = []
        for paragraph in text.split("\n"):
            line = ""
            for word in paragraph.split():
                if line and len(line) + 1 + len(word) > per_line:
                    lines.append(line)
                    line = word
                else:
                    line = f"{line} {word}" if line else word
            lines.append(line)
        return lines

    def text(
        self,
        words: str,
        *,
        size: float = 10,
        bold: bool = False,
        grey: bool = False,
        x: float = MARGIN,
        width: float | None = None,
        right: str = "",
    ) -> None:
        """Wrapped lines at x; `right` goes on the first line at the right margin."""
        width = width if width is not None else WIDTH - MARGIN - x - (110 if right else 0)
        leading = size * 1.35
        for n, line in enumerate(self.wrap(words, size, width, bold)):
            self.room(leading)
            self.y -= leading
            self.page.texts.append(_Text(x, self.y, line, size, bold, grey))
            if n == 0 and right:
                self.page.texts.append(
                    _Text(WIDTH - MARGIN - 100, self.y, right, size, False, True)
                )

    def image(self, jpeg: bytes, *, max_width: float = 220, max_height: float = 180) -> bool:
        """A JPEG photo, scaled to fit; False (and nothing placed) if it isn't one."""
        size = jpeg_size(jpeg)
        if size is None or size[2] not in (1, 3):
            return False
        scale = min(max_width / size[0], max_height / size[1], 1.0)
        width, height = size[0] * scale, size[1] * scale
        self.room(height + 6)
        self.y -= height + 6
        self.page.images.append(_Image(MARGIN, self.y, width, height, jpeg, size))
        return True

    def bytes(self) -> bytes:
        return render(self.pages)


def _escape(text: str) -> bytes:
    raw = text.encode("cp1252", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def render(pages: list[Page]) -> bytes:
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    regular = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                  b"/Encoding /WinAnsiEncoding >>")  # fmt: skip
    bold = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
               b"/Encoding /WinAnsiEncoding >>")  # fmt: skip
    pages_id = len(objects) + 1
    objects.append(b"")  # the Pages object, filled in below
    kids = []
    for page in pages:
        images = []
        for image in page.images:
            w, h, parts = image.pixels
            space = b"/DeviceGray" if parts == 1 else b"/DeviceRGB"
            head = (
                b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace %s "
                b"/BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n"
                % (w, h, space, len(image.jpeg))
            )
            images.append(add(head + image.jpeg + b"\nendstream"))
        drawn = []
        for n, image in enumerate(page.images):
            drawn.append(
                b"q %.2f 0 0 %.2f %.2f %.2f cm /Im%d Do Q"
                % (image.width, image.height, image.x, image.y, n)
            )
        for t in page.texts:
            colour = b"0.4 g" if t.grey else b"0 g"
            font = b"/F2" if t.bold else b"/F1"
            drawn.append(
                b"BT %s %s %.1f Tf %.2f %.2f Td (%s) Tj ET"
                % (colour, font, t.size, t.x, t.y, _escape(t.text))
            )
        content = zlib.compress(b"\n".join(drawn))
        stream = add(
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(content)
            + content
            + b"\nendstream"
        )
        xobjects = b" ".join(b"/Im%d %d 0 R" % (n, i) for n, i in enumerate(images))
        kids.append(
            add(
                b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R "
                b"/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> /XObject << %s >> >> >>"
                % (pages_id, WIDTH, HEIGHT, stream, regular, bold, xobjects)
            )
        )
    objects[pages_id - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids),
        len(kids),
    )
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        catalog,
        xref,
    )
    return bytes(out)
