"""Only a complete drawing cell or locally evidenced printed value should survive."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from PIL import Image

from uk_data_mcp import _bridge_layout as layout
from uk_data_mcp.assurance import overbridge_views as view
from uk_data_mcp.assurance import recognition, ruled_identifier, sheet_reference
from uk_data_mcp.assurance import section_details as section
from uk_data_mcp.assurance.section_chains import Rule
from uk_data_mcp.assurance.title_block import Word

NOTE = {
    "unit": "m",
    "raw": "All dimensions are in metres",
    "bbox": [741, 51, 802, 72],
    "method": "layout",
    "confidence": None,
}
MM = dict(NOTE, unit="mm", raw="All dimensions are in millimetres unless noted otherwise.")


def word(name, x, y, h=6, width=10):
    return Word(name, x - width / 2, y - h / 2, x + width / 2, y + h / 2, 95)


def grid():
    rows = [
        (-3.65, (-10, -5, 13, 17), "DRAWING NUMBER PCF STAGE"),
        (-1.7, (-8, 0, 8, 15), "AA123456 ABC TD1 PCF2"),
        (0, (-8, 0, 8, 15), "PROJECT ORIGINATOR VOLUME SCHEME"),
        (2.25, (0, 15), "003_BB_LNK 8"),
        (4.4, (0, 15), "LOCATION REVISION"),
        (6.84, (-8, 0, 8, 15), "DR HE 00009 P04"),
        (8.5, (-8, 0, 8), "TYPE ROLE NUMBER"),
    ]
    return [
        word(name, 870 + x * 4, 920 + y * 4, 6 if y in (-1.7, 2.25, 6.84) else 4)
        for y, xs, names in rows
        for x, name in zip(xs, names.split(), strict=True)
    ]


def test_read_separate_location_and_ignore_scheme_and_pcf():
    table = grid()
    assert [(i["key"], i["value"]) for i in sheet_reference._centred_table(table)] == [
        ("drawing_id", "AA123456-ABC-TD1-003_BB_LNK-DR-HE-00009"),
        ("revision", "P04"),
    ]
    assert not sheet_reference._centred_table([*table, replace(table[-4], text="P03")])
    for i in range(len(table)):
        assert not sheet_reference._centred_table(table[:i] + table[i + 1 :])
    table[-4] = replace(table[-4], left=895, right=905)
    assert not sheet_reference._centred_table(table)


@pytest.mark.parametrize(
    ("votes", "expected"),
    [
        (("P03", "P03", "P04"), None),
        (("P03", "P03", ""), "P03"),
        (("P03", "P04", ""), None),
        (("P03", "", ""), None),
        (("P03", "P03", "P03"), "P03"),
    ],
)
def test_require_agreement_on_visible_revisions(votes, expected):
    def row(rect, variant):
        val = votes[(0, 1, 3).index(variant)]
        return [word(val, 44, 52)] if val else []

    result = ruled_identifier._twice(SimpleNamespace(line=row), (11, 24, 65, 72), r"[A-Z]\d{2}")
    assert (result.text if result else None) == expected


def test_title_separators_must_be_ink():
    ink = Image.new("L", (160, 64))
    parts = [(4, 12, 24, 34), (46, 12, 66, 34), (88, 12, 108, 34), (130, 12, 150, 34)]
    for a in (24, 66, 108):
        assert not ruled_identifier._underline(ink, parts)
        ink.paste(255, (a - 1, 37, a + 23, 40))
    assert ruled_identifier._underline(ink, parts)
    ink.paste(255, (22, 42, 48, 43))
    assert not ruled_identifier._underline(ink, parts)


def test_low_confidence_competing_field_still_vetoes_the_value():
    reads = iter(
        [word("R04", 50, 14), word("R04", 50, 14), replace(word("R06", 50, 14), confidence=49)]
    )
    panel = SimpleNamespace(line=lambda *args: [next(reads)])
    assert not ruled_identifier._twice(panel, (40, 5, 60, 21), r"[A-Z]\d{2}")


def lanes():
    return [
        word("Lane", 100, 90.4),
        word("1", 100, 95.2, width=3),
        word("3.25", 100, 100),
        word("Lane2", 120, 95.2),
        word("3.50", 120, 100),
        word("Verge", 140, 95.2),
        word("1.00", 140, 100),
    ]


def test_stacked_lane_values_have_individual_evidence_and_a_shared_note():
    layer = layout.Layer({0: lanes()}, [])
    items = list(section._lanes(layer, NOTE))
    assert [(w["label"], w["value_mm"]) for w in items] == [
        ("Lane 1 width", "3250"),
        ("Lane 2 width", "3500"),
        ("Verge width", "1000"),
    ]
    assert len({tuple(w["label_bbox"]) for w in items}) == 3
    assert all(w["review_required"] and w["unit_note"] == NOTE for w in items)
    assert not list(section._lanes(layer, None))
    assert not list(section._lanes(replace(layer, hidden=[word("9", 600, 600)]), NOTE))
    for attr in ("shaded", "suspects"):
        assert not list(section._lanes(replace(layer, **{attr: [layer.words[0][2]]}), NOTE))


@pytest.mark.parametrize(
    "extra",
    [
        word("MIN", 100, 85),
        word("varies", 111, 90.4),
        word("±", 93, 100, width=2),
        word("8", 107, 100, width=2),
    ],
)
def test_decline_qualified_lanes_and_missing_neighbours(extra):
    for ws in (
        lanes()[:3],
        [*lanes(), extra],
        [*lanes()[:3], word("Lane3", 120, 95.2), *lanes()[4:]],
    ):
        assert not list(section._lanes(layout.Layer({0: ws}, []), NOTE))


def test_anchor_to_opposing_abutments_without_scaling_the_arrow():
    words = [
        word("37500", 300, 596),
        word("Abutment", 181, 590),
        word("West", 181, 604),
        word("Abutment", 419, 590),
        word("East", 419, 604),
    ]

    def spans(ws):
        return list(
            filter(None, view._abutments(layout.Layer({0: ws}, []), MM, [Rule(200, 400, 600)]))
        )

    (span,) = spans(words)
    assert span["kind"] == "span" and span["value_mm"] == "37500"
    assert span["line_bbox"] and span["unit_note"] == MM
    assert not spans(words[1:])
    assert not spans([*words[:-1], word("West", 419, 604)])
    assert not spans([*words, word("Min", 289, 596)])


def test_minimum_requires_rendered_value_never_the_hidden_hint(monkeypatch):
    # Plant the wrong number in a search layer.
    layer = layout.Layer(
        {0: []},
        [],
        hidden=[word(c, 150 + 3 * i, 300, width=2) for i, c in enumerate("MINIMUMHEADROOM=9.9m")],
    )
    header = [word("MINIMUM", 157, 300), word("HEADROOM", 175, 300), word("=4.80m", 197, 300)]

    def readings(number):
        it = iter([header, [word(number, 198, 300)]])
        monkeypatch.setattr(view, "_paired", lambda *args: next(it))
        return list(view._minimums(None, layer, None))

    assert not readings("4.85m")
    (size,) = readings("4.80m")
    assert size["kind"] == "clearance" and size["value_mm"] == "4800"
    assert size["raw"] == "4.80m" and size["method"] == "ocr"
    assert size["review_required"] and size["unit_basis"] == "value"


def test_two_scales_must_agree_on_content_and_position(monkeypatch):
    monkeypatch.setattr(recognition, "region", lambda *args: Image.new("L", (80, 42)))

    def result(a, b):
        it = iter([[a], [b]])
        monkeypatch.setattr(view.Panel, "line", lambda *args: next(it))
        return view._paired(None, None, (150, 250, 200, 280), r"[1-9]\d{3}")

    a = word("1500", 168, 263)
    assert result(a, a) == [a]
    assert not result(a, replace(a, text="1800"))
    assert not result(a, replace(a, confidence=74))
    assert not result(a, word("1500", 177, 263))
