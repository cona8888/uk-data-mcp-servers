"""An archive lead is local, typed and separate from assurance."""

import base64
import hashlib
import io
import subprocess
import time

import pytest
from mcp import Client
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from starlette.testclient import TestClient
from test_title_block import sheet, tiff

from scripts import check_archive_marks as bench
from uk_data_mcp import _archive_worker as worker
from uk_data_mcp import archive_review as archive
from uk_data_mcp.assurance import microfilm, recognition
from uk_data_mcp.civil_server import create_server, invoke
from uk_data_mcp.webapp import create_app

VALUE = "RM3456-XY-ZZ-DR-CB-012345"
LABEL = "This Drawing is saved on ProjectWise as Drawing No."


def drawing(x=445, y=32, value=VALUE, label=LABEL, extra=()):
    return sheet("AP327/APP/2.19", extra=[(100, 32, 14, label), (x, y, 14, value), *extra])


def encode(data):
    return {"pdf_base64": base64.b64encode(data).decode()}


@pytest.mark.asyncio
async def test_footer_does_not_become_an_issue_or_assurance_field():
    data = drawing()
    async with Client(create_server()) as client:
        reply = await client.call_tool(archive.TOOL, encode(data))
    marks = reply.structured_content
    assert marks["sha256"] == hashlib.sha256(data).hexdigest()
    assert marks["issues"] == ["stamp_not_checked"]
    assert marks["footer"]["source_text"] == VALUE
    assert marks["footer"]["method"] == "pdf_footer"
    assert marks["footer"]["bbox"][1] > 940
    assert marks["stamp"] is None and marks["review_required"]
    assert marks["status"] == "partial"
    assert not ({"fields", "decision", "dimensions", "pdf_base64"} & set(marks))
    assert (await invoke(None, archive.TOOL, encode(data))) == marks
    assert bench.score(marks, {"drawing_id": "OTHER"}, marks["sha256"])["footer"] is False


@pytest.mark.parametrize(
    "kwargs",
    [
        {"x": 740},
        {"y": 64},
        {"y": 410},
        {"label": "Drawing No."},
        {"label": "ProjectWise reference"},
        {"value": "AP327/APP/2.19"},
        {"value": "A-01"},
        {"extra": [(933, 32, 14, VALUE + "0")]},
        {"extra": [(100, 65, 14, LABEL)]},
    ],
)
def test_declines_ambiguous_unlabelled_or_distant_numbers(kwargs):
    assert worker._pdf(drawing(**kwargs), []) is None


@pytest.mark.parametrize("mode", ["3 Tr", "1 1 1 rg", "1 Tr"])
def test_does_not_read_an_invisible_or_unverified_text_layer(mode):
    doc = PdfWriter()
    page = doc.add_page(PdfReader(io.BytesIO(drawing())).pages[0])
    obj = DecodedStreamObject()
    obj.set_data(page.get_contents().get_data().replace(b"BT ", b"BT " + mode.encode() + b" "))
    page[NameObject("/Contents")] = doc._add_object(obj)
    out = io.BytesIO()
    doc.write(out)
    assert worker._pdf(out.getvalue(), []) is None


def test_footers_can_touch_or_follow_a_label_but_not_a_path():
    raw = drawing(value="")
    pdf = PdfReader(io.BytesIO(raw))
    content = pdf.pages[0].get_contents().get_data()
    doc = PdfWriter()
    page = doc.add_page(pdf.pages[0])
    part = DecodedStreamObject()
    part.set_data(
        content.replace(LABEL.encode().hex().encode(), (LABEL + VALUE).encode().hex().encode())
    )
    page[NameObject("/Contents")] = doc._add_object(part)
    out = io.BytesIO()
    doc.write(out)
    assert worker._pdf(out.getvalue(), [])["source_text"] == VALUE
    assert worker._pdf(drawing(value="path." + VALUE), []) is None


def test_dense_sheet_uses_text_only_and_requires_strict_checks(monkeypatch):
    def dense(*args):
        raise worker.limits.RasterLimit("Dense drawing")

    monkeypatch.setattr(worker.raster, "_preflight", dense)
    monkeypatch.setattr(worker.raster, "render", lambda *_: pytest.fail("unexpected render"))
    with pytest.raises(worker.limits.RasterLimit):
        worker._pdf(drawing(), [])
    monkeypatch.setattr(worker.limits, "_strict", lambda _: {"dense": [0], "pages": [None]})
    for value in ["unresolved", VALUE]:
        result = worker.run(drawing(value=value), None)
        assert bool(result["footer"]) == (value == VALUE)
        if value == VALUE:
            assert "wording" not in result
            assert result["issues"] == ["check_render_limit", "stamp_not_checked"]
        else:
            assert result["wording"]["source_text"] == "AS BUILT"
            assert result["issues"] == ["check_render_limit", "no_full_scan", "stamp_not_checked"]


def test_archive_pass_keeps_full_phrase_and_original_coordinates(monkeypatch):
    class Api:
        started = (time.monotonic(), time.process_time())

    seen = []

    def stamp(img, api):
        seen.append(img.size)
        if len(seen) == 2:
            return {
                "source_text": "AS CONSTRUCTED",
                "value": "as-built",
                "bbox": [615, 734, 798, 783],
            }

    monkeypatch.setattr(microfilm, "stamp", stamp)
    with Image.new("L", (5500, 3300), 255) as image:
        lead = worker._stamp(image, Api())
        assert seen == [(5500, 3300), (5000, 3000)]
        assert lead == {
            "method": "framed_ocr",
            "page": 1,
            "source_text": "AS CONSTRUCTED",
            "bbox": [615, 734, 798, 783],
        }
        assert image.size == (5500, 3300)
        seen.clear()
        monkeypatch.setattr(recognition, "_time_left", lambda _: 0)
        with pytest.raises(recognition._TimeLimit):
            worker._stamp(image, Api())
        assert len(seen) == 1


def test_time_limit_and_missing_ocr_are_explicit(monkeypatch):
    with Image.new("L", (900, 700), 255) as im:
        raw = tiff(im)

    def unavailable(self):
        raise ImportError

    monkeypatch.setattr(recognition.Reader, "engine", unavailable)
    assert worker.run(raw, None)["issues"] == ["no_pdf_footer", "ocr_unavailable"]

    def timeout(*args):
        raise recognition._TimeLimit

    monkeypatch.setattr(recognition.Reader, "engine", lambda self: object())
    monkeypatch.setattr(worker, "_stamp", timeout)
    assert worker.run(raw, None)["issues"] == ["no_pdf_footer", "ocr_time_limit"]


def test_refuses_unsafe_input_or_worker_failure(monkeypatch):
    for params in [
        None,
        {},
        {"pdf_base64": "a?"},
        {"pdf_base64": "", "url": "https://example.org/"},
        {"pdf_base64": ["x"]},
        encode(b"garbage"),
        encode(b"%PDF-" + bytes(archive.MAX_PDF)),
    ]:
        with pytest.raises(ValueError):
            archive.invoke(params)
    with pytest.raises(ValueError):
        archive.read(sheet("DR-001", "DR-002"))

    def fail(*a, **kwargs):
        assert kwargs["timeout"] == 25
        raise subprocess.TimeoutExpired("sensitive", 25)

    monkeypatch.setattr(archive.subprocess, "run", fail)
    for _ in range(3):
        with pytest.raises(ValueError, match="Archive check stopped"):
            archive.read(drawing())


def test_page_and_document_digest_bound_to_archive_request(monkeypatch):
    blob = drawing()
    digest = hashlib.sha256(blob).hexdigest()
    route = "/api/assurance/page/1/archive"
    headers = {"Content-Type": "application/pdf", "X-Document-SHA256": digest}
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        reply = client.post(route, content=blob, headers=headers)
        assert reply.status_code == 200
        assert reply.headers["cache-control"] == "no-store"
        assert reply.json()["source_document"]["sha256"] == digest
        assert reply.json()["footer"]["source_text"] == VALUE
        assert (
            client.post(
                route, content=blob, headers={**headers, "X-Document-SHA256": "0" * 64}
            ).status_code
            == 400
        )
        url = "/api/assurance/archive"
        assert client.post(url + "?test=1", json=encode(blob)).status_code == 400
        assert client.post(url, json={**encode(blob), "file": "bad"}).status_code == 400
        assert client.post(url, json={"pdf_base64": "bad?"}).status_code == 400
        assert client.post(url, json=encode(blob)).json()["sha256"] == digest

        async def other(_):
            return {"kind": "archive_marks", "sha256": "different"}

        monkeypatch.setattr(archive, "_call", other)
        assert client.post(url, json=encode(blob)).status_code == 400


def test_retest_checks_reference_location_and_sums_all_outputs():
    hit = {
        "sha256": "xyz",
        "kind": "archive_marks",
        "status": "partial",
        "review_required": True,
        "issues": [],
        "stamp": {"source_text": "AS BUILT", "bbox": [501, 606, 650, 665]},
    }
    marks = {"as_built": True, "marks": [{"kind": "stamp", "centre": [575, 630]}]}
    found = bench.score(hit, marks, "xyz")
    missed = bench.score(hit, {"as_built": True, "marks": []}, "xyz")
    stopped = bench.score({"status": "error"}, marks, "xyz")
    assert bench.summary({"a": found, "b": missed, "c": stopped, "d": {}}) == {
        "stamp_hit": 1,
        "other_mark": 1,
        "stopped": 1,
        "blank": 1,
    }
    with pytest.raises(ValueError):
        bench.score(hit, marks, "abc")
