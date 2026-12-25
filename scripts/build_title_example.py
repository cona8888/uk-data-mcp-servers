"""Regenerate two fictional sheets for the inspector. Install reportlab to run."""

from __future__ import annotations

import io
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

DEST = Path(__file__).resolve().parents[1] / "src/uk_data_mcp/assurance/samples"
SIZE = (2000, 1400)
INK = "#153833"
GREEN = "#086b56"
LIGHT = "#dbece6"


def canvas():
    buf = io.BytesIO()
    doc = Canvas(buf, pagesize=SIZE, invariant=True, pageCompression=1)
    doc.setAuthor("Groundwork")
    doc.setTitle("Footway renewal | Fictional training sheet")
    return buf, doc


def original():
    buf, c = canvas()

    def text(x, y, line, size=18, weight="Helvetica", colour=INK):
        c.setFont(weight, size)
        c.setFillColor(HexColor(colour))
        c.drawString(x, y, line)

    def line(x, y, x2, y2, width=2, colour=INK):
        c.setStrokeColor(HexColor(colour))
        c.setLineWidth(width)
        c.line(x, y, x2, y2)

    def box(x, y, w, h, colour=None):
        c.setStrokeColor(HexColor(INK))
        c.setLineWidth(2)
        if colour:
            c.setFillColor(HexColor(colour))
        c.rect(x, y, w, h, fill=int(bool(colour)))

    bold = "Helvetica-Bold"
    box(48, 48, 1904, 1304)
    text(100, 1242, "GROUNDWORK     /     TRAINING DRAWING", 22, bold, GREEN)
    text(96, 1144, "Footway renewal", 68, bold)
    text(100, 1084, "Fictional street     /     General arrangement     /     Do not scale", 26)
    line(98, 1028, 1512, 1028, 2, GREEN)
    text(100, 951, "01   PLAN", 22, bold, GREEN)
    box(188, 617, 1194, 143, LIGHT)
    for x in range(255, 1378, 68):
        line(x, 618, x, 759, 1, "#7da99a")
    for x in (188, 1382):
        line(x, 530, x, 819)
    line(188, 561, 1382, 561)
    for x in (188, 1382):
        line(x - 11, 550, x + 11, 572)
    for x in range(224, 1360, 135):
        line(x, 453, x + 68, 453, 5)
    text(680, 575, "Footway length 24 m", 20, bold)
    text(190, 844, "Footway width 1.80 m", 20, bold)
    text(194, 793, "Paved strip", 22)
    text(194, 394, "Carriageway", 22)
    text(100, 237, "Reading exercise", 24, bold, GREEN)
    text(
        100,
        191,
        "Check the drawing number, revision and record mark against the lower right corner.",
        21,
    )
    text(
        100,
        153,
        "Check the printed dimensions and units. A record mark alone does not certify the work.",
        21,
    )
    line(1560, 48, 1560, 1352)
    text(1594, 1276, "Document control", 24, bold)
    text(1594, 1214, "Fictional example", 19)
    text(1594, 1178, "For training only", 19)
    text(1594, 1142, "No construction use", 19)
    line(1560, 1060, 1952, 1060)
    text(1594, 985, "Review checks", 20, bold, GREEN)
    for i, msg in enumerate(
        ("Read the latest issue log.", "Confirm the asset identity.", "Keep the original sheet.")
    ):
        text(1594, 931 - 40 * i, msg, 18)
    line(1560, 610, 1952, 610)
    text(1594, 548, "Groundwork", 33, bold, GREEN)
    text(1594, 493, "Footway renewal", 23, bold)
    text(1594, 451, "General arrangement", 19)
    line(1560, 392, 1952, 392)
    text(1620, 290, "AS BUILT", 18, "Helvetica", "#111111")
    line(1560, 224, 1952, 224)
    line(1848, 48, 1848, 224)
    # Draw the value first so the reader must use position to associate labels.
    for x, y, sz, value in [
        (1620, 106, 16, "BX-7216"),
        (1620, 132, 11, "Drawing Number"),
        (1880, 132, 11, "Revision"),
        (1880, 106, 16, "C03"),
    ]:
        text(x, y, value, sz, "Helvetica", "#111111")
    c.showPage()
    c.save()
    return buf.getvalue()


def scanned(data, *, faded=False):
    buf, c = canvas()
    with pdfium.PdfDocument(data) as doc:
        bitmap = doc[0].render(scale=1.75 if faded else 2, grayscale=True)
        try:
            image = bitmap.to_pil().convert("1").convert("L")
        finally:
            bitmap.close()
    if faded:
        # One controlled, poor reproduction of the same practice sheet.
        image = image.rotate(-1.65, Image.Resampling.BICUBIC, fillcolor=255)
        image = image.point(lambda x: 210 + 15 * round(x / 85))
    c.drawImage(ImageReader(image), 0, 0, *SIZE)
    c.showPage()
    c.save()
    return buf.getvalue()


if __name__ == "__main__":
    data = original()
    (DEST / "title-layout.pdf").write_bytes(data)
    (DEST / "title-scan.pdf").write_bytes(scanned(data))
    (DEST / "title-faded.pdf").write_bytes(scanned(data, faded=True))
