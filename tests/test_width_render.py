"""Flat, small RGB strips keep the general page limits intact."""

import io
import zlib

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from uk_data_mcp import _width_render as render
from uk_data_mcp.assurance._pdf_worker import RasterLimit
from uk_data_mcp.bridge_check import raster


def strips(n=192, *, translate=0, extra=b"", width=5):
    pdf = PdfWriter()
    page = pdf.add_blank_page(360, 280)
    raw = bytearray()
    for i in range(n):
        raw.extend(
            f"q {width} 0 0 1 {translate} {i / 10} cm BI /W {width} /H 1 /CS /RGB /BPC 8 ".encode()
        )
        raw.extend(extra + b" ID " + b"\x00\x00\x00" * width + b" EI Q\n")
    obj = DecodedStreamObject()
    obj.set_data(bytes(raw))
    page[NameObject("/Contents")] = pdf._add_object(obj)
    f = io.BytesIO()
    pdf.write(f)
    return f.getvalue()


def test_flat_rgb_strips_need_two_checks_before_rendering(monkeypatch):
    blob = strips()
    with pytest.raises(RasterLimit, match="Raster budget"):
        raster.render(blob, [])
    sentinel = object()
    monkeypatch.setattr(raster, "render_checked_page", lambda page: sentinel)
    issues = []
    assert render.render(blob, issues) is sentinel
    assert issues == ["check_cad_strips"]
    for data in (strips(2049), strips(width=257), strips(translate=-10), strips(extra=b"/I true")):
        with pytest.raises(RasterLimit):
            render.render(data, [])
    assert render._spec(strips(180)) is None


def test_decoded_bytes_must_match_width_height_predictor_and_end_of_stream():
    raw = b"\x01" + b"x" * 24
    assert render._stream(raw[1:], 8, 1, False)
    assert not render._stream(raw, 8, 1, False)
    correct = zlib.compress(raw * 4)
    assert render._stream(correct, 8, 4, True)
    for data in (
        b"",
        b"x",
        correct + b" ",
        correct[:-1],
        correct + correct,
        zlib.compress(raw * 3),
        zlib.compress(raw * 4 + b"x"),
        zlib.compress(raw * 3 + b"\x05" + raw[1:]),
        zlib.compress(raw * 100000),
    ):
        assert not render._stream(data, 8, 4, True)
