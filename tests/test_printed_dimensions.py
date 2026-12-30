"""A position on a PDF can locate a printed label but never supply its value."""

import base64
import hashlib
import io
import json
import subprocess

import pytest
from mcp import Client
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from starlette.testclient import TestClient
from test_title_block import sheet

from uk_data_mcp import bridge_dimensions as tool
from uk_data_mcp import drawing_page as service
from uk_data_mcp import printed_dimensions as figures
from uk_data_mcp._bridge_layout import Layer, displayed
from uk_data_mcp._page_worker import PageError, copy_page
from uk_data_mcp.assurance.title_block import Word
from uk_data_mcp.civil_server import create_server, invoke
from uk_data_mcp.webapp import create_app


def word(text, x, y, h=6):
    half = len(text) * 0.20 * h
    return Word(text, x - half, y - h / 2, x + half, y + h / 2)


def row(text, x, y, h=6):
    out = []
    for value in text.split():
        q = word(value, x + len(value) * h * 0.20, y, h)
        x = q.right + 0.28 * h
        out.append(q)
    return out


NOTE = row("ALL DIMENSIONS ARE IN MILLIMETRES", 600, 70)


def result(words, *, note=NOTE, vertical=(), suspect=()):
    return figures.inspect(Layer({0: [*note, *words], 90: [], 270: list(vertical)}, list(suspect)))


def values(words, **kwargs):
    return [v["value_mm"] for v in result(words, **kwargs)["figures"]]


def bridge(gap=110):
    return [
        word("AW", 300 - gap, 300, 10),
        word("P1", 300, 300, 10),
        word("AE", 300 + gap, 300, 10),
        word("15450", 300 - gap / 2, 322),
        word("26235", 300 + gap / 2, 322),
        word("ABUTMENT", 290 - gap, 425),
        word("PIER", 310, 441),
        word("ELEVATION", 306, 525, 10),
    ]


@pytest.mark.parametrize("gap", [72, 110, 165, 204])
def test_printed_spans_do_not_change_with_support_spacing(gap):
    words = bridge(gap)
    fields = result(words[::-1])["figures"]
    assert [v["value_mm"] for v in fields] == ["15450", "26235"]
    assert [v["label"] for v in fields] == [
        "Elevation span between AW and P1",
        "Elevation span between P1 and AE",
    ]
    assert all(v["unit_note"]["unit"] == "mm" and v["review_required"] for v in fields)
    assert fields[0]["bbox"][2] < fields[1]["bbox"][0]
    for i in (0, 1, 2, 3, 4, 7):
        assert not values(words[:i] + words[i + 1 :])


def test_ambiguous_incomplete_or_qualified_rows_abstain():
    words = bridge()
    for extra in [
        word("15450", 245, 343),
        word("15460", 245, 322),
        word("PLAN", 300, 425, 11),
        word("SKEW", 257, 322),
        word("MAX", 366, 322),
        word("P2", 320, 300, 10),
    ]:
        assert not values([*words, extra])
    assert not values(words, note=[])
    assert not values(words, note=[*NOTE, *row("DIMENSIONS IN METRES", 100, 80)])
    assert not values(words, note=row("DIMENSIONS IN METRES", 100, 80))
    for bad in [word(".", 245, 322), word("P4", 300, 300), word("m", 620, 70)]:
        assert not values(words, suspect=[bad])
    assert not values(words, vertical=[word("3", 678, 245)])


def test_consecutive_piers_match_both_ends_of_the_caption():
    words = [
        *row("CENTRELINE SECTION PIER 02 TO PIER 04", 130, 632, 10),
        word("75000", 250, 405),
        word("92840", 450, 405),
    ]
    up = [v for i in range(3) for v in row(f"PIER 0{i + 2}", 589, 150 + 200 * i, 4)]
    assert values(words, vertical=up) == ["75000", "92840"]
    assert not values(words, vertical=up[:2] + up[4:])
    assert not values(words, vertical=[*up[:-1], word("05", 602, 550, 4)])
    assert not values(words[1:], vertical=up)
    assert not values(
        [*row("CENTRELINE SECTION PIER 02 TO PIER 03", 130, 632, 10), *words[-2:]], vertical=up
    )


def test_positions_follow_vertical_qualifier_and_local_unit():
    text = [*row("5700 MIN.", 320, 272, 4), word("CLEARANCE", 326, 278, 4)]
    (entry,) = result([], vertical=text)["figures"]
    assert entry["label"] == "Minimum clearance" and entry["text_rotation"] == 270
    assert entry["bbox"][0] < 272 < entry["bbox"][2]
    assert entry["bbox"][1] < 677 < entry["bbox"][3]
    assert displayed(displayed(text[0], 270), 90).cx == pytest.approx(text[0].cx)
    assert not values([], vertical=text, note=[])
    assert not values([], vertical=text[:-1])
    assert not values([], vertical=text, suspect=[word(".", 272, 675)])


@pytest.mark.parametrize(
    ("first", "second", "expected", "name"),
    [
        ("MINIMUM 5.7m", "CLEARANCE ENVELOPE", "5700", "Minimum clearance envelope"),
        ("405mm FREEBOARD", "CLEARANCE AVAILABLE", "405", "Available freeboard"),
        ("6075", "HEADROOM CLEARANCE", "6075", "Headroom clearance"),
        ("3250 MINIMUM", "FREEBOARD", "3250", "Minimum freeboard"),
    ],
)
def test_preserve_clearance_qualifiers(first, second, expected, name):
    words = row(first, 200, 307) + row(second, 200, 315)
    (entry,) = result(words)["figures"]
    assert entry["label"] == name and entry["value_mm"] == expected
    assert entry["kind"] == "clearance"
    assert ("unit_note" in entry) == ("m" not in first)
    assert not values([*words, word("NOT", 194, 307)])
    assert not values([*words, word("TBC", 205, 323)])
    assert not values([*words, word("VARIES", 201, 299)])


def test_total_must_be_printed_and_equal_to_the_labelled_components():
    words = [
        word("12000", 350, 300),
        word("1500", 200, 322),
        word("8500", 350, 322),
        word("2000", 500, 322),
        word("VERGE", 200, 330),
        word("CARRIAGEWAY", 350, 330),
        word("SECTION", 350, 465, 9),
    ]
    assert values(words) == ["12000", "1500", "8500", "2000"]
    for i in range(len(words)):
        assert not values(words[:i] + words[i + 1 :])
    assert not values([word("11700", 350, 300), *words[1:]])
    assert not values([*words, word("TBC", 250, 323)])


def test_ignore_formula_terms_and_keep_the_route_qualifier():
    first = row("MINIMUM HEADROOM", 160, 220)
    for last in ("= 5.7m + 'S' CLEARANCE", "5.70m PLUS S", "5.70m TO 6.00m"):
        assert not values([*first, *row(last, 160, 228)])
    assert not values(first + row("=5.7m", 160, 228) + row("+ S", 161, 236))
    assert not values(row("MINIMUM HEADROOM = 5.7m", 160, 220) + [word("+", 226, 220)])
    assert not values(row("MINIMUM HEADROOM = 5.7m", 160, 220) + [word("MAXIMUM", 230, 220)])
    assert not values(row("MINIMUM HEADROOM = 5.7m", 160, 220) + [word("m", 222, 220)])
    assert values(row("MINIMUM 5.7m CLEARANCE", 160, 220)) == ["5700"]
    (reading,) = result([*first, *row("=5.35m", 160, 228)], note=[])["figures"]
    assert reading["raw"] == "5.35m" and reading["value_mm"] == "5350"
    (reading,) = result([*first, *row("6.45m (HIGH LOAD ROUTE)", 160, 228)], note=[])["figures"]
    assert reading["label"] == "Minimum headroom (high load route)"
    assert reading["value_mm"] == "6450"


def test_mixed_text_does_not_fill_in_a_number_unit_or_qualifier():
    rows = row("MINIMUM HEADROOM = 5.7m", 160, 220)
    hidden = [word("?", 500, 400)]
    layer = Layer({0: rows + NOTE, 90: [], 270: []}, hidden, hidden=hidden)
    (item,) = figures.inspect(layer)["figures"]
    assert item["mixed_text"] and item["value_mm"] == "5700"
    for digit in (word("1", rows[-1].left, 220), word("+", rows[-1].right + 12, 220)):
        hidden.append(digit)
        assert not figures.inspect(layer)["figures"]
        hidden.pop()
    layer.words[0] = row("MINIMUM HEADROOM = 5700", 160, 220) + NOTE
    assert not figures.inspect(layer)["figures"]
    layer.words[0] = bridge() + NOTE
    assert not figures.inspect(layer)["figures"]


def test_headroom_captions_and_channel_clearances_preserve_scope():
    captions = [
        ("5.1m INTERNAL HEADROOM, 3.4 DEGREE SLOPE", "Internal headroom (3.4 degree slope)"),
        (
            "1. MINIMUM CLEARANCE BETWEEN BRIDGE SOFFIT AND CHANNEL BED TO BE MINIMUM 3m "
            "ON DOWNSTREAM SIDE OF THE BRIDGE.",
            "Minimum soffit clearance over channel bed (downstream)",
        ),
    ]
    for text, expected in captions:
        (item,) = result(row(text, 100, 212), note=[])["figures"]
        assert item["kind"] == "clearance" and item["label"] == expected
        assert not values(row("OMIT " + text, 100, 212))
        assert not values(row(text + " EXCEPT", 100, 212))
    assert not values(row("MINIMUM CLEARANCE BETWEEN SOFFIT AND RIVER BED = 2m", 100, 212))


@pytest.mark.parametrize("square", [False, True])
def test_labelled_road_widths_preserve_square_basis_and_skip_merged_values(square):
    words = [word("SECTION", 360, 410, 11)]
    for i, (name, value) in enumerate(
        zip(
            ["VERGE", "H/S", "CARRIAGEWAY", "H/S", "VERGE"],
            ["5001500", "1200", "7100", "3300", "2500"],
            strict=True,
        )
    ):
        x = 160 + i * 100
        words.append(word(name, x, 300))
        if square:
            words.extend([word(value, x - 5.5, 310), word("(SQ)", x + 5.5, 310)])
        else:
            words.append(word(value, x, 290))
    entries = result(words)["figures"]
    assert [v["value_mm"] for v in entries] == ["1200", "7100", "3300", "2500"]
    assert all(v["label"].endswith("(SQ)") == square for v in entries)
    assert not values(words[1:])
    assert not values(words, note=[])
    assert not values(words + [word("MIN", 360, 292 if square else 305)])
    if square:
        assert not values(words[:9] + [word("(SKEW)", 365.5, 310)] + words[10:])


def test_track_opening_needs_a_separate_printed_total():
    track = row("ACCESS TRACK", 286, 280)
    width = [
        word("VERGE", 240, 280),
        *track,
        word("VERGE", 360, 280),
        word("1000", 240, 268),
        word("3500", 300, 268),
        word("1000", 360, 268),
        word("ELEVATION", 300, 375, 10),
    ]
    assert values(width) == ["1000", "3500", "1000"]
    assert values(width + [word("5400", 300, 211)]) == values(width)
    assert values(width + [word("5500", 300, 211)]) == ["5500", *values(width)]
    assert not values(width[1:])


def test_separation_requires_a_section_and_road_context():
    units = row("ALL DIMENSIONS ARE IN METRES", 70, 320)
    section = row("TYPICAL SECTION", 220, 228, 10)
    carriageway = word("CARRIAGEWAY", 250, 98)
    verge = word("VERGE", 210, 118)
    separation = row("2.5m SEPARATION", 220, 108)
    source = [*section, carriageway, verge, *separation]
    (item,) = result(source, note=units)["figures"]
    assert item["label"] == "Section separation width" and item["value_mm"] == "2500"
    for i in range(len(source)):
        assert not values(source[:i] + source[i + 1 :], note=units)
    assert not values(source + [word("MINIMUM", 230, 100)], note=units)
    assert not values(source, note=[])


def test_explicit_road_widths_keep_qualifiers_and_overlay_warning():
    units = row("ALL DIMENSIONS ARE IN METRES", 70, 320)
    caption = row("TYPICAL CROSS SECTION", 220, 228, 10)
    groups = [
        [word(n, x, 104), word(label, x, 112), word(component, x, 120)]
        for x, n, label, component in [
            (180, "2.50m", "PROPOSED", "VERGE"),
            (229, "3.65m", "EASTBOUND", "CARRIAGEWAY"),
            (290, "1.00m", "EXISTING", "FOOTWAY"),
        ]
    ]
    words = [*caption, *groups[0], *groups[1], *groups[2]]
    display = Layer({0: words + units, 90: [], 270: []}, [], groups[0])
    items = figures.inspect(display)["figures"]
    assert [f["label"] for f in items] == [
        "Proposed verge width",
        "Eastbound carriageway width",
        "Existing footway width",
    ]
    assert items[0]["translucent_text"] is True
    assert "translucent_text" not in items[1]
    assert not values(words)
    assert not values(words[len(caption) :], note=units)
    assert not values(words[:-1], note=units)
    assert not values([*words, word("TBC", 180, 127)], note=units)
    assert not values(words, note=[*units, *NOTE])
    assert not values(words, note=units, suspect=[word("2", 180, 104)])
    assert not values([*words, word("mm", 190, 104)], note=units)


def test_reject_changed_endpoints_and_basis_in_a_span_caption():
    numbers = [word("75000", 250, 405), word("92840", 450, 405)]
    upright = [v for i in range(3) for v in row(f"PIER 0{i + 2}", 589, 150 + 200 * i, 4)]
    for label in ("PIER 02 TO PIER 04 APPROX", "02 TO PIER 04", "02 TO 04", "PIER 02 TO 04"):
        assert not values(
            [*row(f"CENTRELINE SECTION {label}", 130, 632, 10), *numbers], vertical=upright
        )
    for extra in ("SQUARE", "VARIABLE", "SKEW"):
        assert not values([*bridge(), word(extra, 245, 331)])
    assert not values([*bridge(), word("P?", 250, 300)])


def pdf():
    return sheet(
        "PRIVATE-123",
        extra=[
            (90, 1170, 12, "All dimensions are in millimetres."),
            (300, 960, 12, "MINIMUM 5.7m"),
            (300, 945, 12, "CLEARANCE ENVELOPE"),
            (300, 850, 12, "3120 MINIMUM"),
            (300, 835, 12, "FREEBOARD"),
        ],
    )


def encoded(data):
    return {"pdf_base64": base64.b64encode(data).decode("ascii")}


async def test_mcp_and_workspace_return_the_same_page_without_handback_or_source_text():
    data = pdf()
    args = encoded(data)
    async with Client(create_server()) as client:
        answer = await client.call_tool(tool.TOOL, args)
    result = answer.structured_content
    assert result["kind"] == "source_dimension_review" and result["review_required"]
    assert result["source_document"] == {
        "page": 1,
        "pages": 1,
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    assert result["status"] == "partial"
    assert [v["value_mm"] for v in result["figures"]] == ["5700", "3120"]
    assert "PRIVATE" not in json.dumps(result)
    assert "decision" not in result and "fields" not in result and "dimensions" not in result
    assert await invoke(None, tool.TOOL, args) == result
    url = "/api/assurance/page/1/figures"
    headers = {"Content-Type": "application/pdf"}
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        reply = client.post(url, content=data, headers=headers)
        assert reply.status_code == 200 and reply.json() == result
        assert reply.headers["cache-control"] == "no-store"
        assert service.REVIEW_DIGEST not in reply.headers
        for extra in (
            {"X-Document-SHA256": "changed"},
            {"X-Drawing-Selection": "{}"},
            {"Content-Type": "text/plain"},
        ):
            assert client.post(url, content=data, headers={**headers, **extra}).status_code == 400
        assert client.post(url + "?page=3", content=data, headers=headers).status_code == 400


@pytest.mark.parametrize("angle", [90, 180, 270])
def test_page_rotation_maps_values_labels_and_units_to_the_displayed_page(angle):
    data = pdf()
    source = PdfReader(io.BytesIO(data)).pages[0].rotate(angle)
    stream = io.BytesIO()
    with PdfWriter() as writer:
        writer.add_page(source)
        writer.write(stream)

    def check(raw):
        rows = json.loads(copy_page(raw, 1, figures_only=True)[1])["figures"]
        return {v["raw"]: v for v in rows}

    def position(b):
        for _ in range(angle // 90):
            x, y, r, t = b
            b = [1000 - t, x, 1000 - y, r]
        return b

    original, changed = check(data), check(stream.getvalue())
    assert len(changed) == 2
    for k, item in original.items():
        assert changed[k]["text_rotation"] == angle
        for attr in ("bbox", "label_bbox"):
            assert changed[k][attr] == position(item[attr])
        if "unit_note" in item:
            assert changed[k]["unit_note"]["bbox"] == position(item["unit_note"]["bbox"])


def test_hidden_or_unpainted_digits_cannot_contribute():
    for op in (b"3 Tr ", b"7 Tr ", b"1 g "):
        page = PdfReader(io.BytesIO(pdf())).pages[0]
        stream = DecodedStreamObject()
        stream.set_data(page.get_contents().get_data().replace(b"BT ", b"BT " + op))
        page[NameObject("/Contents")] = stream
        buf = io.BytesIO()
        with PdfWriter() as writer:
            writer.add_page(page)
            writer.write(buf)
        assert not json.loads(copy_page(buf.getvalue(), 1, figures_only=True)[1])["figures"]


def test_page_and_size_limits_with_private_errors(monkeypatch):
    from test_drawing_page import fixture

    args = encoded(pdf())
    for bad in (
        {},
        {"path": "plan.pdf"},
        {"pdf_base64": "_"},
        dict(args, source="private"),
        dict(args, page=0),
        dict(args, page=False),
        dict(args, page="1"),
        dict(args, page=501),
        encoded(b"II*\x00Private"),
        encoded(b"%PDF-private"),
    ):
        with pytest.raises(ValueError) as error:
            tool.invoke(bad)
        assert "private" not in str(error.value).lower()
    with pytest.raises(PageError, match="encrypted"):
        copy_page(fixture(encrypted=True), 14, figures_only=True)
    with pytest.raises(PageError, match="range"):
        copy_page(pdf(), 2, figures_only=True)
    with pytest.raises(PageError, match="invalid"):
        copy_page(pdf(), 1, title_only=True, figures_only=True)
    with pytest.raises(ValueError, match="changed"):
        service.check_pdf_figures(pdf(), 1, "stale")
    monkeypatch.setattr(tool, "MAX_TOTAL", 3)
    with pytest.raises(ValueError, match="9 MiB"):
        tool.invoke(args)

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("private", 20)

    monkeypatch.setattr(subprocess, "run", timeout)
    for _ in range(3):
        with pytest.raises(ValueError, match="timed out"):
            service.check_pdf_figures(pdf(), 1)
