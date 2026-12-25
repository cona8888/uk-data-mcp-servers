"""Positioned UK drawing notes, weak scan marks and incomplete references."""

from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from test_dimensions import line

from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance import stamps
from uk_data_mcp.assurance._pdf_worker import RasterLimit, _large_image
from uk_data_mcp.assurance.title_block import Word, _component_columns


@pytest.mark.parametrize(
    ("note", "kind", "value"),
    [
        ("Existing 450mmØ", "diameter", "450"),
        ("Ø375mm culvert", "diameter", "375"),
        ("Drain 150mmØ", "diameter", "150"),
        ("peipiau 150mm plastig", "diameter", "150"),
        ("450mm cover in footways", "cover", "450"),
        ("Single door 500mm wide feeder pillar", "width", "500"),
        ("C20 concrete surround 150mm thick", "thickness", "150"),
        ("600x450 - Frame depth 75mm", "depth", "75"),
        ("5 metre high steel lighting column", "height", "5000"),
        ("(text 500mm high)", "height", "500"),
        ("with 1.25m end bars", "length", "1250"),
    ],
)
def test_specification(note, kind, value):
    [v] = dim.labelled(line(note), "layout")
    assert v["value_mm"] == value and v["kind"] == kind and v["review_required"]
    assert v["label_bbox"] and v["context"] and v["unit_basis"] == "value"
    if note.startswith("5 metre"):
        assert v["raw"] == "5 metre"


@pytest.mark.parametrize(
    "note",
    [
        "Ø300mm or Ø450mm",
        "Ø300mm minimum",
        "Existing 100-150mmØ",
        "450 cover in carriageway",
        "C20 concrete surround 150mm thick max",
        "TSRGD dia. 1024.2",
        "1:250 @ A3",
        "140mm nominal diameter black duct",
        "1:40 fall at chainage 150mm",
        "proposed 300mmØ if approved",
        "Ø400mm ≤",
        "with 1.25m end bars if required",
        "Type 1 sub-base 100mm minimum",
        "5 metre high steel column with 6 metre extension",
    ],
)
def test_qualified_or_unrelated(note):
    assert not list(dim.labelled(line(note), "layout"))


def test_marking_spacing_is_never_a_width():
    hits = list(dim.labelled(line("3000mm mark, 6000mm gap, 100mm wide"), "layout"))
    assert [(v["kind"], v["value_mm"]) for v in hits] == [("length", "3000"), ("width", "100")]


def test_ocr_stack_needs_aligned_heading_and_material(monkeypatch):
    def group(value="45mm", x=100):
        return line("Binder Course", x=100, y=145, height=7, score=96) + line(
            value + " AC20 dense bin 70/100", x=x, y=155, height=7, score=92
        )

    words = group()
    [v] = dim.course_stack(words)
    assert v["value_mm"] == "45" and v["method"] == "ocr" and v["label_bbox"]
    assert not list(dim.course_stack(group(x=139)))
    assert not list(dim.course_stack(words[2:]))
    assert not list(dim.course_stack(group("55mm minimum")))
    assert not list(dim.course_stack(group("55")))
    monkeypatch.setattr(rec, "_upright", lambda *a: None)
    passes = iter([words, group("65mm"), words, words])
    monkeypatch.setattr(rec, "tess_words", lambda *a: next(passes))
    assert not rec._stack_details(None, None, 0)
    assert rec._stack_details(None, None, 0) == [v]


def test_stamp_requires_completed_fields_and_repeat(monkeypatch):
    def stamp(date="04/02/2020"):
        return (
            line("As Built", x=777, y=605, height=12, score=95)
            + line("Date", x=755, y=630, score=96)
            + line(date, x=815, y=630, score=97)
            + line("By", x=761, y=643, score=97)
            + line("Company", x=751, y=655, score=97)
        )

    result = stamps.dated_stamp(stamp())
    assert result["value"] == "as-built" and result["separate_mark"]
    assert not stamps.dated_stamp(stamp("29/02/2021"))
    assert not stamps.dated_stamp(stamp()[:-1])
    assert not stamps.dated_stamp(stamp() + line("NOT", x=753, y=606, score=97))
    assert not stamps.dated_stamp(stamp() + line("REQUIRED", x=815, y=606, score=94))
    passes = iter([stamp(), []])
    monkeypatch.setattr(rec, "region", lambda *a: None)
    monkeypatch.setattr(rec, "tess_words", lambda *a: next(passes))
    assert not rec._check_dated_stamp(None, None)


def test_mark_is_a_pointer_only():
    foot = Image.new("L", (820, 270), 255)
    assert not stamps.oval_hint(foot)
    draw = ImageDraw.Draw(foot)
    draw.ellipse((145, 108, 287, 204), outline=0, width=2)
    assert not stamps.oval_hint(foot)
    for dx in range(183, 249, 9):
        for y in (122, 153, 184):
            draw.rectangle((dx, y, dx + 3, y + 6), fill=0)
    hint = stamps.oval_hint(foot)
    assert hint and hint["review_required"] and "value" not in hint and hint["confidence"] is None
    x, y, r, b = hint["bbox"]
    assert x < 264 < r and y < 875 < b
    amendment = stamps.amendment_hint(line("AS CONSTRUCTED.", score=81))
    assert not amendment
    amendment = stamps.amendment_hint(line("AS CONSTRUCTED.", score=92))
    assert amendment and amendment["review_required"] and "value" not in amendment


def test_inset_uses_parent_transform_and_still_enforces_limit():
    outer = SimpleNamespace(
        container=None,
        get_matrix=lambda: SimpleNamespace(
            on_rect=lambda x, y, r, b: (50 + x, 50 + y, 50 + r, 50 + b)
        ),
    )
    inner = SimpleNamespace(
        container=outer,
        get_matrix=lambda: SimpleNamespace(on_rect=lambda x, y, r, b: (2 * x, 2 * y, 2 * r, 2 * b)),
    )
    obj = SimpleNamespace(
        container=inner, get_px_size=lambda: (1200, 800), get_bounds=lambda: (0, 0, 400, 230)
    )
    page = SimpleNamespace(
        get_size=lambda: (1000, 600),
        get_rotation=lambda: 0,
        get_objects=lambda **kw: [obj],
        get_bbox=lambda: (0, 0, 1000, 600),
    )
    assert _large_image(page) == (True, False, (50, 150, 850, 917))
    outer.container = inner
    with pytest.raises(RasterLimit):
        _large_image(page)


def test_struck_number():
    img = Image.new("L", (1000, 1000), 255)
    item = {"bbox": [806, 929, 918, 950]}
    assert not rec._struck_serial(img, item, 0)
    draw = ImageDraw.Draw(img)
    draw.line((802, 938, 924, 938), 0, 2)
    assert rec._struck_serial(img, item, 0)


def test_divided_heading_needs_a_full_row():
    columns = []
    for i, (header, value) in enumerate(
        zip(
            ["Publisher", "Zone", "Category", "Number", "Revision"],
            ["MCP", "TR", "21", "028", "C03"],
            strict=True,
        )
    ):
        x = 691 + 53 * i
        columns.extend([Word(header, x, 914, x + 22, 920), Word(value, x, 927, x + 22, 936)])
    assert [v["value"] for v in _component_columns(columns)] == ["MCP-TR-21-028", "C03"]
    assert not list(_component_columns(columns[:-1]))
    assert not list(_component_columns(columns + [Word("023", 850, 927, 872, 936)]))


def test_colon_value_needs_repeated_text_and_readable_headings(monkeypatch):
    data = line("5726:190", x=875, y=941) + line("B", x=962, y=941)
    assert not rec._repeated_pair(data)
    pair = rec._repeated_pair(data + line("5726:190", x=875, y=311))
    assert pair
    words = line("Drawing No.", x=870, y=931, score=92) + line("Revision", x=959, y=931, score=94)
    words += line("5726:190", x=875, y=941, score=92) + line("B", x=962, y=941, score=93)
    monkeypatch.setattr(rec, "region", lambda *a: None)
    passes = iter([words, words, words, words[2:]])
    monkeypatch.setattr(rec, "tess_words", lambda *a: next(passes))
    assert [i["value"] for i in rec._confirm_repeated_pair(None, None, pair)] == ["5726:190", "B"]
    assert not rec._confirm_repeated_pair(None, None, pair)
