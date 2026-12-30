"""Printed widths on synthetic sheets. No real drawing or network required."""

import base64
import hashlib
import io
import subprocess
from types import SimpleNamespace

import pytest
from mcp import Client
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from starlette.testclient import TestClient
from test_title_block import encoded, sheet, tiff

from uk_data_mcp import _label_worker as worker
from uk_data_mcp import _width_cells as cells
from uk_data_mcp import visible_labels as tool
from uk_data_mcp.assurance import recognition
from uk_data_mcp.assurance.title_block import Word
from uk_data_mcp.civil_server import create_server, invoke
from uk_data_mcp.webapp import create_app


def boxed(value, *, hidden=False):
    src = sheet("X-101", extra=[(302, 721, 8, f"FOOTWAY WIDTH {value}")])
    doc = PdfWriter()
    p = doc.add_page(PdfReader(io.BytesIO(src)).pages[0])
    obj = DecodedStreamObject()
    contents = p.get_contents().get_data()
    if hidden:
        contents = contents.replace(b"BT ", b"BT 3 Tr ")
    obj.set_data(
        b"0.8 w 298 716 107 15 re S\n"
        + contents
        + b"\nBT 3 Tr /F1 8 Tf 302 721 Td (FOOTWAY WIDTH 9.90m) Tj ET"
    )
    p[NameObject("/Contents")] = doc._add_object(obj)
    f = io.BytesIO()
    doc.write(f)
    return f.getvalue()


def params(blob):
    return {"pdf_base64": encoded(blob)}


def test_civil_gateway_reads_visible_print_even_with_a_different_hidden_value():
    pytest.importorskip("tesserocr")
    data = boxed("2.50m")
    result = tool.invoke({**params(data), "include_preview": True})
    assert result["kind"] == tool.KIND and result["review_required"] is True
    assert result["sha256"] == hashlib.sha256(data).hexdigest()
    assert result["page"] == 1 and result["status"] == "partial"
    assert not {"fields", "decision", "as_built", "pdf_base64"}.intersection(result)
    (fig,) = result["dimensions"]
    assert fig["method"] == "ocr" and fig["kind"] == "width"
    assert (
        fig["label"] == "Footway width" and fig["printed"] == "2.50m" and fig["value_mm"] == "2500"
    )
    assert fig["bbox"][0] <= 192 <= fig["bbox"][2] and fig["bbox"][1] <= 482 <= fig["bbox"][3]
    key = ",".join(map(str, [*fig["context_bbox"], 0]))
    assert base64.b64decode(result["crops"][key]).startswith(b"\x89PNG")
    assert 0 < len(base64.b64decode(result["overview"])) <= 360_000


@pytest.mark.parametrize("s,hide", [("1.75m", True), ("2.50", False), ("2.50m MIN", False)])
def test_abstain_on_invisible_qualified_or_unitless_print(s, hide):
    pytest.importorskip("tesserocr")
    result = tool.read(boxed(s, hidden=hide))
    assert result["dimensions"] == [] and "check_dimensions_manually" in result["issues"]
    assert "crops" not in result and "overview" not in result


def word(text, x, y=55, w=15, q=90):
    return Word(text, x, y, x + w, y + 18, q)


def test_require_complete_caption_and_agreement_across_treatments():
    rect = (0, 0, 310, 64)
    tokens = [word("CLEAR", 10, 20), word("WIDTH", 97, 21), word("2.50m", 145, 20)]
    for change in (
        [word("APPROX", 1, 20), *tokens],
        [*tokens, word("MIN", 200, 20)],
        [*tokens[:2], word("2.05m", 145, 20)],
        [*tokens[:2], word("2.50m", 145, 8)],
        [*tokens[:2], word("2.50m", 145, 20, q=36)],
        [],
    ):
        control = SimpleNamespace(line=lambda _, i: change if i == 1 else tokens)
        assert cells._reading(control, rect, "label") is None
    assert cells._reading(SimpleNamespace(line=lambda *_: tokens), rect, "label") == tokens
    for token in ("6.10", "1.5ft", "2400", "0.000m", "2.7m+S", "4,3m", "-1.5m", "0.1234m"):
        assert (
            cells._figure(Image.new("L", (320, 200)), word(token, 30, 22), "Clear width", rect)
            is None
        )


def test_section_chain_needs_every_cell_an_overall_and_a_consistent_sum(monkeypatch):
    panel = SimpleNamespace(image=Image.new("L", (1000, 700), 255))
    monkeypatch.setattr(cells, "_cell", lambda *_: True)
    monkeypatch.setattr(cells, "_overall", lambda *_: (100, 40, 800, 95))
    values = ["10.00m", "3.00m", "4.00m", "1.50m", "1.50m"]

    def read(_, rect, mode):
        return (
            [word(values[0], 440)]
            if mode == "overall"
            else [word(values[(rect[0] - 4) // 200 + 1], rect[0] + 51, 416)]
        )

    monkeypatch.setattr(cells, "_reading", read)

    def check():
        issues = []
        return cells._chain(panel, [], 400, 450, [0, 200, 400, 600, 800], issues), issues

    items, issues = check()
    assert not issues and len(items) == 5 and all(item["variable"] is False for item in items)
    values[2] = "Varies"
    items, issues = check()
    assert [item["value_mm"] for item in items] == ["10000", "3000", "1500", "1500"]
    assert all(item["variable"] for item in items) and issues == ["check_variable_width"]
    values[0] = "5.99m"
    assert check() == (None, ["check_dimension_sum"])
    values[2] = "4.10m"
    assert check() == (None, ["check_dimension_sum"])
    values[2] = "4100"
    assert check() == (None, [])
    monkeypatch.setattr(cells, "_overall", lambda *_: None)
    assert check() == (None, [])


def test_missing_arrowheads_do_not_turn_a_schedule_into_widths():
    im = Image.new("L", (800, 460), 255)
    draw = ImageDraw.Draw(im)
    for a in (100, 700):
        draw.line((a, 100, a, 200), fill=0, width=2)
    lines = [(100, 100, 359), (100, 441, 700)]
    for y, a, b in lines:
        draw.line((a, y, b, y), fill=0, width=2)
    assert cells._overall(im, lines, 200, [100, 700]) is None
    for pos, dx in [(100, 20), (700, -20)]:
        draw.polygon([(pos, 100), (pos + dx, 96), (pos + dx, 104)], fill=0)
    assert cells._overall(im, lines, 200, [100, 700])
    assert cells._overall(im, lines, 200, [110, 700]) is None
    assert cells._overall(im, lines + lines, 200, [100, 700]) is None


def test_mixed_case_reference_retains_real_space_without_joining_separate_codes():
    image = Image.new("L", (650, 100), 255)
    ImageDraw.Draw(image).line((20, 12, 20, 95), fill=0, width=2)
    main = word("HX11112-ABC-GEN-Section", 38, w=308)
    second = word("D-DR-C-007", 355, w=141)
    panel = SimpleNamespace(image=image, line=lambda *_: [main, second])
    rect = (24, 48, 592, 77)
    assert worker._number(panel, rect) == "HX11112-ABC-GEN-Section D-DR-C-007"
    panel.line = lambda *_: [main, word("D-DR-C-007", 400, w=141)]
    assert worker._number(panel, rect) is None
    panel.line = lambda _, i: [main, word("D-DR-C-003", 355, w=141) if i == 3 else second]
    assert worker._number(panel, rect) is None


def test_revision_requires_all_letters_and_all_treatments(monkeypatch):
    im = Image.new("L", (162, 100), 255)
    rect = (18, 45, 148, 75)
    for x in (30, 64, 98):
        ImageDraw.Draw(im).rectangle((x, 45, x + 22, 74), fill=0)
    monkeypatch.setattr(recognition, "tess_words", lambda *_: [word("P05", 38)])
    assert worker._revision(im, None, rect) == "P05"
    for s in ("05", "P5", "P0S", "P005", "1"):
        monkeypatch.setattr(recognition, "tess_words", lambda *_: [word(s, 38)])
        assert worker._revision(im, None, rect) is None
    readings = iter(["P05", "P05", "P06"])
    monkeypatch.setattr(recognition, "tess_words", lambda *_: [word(next(readings), 38)])
    assert worker._revision(im, None, rect) is None
    monkeypatch.setattr(recognition, "tess_words", lambda *_: [word("P05", 38)])
    assert worker._revision(im, None, (30, 45, 148, 75)) is None


async def test_mcp_and_routes_bind_the_sheet_and_original_digest(monkeypatch):
    data = sheet("Q-200")

    def stub(blob, include_preview=False):
        return {
            "kind": tool.KIND,
            "sha256": hashlib.sha256(blob).hexdigest(),
            "page": 1,
            "review_required": True,
            "status": "partial",
            "dimensions": [],
            "title": None,
            "preview": include_preview,
        }

    monkeypatch.setattr(tool, "read", stub)
    async with Client(create_server()) as client:
        result = await client.call_tool(tool.TOOL, params(data))
        assert result.structured_content == stub(data)
        error = await client.call_tool(tool.TOOL, {"pdf_base64": "*"})
        assert error.structured_content["status"] == "error"
    assert await invoke(None, tool.TOOL, params(data)) == stub(data)
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        url = "/api/assurance/widths"
        result = client.post(url, json=params(data))
        assert result.status_code == 200 and result.json() == stub(data, True)
        assert result.headers["cache-control"] == "no-store"
        assert client.post(url + "?page=1", json=params(data)).status_code == 400
        assert client.post(url, json={**params(data), "file": "a"}).status_code == 400
        url = "/api/assurance/page/1/widths"
        headers = {"Content-Type": "application/pdf"}
        result = client.post(url, content=data, headers=headers)
        assert (
            result.status_code == 200
            and result.json()["source_document"]["sha256"] == stub(data)["sha256"]
        )
        for key, v in [("X-Document-SHA256", "0" * 64), ("X-Drawing-Selection", "{}")]:
            assert client.post(url, content=data, headers={**headers, key: v}).status_code == 400

        async def wrong(_):
            return stub(b"other")

        monkeypatch.setattr(tool, "_call", wrong)
        assert client.post(url, content=data, headers=headers).status_code == 400


def test_limits_fail_closed_without_disclosing_file_or_path(monkeypatch):
    for args in [
        None,
        {},
        params(b"garbage"),
        {"pdf_base64": "?"},
        {"pdf_base64": "a" * (4 * tool.MAX_PDF // 3 + 4)},
        {**params(b"%PDF-"), "path": "test"},
        {**params(b"%PDF-"), "include_preview": "yes"},
    ]:
        with pytest.raises(ValueError):
            tool.invoke(args)

    def timeout(argv, **kwargs):
        assert kwargs["timeout"] == 25 and argv[1:5] == [
            "-I",
            "-B",
            "-m",
            "uk_data_mcp._label_worker",
        ]
        raise subprocess.TimeoutExpired("private", 25)

    monkeypatch.setattr(subprocess, "run", timeout)
    for _ in range(3):
        with pytest.raises(ValueError, match="stopped") as err:
            tool.read(b"%PDF-test")
        assert "private" not in str(err.value)
    source = tiff(Image.new("L", (200, 100), 255))

    def unavailable(*_):
        raise ImportError

    monkeypatch.setattr(recognition.Reader, "engine", unavailable)
    assert worker.run(source) == {"problem": "ocr_unavailable"}
    monkeypatch.setattr(recognition.Reader, "engine", lambda _: object())

    def expired(*_):
        raise recognition._TimeLimit

    monkeypatch.setattr(worker, "_title", expired)
    assert "ocr_time_limit" in worker.run(source)["issues"]
