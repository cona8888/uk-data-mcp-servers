"""Reviewer-selected crop OCR never supplies an asset decision or a field."""

import base64
import hashlib
import io

import pytest
from mcp import Client
from PIL import Image, ImageDraw
from starlette.testclient import TestClient
from test_title_block import encoded, sheet, tiff

from uk_data_mcp.assurance.focus import _remove_rules, _transcribe, validate
from uk_data_mcp.assurance.tools import run
from uk_data_mcp.civil_server import create_server
from uk_data_mcp.webapp import create_app

BOX = [804, 774, 867, 800]
TOOL = "extract_asset_drawing"


@pytest.mark.parametrize(
    "selection",
    [
        [],
        {"page": 1, "bbox": BOX, "path": "a.pdf"},
        {"page": True},
        {"page": 1.2},
        {"page": 0},
        {"page": 13},
        {"page": 1, "rotate": 90},
        *[dict(page=1, rotate=a, bbox=BOX) for a in (True, 1.5, 45, -90, 360)],
        *[
            dict(page=1, bbox=b)
            for b in (
                None,
                0,
                [],
                [0, 0, 3],
                [0, 0, 3, 10, 11],
                [30, 3, 9, 8],
                [0, 0, 2, 50],
                [0, 0, 10, 2],
                [300, 3, 650, 500],
                [-1, 0, 80, 10],
                [0, 0, 20, 1001],
                [False, 0, 11, 11],
                [0.01, 0, 20, 80],
                [0, 0, 10, "20"],
            )
        ],
    ],
)
def test_reject_invalid_selection(selection):
    with pytest.raises(ValueError):
        validate(selection, True)


def test_overview_requires_explicit_opt_in_and_limited_area():
    with pytest.raises(ValueError):
        validate({"page": 1}, False)
    for angle in (0, 90, 180, 270):
        validate({"page": 12, "bbox": [0, 0, 300, 400], "rotate": angle}, False)


@pytest.mark.asyncio
async def test_mcp_only_selected_area_no_pixels_by_default():
    raw = sheet("BX-7216", "BX-7123")
    payload = {"pdf_base64": encoded(raw), "selection": {"page": 2, "bbox": BOX}}
    async with Client(create_server()) as client:
        response = await client.call_tool(TOOL, payload)
        assert not response.is_error
        out = response.structured_content
        assert out["kind"] == "drawing_region_review"
        assert out["status"] == "partial" and out["review_required"]
        assert out["sha256"] == hashlib.sha256(raw).hexdigest()
        assert out["page"] == out["page_count"] == 2 and out["bbox"] == BOX
        assert out["method"] == "selected_ocr"
        assert not {"fields", "dimensions", "changes", "preview_png", "as_built"} & out.keys()
        assert out["issues"] or out["readings"]
        assert len(out["readings"]) <= 3
    assert run("asset_assurance", {"case": "highways", "selection": {}})["status"] == "error"


def test_local_page_and_rotated_crop_routes():
    raw = {"pdf_base64": encoded(sheet("BX-7216"))}
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        path = "/api/assurance/selection"
        view = {**raw, "selection": {"page": 1}}
        response = client.post(path, json=view)
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        out = response.json()
        assert out["method"] == "overview" and "readings" not in out
        assert out["page"] == out["page_count"] == 1
        assert len(out["preview_png"]) <= 480_000
        with Image.open(io.BytesIO(base64.b64decode(out["preview_png"]))) as im:
            assert im.format == "PNG" and im.width > im.height
        crop = client.post(path, json={**raw, "selection": {"page": 1, "bbox": BOX, "rotate": 90}})
        out = crop.json()
        assert out["method"] == "selected_ocr" and out["rotate"] == 90
        with Image.open(io.BytesIO(base64.b64decode(out["preview_png"]))) as im:
            assert im.height > im.width
        for bad in [
            raw,
            {**view, "path": "x"},
            {**view, "selection": {"page": 2}},
            {**view, "include_previews": False},
            {**view, "selection": None},
        ]:
            assert client.post(path, json=bad).status_code == 400
        for action in ("extract", "dimensions", "review", "report"):
            assert client.post("/api/assurance/" + action, json=view).status_code == 400


def test_tiff_and_bad_files():
    args = {"selection": {"page": 1}, "include_previews": True}
    pixels = Image.new("L", (480, 340), 238)
    out = run(TOOL, {**args, "pdf_base64": encoded(tiff(pixels, description="PRIVATE"))})
    assert out["method"] == "overview" and out["contrast_adjusted"]
    assert b"PRIVATE" not in base64.b64decode(out["preview_png"])
    crop = run(
        TOOL,
        {
            **args,
            "pdf_base64": encoded(tiff(pixels)),
            "selection": {"page": 1, "bbox": [15, 40, 240, 70]},
        },
    )
    assert crop["enhanced_png"] and crop["preview_png"]
    assert not crop["readings"] and crop["issues"] == ["no_legible_text"]
    for raw in [b"invalid", tiff(Image.new("L", (2, 2)))]:
        out = run(TOOL, {"selection": {"page": 1, "bbox": BOX}, "pdf_base64": encoded(raw)})
        assert out["status"] == "error" and "preview_png" not in out


def test_optional_ocr_and_table_pass():
    class Missing:
        def engine(self):
            raise ImportError()

    im = Image.new("L", (70, 180), 255)
    p = ImageDraw.Draw(im)
    p.line((10, 0, 10, 179), 0)
    p.line((0, 130, 69, 130), 0)
    p.line((15, 20, 25, 20), 0)
    out = _remove_rules(im)
    assert out.getpixel((10, 173)) == out.getpixel((32, 130)) == 255
    assert im.getpixel((10, 173)) == out.getpixel((20, 20)) == 0
    assert _transcribe(Missing(), im) == ([], ["ocr_unavailable"], {})
    for tone in (0, 100, 245, 255):
        assert _transcribe(Missing(), Image.new("L", (80, 14), tone)) == (
            [],
            ["no_legible_text"],
            {},
        )


def test_recovers_small_printed_status_when_ocr_installed():
    pytest.importorskip("tesserocr")
    pytest.importorskip("tessdata")
    payload = {"pdf_base64": encoded(sheet("BX-7216")), "selection": {"page": 1, "bbox": BOX}}
    out = run(TOOL, payload)
    assert any(item["text"] == "AS BUILT" for item in out["readings"])
    assert out["quality"]["engine"] and out["review_required"]
