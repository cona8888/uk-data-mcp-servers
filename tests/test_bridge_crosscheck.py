"""The optional image pass is independent of register, handback and primary readings."""

import base64
import hashlib
import io
import subprocess
from types import SimpleNamespace

import pytest
from mcp import Client
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import BooleanObject, NameObject
from starlette.testclient import TestClient
from test_bridge_details import packed_fax
from test_drawing_page import fixture as report
from test_title_block import sheet

from uk_data_mcp.assurance import _pdf_worker, recognition
from uk_data_mcp.bridge_check import (
    _worker,
    archive,
    faded,
    issue_cells,
    linework,
    notes,
    raster,
    service,
    web,
)
from uk_data_mcp.civil_server import create_server, invoke
from uk_data_mcp.webapp import create_app


def tiff(*, frames=1):
    f = io.BytesIO()
    im = Image.new("L", (520, 350), 250)
    im.save(f, "TIFF", save_all=True, append_images=[im] * (frames - 1))
    return f.getvalue()


def encoded(data):
    return base64.b64encode(data).decode("ascii")


def mask(**kwargs):
    page = PdfReader(io.BytesIO(packed_fax(**kwargs))).pages[0]
    image = page["/Resources"]["/XObject"]["/Im0"]
    del image["/ColorSpace"]
    image[NameObject("/ImageMask")] = BooleanObject(True)
    writer = PdfWriter()
    writer.add_page(page)
    f = io.BytesIO()
    writer.write(f)
    return f.getvalue()


@pytest.mark.parametrize(
    ("value", "mm"),
    [
        ("4m", "4000"),
        ("12.36m", "12360"),
        ("0.023m", "23"),
        ("4.075m", "4075"),
        ("210mm", "210"),
        ("234", None),
        ("74.2", None),
        ("7300M", None),
        ("0m", None),
        ("1,5m", None),
        ("A03", None),
        ("3'6\"", None),
        ("1:250", None),
        ("±120", None),
        ("1.0004m", None),
        ("20m2", None),
        ("120cm", None),
    ],
)
def test_suffix_and_exact_conversion(value, mm):
    assert linework.mm(value, None) == mm


def test_repeated_mm_note_only(monkeypatch):
    im = Image.new("L", (500, 600), 255)
    note = {"unit": "mm", "raw": "All dimensions in millimetres", "bbox": [555, 867, 610, 877]}

    def check(*values):
        notes = iter(values)
        monkeypatch.setattr(linework, "_read_notes", lambda *a: next(notes, []))
        return linework.note_for_page(im, None, 0)

    assert check([note]) is None
    assert check([note, note]) is None
    assert check([note], [], [note]) is None
    assert check([note], [note], [], [{**note, "unit": "m"}]) is None
    assert check([note], [{**note, "bbox": [406, 705, 455, 734]}]) is None
    other = {**note, "raw": "Dimensions in millimetres for this detail"}
    assert check([other], [other]) is None
    assert linework.mm("250", check([note], [note])) == "250"
    assert linework.mm("250", {"unit": "m"}) is None
    assert linework.mm("20m", note) == "20000"


def test_punctuation_must_be_visible_and_damaged_digits_must_agree():
    im = Image.new("L", (55, 19), 255)
    draw = ImageDraw.Draw(im)
    for i in (0, 22, 40):
        draw.rectangle((i, 1, i + 7, 18), fill=0)
    box = (0, 0, *im.size)
    assert not linework.punctuation(im, box, "3.5m")
    draw.rectangle((13, 15, 15, 17), fill=0)
    assert linework.punctuation(im, box, "3.5m")
    assert not linework.punctuation(im, box, "35m")
    assert not linework.punctuation(im, box, "35.0m")
    assert linework.agreed([("7309", 96), ("7300", 90), ("7300", 94)]) is None
    assert linework.agreed([("7200", 96)] * 2) is None
    assert linework.agreed([("7200", 78)] * 3) is None
    assert linework.agreed([("5200", 97)] * 3) == "5200"


def sketch(tips=True):
    im = Image.new("L", (430, 180), 255)
    dr = ImageDraw.Draw(im)
    dr.line((30, 110, 370, 110), fill=0, width=2)
    for x in (30, 199, 370):
        dr.line((x, 103, x, 134), fill=0, width=2)
    if tips:
        for x, d in [(30, 1), (370, -1)]:
            dr.polygon([(x, 110), (x + d * 18, 106), (x + d * 18, 114)], fill=0)
    for x in (170, 186, 202, 218):
        dr.rectangle((x, 84, x + 10, 101), fill=0)
    return im


def test_arrows_ignore_crossing_leader_without_inventing_an_endpoint(monkeypatch):
    monkeypatch.setattr(linework, "votes", lambda *a: [("4200", 94)] * 3)
    monkeypatch.setattr(
        linework, "note_for_page", lambda *a: {"unit": "mm", "bbox": [30, 100, 180, 119]}
    )
    assert not list(linework.callouts(sketch(False), None, 0, []))
    rows = list(linework.callouts(sketch(), None, 0, []))
    assert len(rows) == 1
    row = rows[0]
    assert row["kind"] == "unassigned" and row["printed"] == "4200"
    assert row["unit_basis"] == "general_note" and row["line_type"] == "opposing_arrows"
    assert row["line_bbox"][0] < 100 and row["line_bbox"][2] > 850
    turned = sketch().transpose(Image.Transpose.ROTATE_90)
    vertical = list(linework.callouts(turned, None, 0, []))
    assert len(vertical) == 1 and vertical[0]["rotate_ccw"] == 270
    assert vertical[0]["bbox"] == recognition._turned_box(row["bbox"], 270)
    sideways = list(linework.callouts(turned, None, 90, []))
    assert sideways[0]["rotate_ccw"] == 0 and sideways[0]["unit_rotate_ccw"] == 90
    assert sideways[0]["bbox"] == row["bbox"]
    monkeypatch.setattr(linework, "note_for_page", lambda *a: None)
    issues = []
    assert not list(linework.callouts(sketch(), None, 0, issues))
    assert "check_dimension_unit" in issues


@pytest.mark.parametrize(
    "phrase",
    [
        "ALL DIMENSIONS ARE IN MILLIMETRES",
        "ALL DIMENSIONS IN MILLIMETERS UNLESS OTHERWISE NOTED.",
        "ALL DIMENSIONS ARE IN MM UNLESS STATED OTHERWISE",
    ],
)
def test_upper_note_must_be_consistent_and_general(phrase):
    good = (phrase, 90)
    assert notes.classify([good, good, ("", 0)]) == "mm"
    assert notes.classify([good, (phrase, 85)]) is None
    for competing in (
        "ALL DIMENSIONS ARE IN METRES",
        "ALL DIMENSIONS IN FEET AND INCHES",
        "ALL DIMENSIONS IN MM EXCEPT LENGTHS",
        "ALL DIMENSIONS ARE IN MM AND LEVELS ARE IN M",
        "DECK DIMENSIONS ARE IN MM",
        "DIMENSIONS IN MM",
    ):
        assert notes.classify([good, good, (competing, 61)]) == "conflict"


def test_check_notes_both_ends_before_using_units(monkeypatch):
    im = Image.new("L", (3000, 2000), 255)
    box = (2610, 140, 2820, 159)
    monkeypatch.setattr(notes, "_lines", lambda _: [box])
    monkeypatch.setattr(notes, "_reading", lambda *a: ("ALL DIMENSIONS IN MM.", 95))
    monkeypatch.setattr(linework, "_read_notes", lambda *a: [])
    assert linework.note_for_page(im, None, 270) == {
        "unit": "mm",
        "bbox": linework.page_box(im.size, box, 270),
    }
    monkeypatch.setattr(linework, "_read_notes", lambda *a: [{"unit": "m"}])
    assert linework.note_for_page(im, None, 0) is None
    monkeypatch.setattr(notes, "_reading", lambda *a: ("ALL DIMENSIONS IN M", 95))
    monkeypatch.setattr(
        linework, "_read_notes", lambda *a: [{"unit": "mm", "raw": "ALL DIMENSIONS IN MM"}]
    )
    assert linework.note_for_page(im, None, 90) is None


def test_sideways_requires_repeated_heading_and_unique_direction(monkeypatch):
    page = Image.new("L", (1200, 1820), 255)

    def check(*phrases):
        reads = iter(phrases)

        def words(*args):
            return [SimpleNamespace(token=t, confidence=91) for t in next(reads, "").split()]

        monkeypatch.setattr(notes, "tess_words", words)
        return notes.sideways(page, None)

    good = "GENERAL ARRANGEMENT"
    assert check(good, good) == 270
    assert check("", good, "ARRANGEMENT") == 90
    assert check(good, good, good, good) == 0
    assert check("BRIDGE", "BRIDGE") == 0
    assert check("TITLE", "DRAWING") == 0
    assert notes.sideways(page.transpose(Image.Transpose.ROTATE_90), None) == 0


def test_manual_locations_are_bounded_and_never_include_numbers(monkeypatch):
    im = Image.new("L", (3000, 2400), 255)
    monkeypatch.setattr(faded, "_rules", lambda _: [(1, 1, 1)] * 2)
    monkeypatch.setattr(
        faded,
        "_groups",
        lambda *a: [(0, (x, 450, x + 35, 466)) for x in range(200, 1800, 100)],
    )
    assert list(faded.areas(im, 0)) == []
    assert list(faded.areas(im.resize((1860, 1200)), 90)) == []
    candidates = list(faded.areas(im, 270))
    assert len(candidates) == len({tuple(c["bbox"]) for c in candidates}) == 6
    assert all(c.keys() == {"bbox", "reason", "rotate_ccw"} for c in candidates)


def test_rotated_note_preview_uses_own_angle():
    dim = {
        "bbox": [301, 400, 375, 410],
        "rotate_ccw": 0,
        "unit_basis": "general_note",
        "unit_bbox": [800, 111, 815, 211],
        "unit_rotate_ccw": 270,
    }
    record = {"title": None, "manual_checks": [], "dimensions": [dim]}
    crops = _worker._evidence(Image.new("L", (900, 1200), 255), record)
    assert set(crops) == {"301,400,375,410,0", "800,111,815,211,270"}
    with Image.open(io.BytesIO(base64.b64decode(crops["800,111,815,211,270"]))) as note:
        assert note.width > note.height


def test_misleading_revision_never_selected(monkeypatch):
    monkeypatch.setattr(
        issue_cells, "passes", lambda *a, **kw: [("B02", 93), ("C02", 89), ("B02", 97)]
    )
    assert issue_cells.text(None, None, None, issue_cells._SHORT, 65) is None
    monkeypatch.setattr(issue_cells, "passes", lambda *a, **kw: [("A01", 88), ("A01", 90)])
    assert issue_cells.text(None, None, None, issue_cells._SHORT, 65) == "A01"
    assert issue_cells.text(None, None, None, issue_cells._NUMBER, 65) is None


def test_scan_transaction_drops_incomplete_jobs(monkeypatch):
    def fail(*a, **kw):
        assert kw["input"] == b"%PDF-1" and kw["timeout"] == 25
        raise subprocess.TimeoutExpired("reader", 25)

    monkeypatch.setattr(subprocess, "run", fail)
    for _ in range(3):
        with pytest.raises(ValueError, match="stopped"):
            service.read(b"%PDF-1")
    for args in (
        {"path": "x"},
        {"pdf_base64": "!!!!"},
        {"pdf_base64": None},
        {"pdf_base64": encoded(b"foo")},
        {"pdf_base64": encoded(b"%PDF-1"), "include_preview": 1},
    ):
        with pytest.raises(ValueError):
            service.invoke(args)
    with pytest.raises(ValueError):
        service.read(b"%PDF-" + b"x" * service.MAX_PDF)


def test_mask_checks_geometry_and_does_not_lift_general_limits(monkeypatch):
    monkeypatch.setattr(recognition, "MAX_PIXELS", 100)
    monkeypatch.setattr(_pdf_worker, "MAX_FAX_PREVIEW", 95000)
    assert raster._preflight(mask()) == ("mask", (300, 200))
    flags = []
    im = raster.render(mask(), flags)
    assert im.mode == "L" and im.width * im.height <= 95000 and flags == ["check_reduced_mask"]
    for change in (
        dict(mirror=True),
        dict(extra=b"10 20 m 12 90 l S"),
        dict(columns=301),
        dict(rotation=90),
    ):
        with pytest.raises(raster.RasterLimit):
            raster.render(mask(**change), [])
    assert raster._preflight(mask(overlay=True)) == ("ordinary", None)


def test_only_one_bounded_sheet():
    assert raster.render(tiff(), []).size == (520, 350)
    for data in [report(), report(encrypted=True), tiff(frames=2)]:
        with pytest.raises(raster.RasterLimit):
            raster.render(data, [])


def duplicate_setting(*, nested=False, conflict=False):
    # Write a valid xref first. Rename a placeholder without shifting bytes.
    output = io.BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(width=800, height=500)
    target = page if nested else writer.root_object
    target[NameObject("/PrevMode")] = NameObject("/UseOC")
    target[NameObject("/PageMode")] = NameObject("/UseOutlines")
    if conflict:
        target[NameObject("/CopyMode")] = NameObject("/TwoPageLeft")
        target[NameObject("/PageView")] = NameObject("/TwoPageRight")
    writer.write(output)
    return output.getvalue().replace(b"/PrevMode", b"/PageMode").replace(b"/CopyMode", b"/PageView")


def test_conflicting_viewer_panes_are_checked_in_catalog_only():
    from pypdf.errors import PdfReadError

    raw = duplicate_setting()
    issues = []
    with pytest.raises(PdfReadError):
        raster._strict(raw)
    assert raster._preflight(raw, issues) == ("ordinary", None)
    assert issues == ["check_pdf_view"]
    for unsafe in (
        duplicate_setting(nested=True),
        duplicate_setting(conflict=True),
        raw.replace(b"/UseOC", b"/Other"),
        raw.replace(b"/PageMode", b"/PageView"),
    ):
        with pytest.raises((PdfReadError, raster.RasterLimit)):
            raster._preflight(unsafe, [])


def test_archive_cells_use_both_labels_and_do_not_repair_characters(monkeypatch):
    im = Image.new("L", (530, 252), 255)
    monkeypatch.setattr(issue_cells, "_frames", lambda image: iter([(310, 203, 472, 502, 247)]))
    blocks = {
        (314, 207, 468, 243): [(314, 207, 468, 215), (314, 219, 468, 241)],
        (476, 207, 498, 243): [(476, 207, 498, 215)],
    }
    values = {"header": "DRAWINGNO.:", "number": "123456A/010", "rev": "REVISION:"}
    monkeypatch.setattr(issue_cells, "rows", lambda im, box: list(blocks[box]))

    def passes(im, box, engine, **kwargs):
        name = "rev" if box[0] == 476 else "number" if box[1] == 219 else "header"
        value = values[name]
        return [
            (value, 87),
            (value, 93),
            (values.get("conflict", value) if name == "number" else value, 88),
        ]

    monkeypatch.setattr(issue_cells, "passes", passes)
    title = issue_cells.inspect(im, None)
    assert title["drawing_id"] == "123456A/010" and title["revision"] is None
    values["header"] = "DATE"
    assert issue_cells.inspect(im, None) is None
    values["header"] = "DRAWINGNUMBER"
    values["rev"] = "SCALE"
    assert issue_cells.inspect(im, None) is None
    values["rev"] = "REV"
    values["conflict"] = "123456A/018"
    assert issue_cells.inspect(im, None) is None


def test_archive_pair_must_recur_at_same_position():
    number = {"key": "drawing_id", "value": "123/B/456", "bbox": [810, 940, 919, 957]}
    rev = {"key": "revision", "value": "AC", "bbox": [935, 940, 967, 957]}
    cells = [number, rev]
    assert archive.repeated_title([cells, []]) is None
    assert archive.repeated_title([cells, [number, dict(rev, value="AB")]]) is None
    assert archive.repeated_title([cells, [number, dict(rev, bbox=[932, 919, 967, 957])]]) is None
    assert archive.repeated_title([cells, [rev, number]]) is None
    assert archive.repeated_title([cells, cells, []])["revision"] == "AC"


def test_incomplete_digits_only_produce_manual_locations(monkeypatch):
    from uk_data_mcp.assurance import scan_callouts as calls
    from uk_data_mcp.assurance.title_block import Word

    def regions(*args):
        if not args[2]:
            for i in range(9):
                a = 143 + i * 60
                yield calls._road, (a, 180, a + 33, 195), (a + 49, 180, a + 164, 195), 201

    monkeypatch.setattr(calls, "_regions", regions)
    monkeypatch.setattr(
        archive.rules.Panel, "line", lambda *args: [Word("639)", 150, 180, 188, 194, 89)]
    )
    issues = []
    areas = list(archive.details(Image.new("L", (1000, 600), 255), None, issues))
    assert len(areas) == archive.MAX_DETAILS
    assert areas[0] == {"bbox": [143, 300, 307, 339], "reason": "read_original", "rotate_ccw": 0}
    assert all("printed" not in item and "value_mm" not in item for item in areas)
    assert issues == ["check_detail_limit"]


def test_bounded_previews_omit_metadata_and_follow_reading_direction():
    im = Image.new("L", (1800, 1300), 255)
    im.info["comment"] = "do not copy"
    item = {"bbox": [210, 62, 229, 200], "rotate_ccw": 270}
    checks = {"title": None, "dimensions": [], "manual_checks": [item, item]}
    crops = _worker._evidence(im, checks)
    assert list(crops) == ["210,62,229,200,270"]
    with Image.open(io.BytesIO(base64.b64decode(next(iter(crops.values()))))) as cut:
        assert cut.width > cut.height and "comment" not in cut.info
    assert (
        len(
            _worker._evidence(
                im, dict(checks, manual_checks=[{"bbox": [i, 62, 300, 264]} for i in range(99)])
            )
        )
        <= 36
    )


def test_cad_allowance_counts_all_glyph_masks_including_repeats():
    def item(w=150, h=1, bits=1, container=None):
        return SimpleNamespace(
            get_px_size=lambda: (w, h),
            container=container,
            get_metadata=lambda: SimpleNamespace(bits_per_pixel=bits),
            get_filters=lambda: [],
        )

    def check(items):
        return raster._small_strips(SimpleNamespace(get_objects=lambda **kw: iter(items)))

    assert check([item()] * 6000)
    assert not check([item()] * 8200)
    assert not check([item(512)] * 6000)
    assert not check([item(bits=8)] * 110)
    assert not check([item(h=2)] * 181)
    assert not check([item(container=object())] * 106)
    assert not check([item()] * 100 + [item(2300, 1)])


def test_soft_time_limit_keeps_completed_evidence(monkeypatch):
    monkeypatch.setattr(recognition.Reader, "engine", lambda self: object())
    monkeypatch.setattr(issue_cells, "inspect", lambda *args: {"revision": "D01"})

    def stopped(*args):
        yield {"value_mm": "5300"}
        raise recognition._TimeLimit

    monkeypatch.setattr(linework, "callouts", stopped)
    result = _worker.run(tiff())
    assert result["issues"] == ["ocr_time_limit"]
    assert result["title"]["revision"] == "D01"
    assert result["dimensions"] == [{"value_mm": "5300"}]


@pytest.mark.asyncio
async def test_mcp_separate_and_no_asset_data(monkeypatch):
    async with Client(create_server()) as client:
        listed = await client.list_tools()
        tool = next(t for t in getattr(listed, "tools", listed) if t.name == service.TOOL)
        assert tool.annotations.read_only_hint and not tool.annotations.open_world_hint
        assert set(tool.input_schema["properties"]) == {"pdf_base64", "include_preview"}
        data = tiff()
        args = {"pdf_base64": encoded(data)}
        wrong = await invoke(None, service.TOOL, {**args, "register_csv": "x"})
        assert wrong["status"] == "error"
        pytest.importorskip("tesserocr")
        reply = await client.call_tool(service.TOOL, args)
        result = reply.structured_content
        assert result["kind"] == "bridge_scan_review"
        assert result["review_required"] and result["status"] == "partial"
        assert result["sha256"] == hashlib.sha256(data).hexdigest()
        assert not result["dimensions"] and not result["title"]
        assert not set(result) & {"fields", "register_csv", "overview", "decision"}


def test_loopback_isolated_page_and_private_preview(monkeypatch):
    def echo(data, include_preview=False):
        assert include_preview and len(PdfReader(io.BytesIO(data)).pages) == 1
        return {
            "status": "partial",
            "kind": "bridge_scan_review",
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    monkeypatch.setattr(service, "read", echo)
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        target = "/api/assurance/bridge"
        page = "/api/assurance/page/14/bridge"
        response = client.post(target, json={"pdf_base64": encoded(sheet("ABC-7216"))})
        assert response.status_code == 200 and "source_document" not in response.json()
        assert client.post(target, json={"pdf_base64": "%" * 3}).status_code == 400
        assert client.post(target, json={"case": "highways"}).status_code == 400
        assert client.post(target + "?token=no", json={}).status_code == 400
        assert (
            client.post(target, headers={"Origin": "https://else.example"}, json={}).status_code
            == 403
        )
        orig = report()
        headers = {"content-type": "application/pdf"}
        response = client.post(page, headers=headers, content=orig)
        assert response.status_code == 200
        src = response.json()["source_document"]
        assert src == {"sha256": hashlib.sha256(orig).hexdigest(), "page": 14, "pages": 14}
        for head in [{"X-Drawing-Selection": "{}"}, {"X-Document-SHA256": "0" * 64}]:
            assert client.post(page, headers={**headers, **head}, content=orig).status_code == 400

        async def stale(*args):
            return {"kind": "bridge_scan_review", "sha256": "0" * 64}

        monkeypatch.setattr(web, "call_tool", stale)
        assert client.post(page, headers=headers, content=orig).status_code == 400
