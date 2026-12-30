"""Single-page inspection stays local, bounded and outside the assurance decision."""

from __future__ import annotations

import csv
import hashlib
import io
import subprocess

import pytest
from pypdf import PdfReader, PdfWriter
from starlette.testclient import TestClient
from test_title_block import sheet

from uk_data_mcp import drawing_page
from uk_data_mcp._page_worker import PageError, copy_page
from uk_data_mcp.webapp import create_app

HEADERS = {"Content-Type": "application/pdf"}
PAGE = "/api/assurance/page/14/"


def fixture(*, encrypted=False):
    pdf = PdfWriter()
    for _ in range(13):
        pdf.add_blank_page(width=300, height=200)
    pdf.add_page(
        PdfReader(io.BytesIO(sheet("ABC-7256", extra=[(200, 600, 20, "Width: 2350 mm")]))).pages[0]
    )
    if encrypted:
        pdf.encrypt("test")
    buf = io.BytesIO()
    pdf.write(buf)
    return buf.getvalue()


@pytest.fixture
def client():
    with TestClient(create_app(), base_url="http://127.0.0.1") as session:
        yield session


def test_page_isolation_and_csv_through_mcp(client):
    pdf = fixture()
    count, isolated = copy_page(pdf, 14)
    assert count == 14 and len(PdfReader(io.BytesIO(isolated)).pages) == 1
    expected = hashlib.sha256(isolated).hexdigest()
    original = hashlib.sha256(pdf).hexdigest()
    reply = client.post(PAGE + "extract", content=pdf, headers=HEADERS)
    assert reply.status_code == 200, reply.text[:150]
    assert reply.headers["cache-control"] == "no-store"
    doc = reply.json()
    assert doc["source_document"] == {"page": 14, "pages": 14, "sha256": original}
    assert doc["sha256"] == expected != original
    assert doc["fields"]["drawing_id"]["value"] == "ABC-7256"
    assert doc["dimensions"][0]["value_mm"] == "2350"
    assert doc["page_count"] == 1 and "pdf_base64" not in doc
    assert "decision" not in doc
    digest = reply.headers[drawing_page.REVIEW_DIGEST]
    headers = {**HEADERS, "X-Document-SHA256": original, drawing_page.REVIEW_DIGEST: digest}
    reply = client.post(PAGE + "dimensions", content=pdf, headers=headers)
    assert reply.status_code == 200
    rows = csv.DictReader(io.StringIO(reply.content.decode("utf-8-sig")))
    [row] = list(rows)
    assert row["status"] == "verify_on_original"
    assert row["page"] == "1" and row["source_sha256"] == expected
    assert row["source_page"] == "14" and row["source_pages"] == "14"
    assert row["source_document_sha256"] == original
    assert digest == hashlib.sha256(reply.content).hexdigest()
    page = client.post(
        PAGE + "selection",
        content=pdf,
        headers={**headers, "X-Drawing-Selection": '{"page":1}'},
    ).json()
    assert page["source_document"] == doc["source_document"]
    assert page["kind"] == "drawing_region_review" and page["sha256"] == expected
    assert page["page"] == 1 and page["preview_png"] and "dimensions" not in page


def test_page_requests_cannot_review_packs_or_change_sources(client, monkeypatch):
    def unexpected(*args):
        pytest.fail("invalid requests must not start any worker")

    monkeypatch.setattr(drawing_page, "_isolate", unexpected)
    for path, header in (
        ("0/extract", {}),
        ("501/extract", {}),
        ("1.5/extract", {}),
        ("1/review", {}),
        ("1/extract?path=example", {}),
        ("1/extract", {"Content-Type": "application/json"}),
        ("1/dimensions", {"X-Document-SHA256": "wrong"}),
        ("1/extract", {"X-Drawing-Selection": "{}"}),
        ("1/dimensions", {"X-Drawing-Selection": '{"page":1}'}),
        ("1/selection", {}),
        ("1/selection", {"X-Drawing-Selection": '{"page":2}'}),
        ("1/selection", {"X-Drawing-Selection": '{"page":1,"bbox":[0,0,900,900]}'}),
        ("1/selection", {"X-Drawing-Selection": '{"page":1,"path":"file"}'}),
    ):
        result = client.post(
            "/api/assurance/page/" + path, content=b"%PDF-", headers={**HEADERS, **header}
        )
        assert result.status_code == 400, (path, header)
    result = client.post(
        PAGE + "extract", content=b"%PDF-", headers={**HEADERS, "Origin": "https://other.example"}
    )
    assert result.status_code == 403
    for data in (b"", b"II*\0", b"do-not-reflect", b"file:///tmp", b"https://example.org"):
        result = client.post(PAGE + "extract", content=data, headers=HEADERS)
        assert result.status_code == 400 and "do-not-reflect" not in result.text
    monkeypatch.setattr(drawing_page, "MAX_SOURCE", 10)
    result = client.post(PAGE + "extract", content=b"%PDF-123456", headers=HEADERS)
    assert result.status_code == 400


def test_no_repair_or_encrypted_pages(client, monkeypatch):
    with pytest.raises(PageError, match="range"):
        copy_page(fixture(), 15)
    with pytest.raises(PageError, match="encrypted"):
        copy_page(fixture(encrypted=True), 1)
    result = client.post(PAGE + "extract", content=b"%PDF-invalid secret", headers=HEADERS)
    assert result.status_code == 400 and "secret" not in result.text

    def stopped(*args, **kwargs):
        raise subprocess.TimeoutExpired("private-error", 20)

    monkeypatch.setattr(subprocess, "run", stopped)
    result = client.post(PAGE + "extract", content=b"%PDF-", headers=HEADERS)
    assert result.status_code == 400 and "timed out" in result.text and "private" not in result.text


def test_sheet_size_still_limited(monkeypatch):
    monkeypatch.setattr("uk_data_mcp.assurance.drawing.MAX_PDF", 250)
    with pytest.raises(PageError, match="size"):
        copy_page(fixture(), 14)


def test_source_cells_do_not_need_a_working_sheet_or_mcp(client, monkeypatch):
    from uk_data_mcp.assurance import web

    monkeypatch.setattr(web, "_call", lambda *_: pytest.fail("unexpected handback tool"))
    pdf = fixture()
    original = hashlib.sha256(pdf).hexdigest()
    response = client.post(
        PAGE + "title", content=pdf, headers={**HEADERS, "X-Document-SHA256": original}
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert drawing_page.REVIEW_DIGEST not in response.headers
    doc = response.json()
    assert doc["kind"] == "source_title_review" and doc["review_required"] is True
    assert doc["source_document"] == {"page": 14, "pages": 14, "sha256": original}
    assert {k: v["value"] for k, v in doc["fields"].items()} == {
        "drawing_id": "ABC-7256",
        "revision": "C03",
    }
    assert "2350" not in response.text and "AS BUILT" not in response.text
    assert doc["fields"]["revision"]["bbox"][0] == 940
    assert "dimensions" not in doc and "sha256" not in doc and "status" not in doc
    assert "visible" in doc["warning"]
    monkeypatch.setattr("uk_data_mcp.assurance.drawing.MAX_PDF", 250)
    count, raw = copy_page(pdf, 14, title_only=True)
    assert count == 14 and b"C03" in raw
    with pytest.raises(PageError, match="encrypted"):
        copy_page(fixture(encrypted=True), 14, title_only=True)
    with pytest.raises(PageError, match="range"):
        copy_page(pdf, 15, title_only=True)


def test_invalid_title_requests_stop_before_worker(monkeypatch, client):
    monkeypatch.setattr(drawing_page, "_isolate", lambda *_a, **_k: pytest.fail("worker"))
    for path, headers in (
        (PAGE + "title", {"X-Drawing-Selection": "{}"}),
        (PAGE + "title", {"X-Document-SHA256": "changed"}),
        (PAGE + "title", {"Content-Type": "image/tiff"}),
        (PAGE + "title?read=1", {}),
        ("/api/assurance/title", {}),
    ):
        response = client.post(path, content=fixture(), headers={**HEADERS, **headers})
        assert response.status_code == 400


@pytest.mark.parametrize("single_page", [True, False])
def test_recheck_cannot_silently_change_export(client, monkeypatch, single_page):
    from uk_data_mcp.assurance import web

    sha = hashlib.sha256(b"%PDF-verified").hexdigest()
    drawing = {
        "kind": "asset_drawing_extraction",
        "dimensions": [
            {
                "kind": "width",
                "page": 1,
                "label": "Width",
                "raw": "2.4m",
                "printed_unit": "m",
                "unit_basis": "value",
                "value_mm": "2400",
                "method": "ocr",
                "bbox": [80, 240, 110, 260],
            }
        ],
        "sha256": sha,
        "problems": [],
    }

    async def read(tool, params):
        assert tool == "extract_asset_drawing"
        return drawing

    monkeypatch.setattr(web, "_call", read)
    monkeypatch.setattr(drawing_page, "_isolate", lambda *_: (14, b"%PDF-verified"))
    if single_page:
        url, args = PAGE, {"content": b"%PDF-original"}
    else:
        url, args = "/api/assurance/", {"json": {"pdf_base64": "JVBERi0="}}
    headers = dict(HEADERS) if single_page else {}
    first = client.post(url + "extract", headers=headers, **args)
    key = drawing_page.REVIEW_DIGEST
    headers[key] = first.headers[key]
    response = client.post(url + "dimensions", headers=headers, **args)
    assert response.status_code == 200
    assert hashlib.sha256(response.content).hexdigest() == headers[key]
    item = drawing["dimensions"][0]
    for field, value in (
        ("kind", "clearance"),
        ("value_mm", "2430"),
        ("bbox", [70, 240, 110, 260]),
    ):
        previous = item[field]
        item[field] = value
        changed = client.post(url + "dimensions", headers=headers, **args)
        assert changed.status_code == 409 and "No CSV" in changed.json()["error"]
        assert "content-disposition" not in changed.headers
        item[field] = previous
    drawing["problems"].append({"page": 1, "problem": "ocr_time_limit"})
    assert client.post(url + "dimensions", headers=headers, **args).status_code == 409
    # Non-browser clients can request an independent export.
    del headers[key]
    assert client.post(url + "dimensions", headers=headers, **args).status_code == 200
