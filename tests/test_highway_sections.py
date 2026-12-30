"""Synthetic controls for road-section figures, scanned cells and raster labels."""

from dataclasses import replace

import pytest
from PIL import Image, ImageDraw
from test_bridge_fields import centred

from uk_data_mcp.assurance import (
    component_grid,
    dimensions,
    raster_sections,
    route_notes,
    section_callouts,
    sections,
    sheet_reference,
    title_block,
    traffic_layout,
)
from uk_data_mcp.assurance.title_block import Word, hit


def glyphs(text, x, y, copies=1):
    return [
        Word(c, x + i * 3, y - 3, x + i * 3 + 3, y + 3)
        for i, c in enumerate(text)
        for _ in range(copies)
    ]


def headroom(words):
    return list(route_notes._stacked_headroom(words, None))


def test_joined_headroom_uses_exact_glyph_bounds():
    label = centred("Minimum", 300, 140)
    compact = centred("HEADROOM=6.45m", 300, 148)
    letters = glyphs(compact.text, compact.left, 148)
    fields = section_callouts.profile_words([label, compact], letters)
    assert [w.text for w in fields] == ["Minimum", "HEADROOM", "=", "6.45m"]
    assert fields[-1].left == letters[9].left
    assert fields[-1].right == letters[-1].right
    (candidate,) = headroom(fields)
    assert candidate["value_mm"] == "6450"
    assert candidate["unit_basis"] == "value" and candidate["review_required"]
    assert candidate["bbox"][0] >= letters[9].left - 1
    for broken in [
        letters[:-1],
        letters + letters[-1:],
        letters + [replace(letters[-2], text="9")],
    ]:
        assert not headroom(section_callouts.profile_words([label, compact], broken))


def test_exact_overprint_is_distinct_from_repeated_digits_and_a_second_layer():
    # 6.66 contains genuine neighbouring 6s in addition to the duplicate print.
    labels = [("Minimum", 300, 140), ("Headroom", 290, 148), ("=", 305, 148), ("6.66m", 315, 148)]
    words = []
    chars = []
    for name, cx, cy in labels:
        v = centred(name, cx, cy)
        chars.extend(glyphs(name, v.left, cy, 2))
        words.append(replace(v, text="".join(c * 2 for c in name)))
    normal = section_callouts.profile_words(words, chars)
    assert [a.text for a in normal] == [k[0] for k in labels]
    assert [v["value_mm"] for v in headroom(normal)] == ["6660"]
    for bad in (chars[:-1], chars + [chars[22]], [*chars[:-1], replace(chars[-1], left=310)]):
        assert section_callouts.profile_words(words, bad) == words


@pytest.mark.parametrize(
    "tail", ["or", "plus", "+", "/", "AOD", "mm", "not", "estimated", "7.1m", "TBC"]
)
def test_stacked_claim_requires_complete_unqualified_minimum(tail):
    stack = [centred(t, 100, 100 + i * 8) for i, t in enumerate(("MINIMUM", "HEADROOM", "5.15m"))]
    assert [v["value_mm"] for v in headroom(stack)] == ["5150"]
    assert not headroom(stack + [centred(tail, 101, 124)])
    assert not headroom(stack + [centred(tail, 118, 116)])
    assert not headroom(stack[1:])
    assert not headroom(stack[:2] + [centred("5.15", 100, 116)])
    assert not headroom(stack[:2] + [centred("5.15m", 114, 116)])


def test_centre_aligned_revision_requires_a_complete_suitability_row():
    def row(txt, xs, y):
        return [centred(v, x, y, 4) for x, v in zip(xs, txt.split(), strict=True)]

    grid = row("Suitability Suitability Description Revision", [822, 852, 880, 949], 905)
    grid += row("A Approved for Stage Complete C04", [822, 842, 858, 873, 899, 950], 913)
    code = hit(
        "drawing_id",
        centred("HX1234-ZZZ-TY-S12-DR-AA-3267", 880, 889),
        "Drawing number (components)",
        "layout",
    )

    def issue(words):
        return [x["value"] for x in sheet_reference._suitability(words, code)]

    assert issue(grid) == ["C04"]
    assert not issue(grid[:-1])
    assert not issue(grid + [centred("C03", 969, 913, 4)])
    assert not issue(grid[:-1] + [centred("C04", 954, 913, 4)])
    assert not issue(grid[:-2] + [centred("Complete?", 899, 913, 4), centred("A6", 950, 913, 4)])
    assert not issue(grid[:3] + grid[4:])


def test_separate_verge_labels_require_space_between_ink_runs():
    field = Word("VERGEVERGE", 100, 170, 131, 176)
    chars = glyphs("VERGE", 100, 173) + glyphs("VERGE", 116, 173)
    words = section_callouts.profile_words([field], chars)
    assert [(w.text, w.cx) for w in words] == [("VERGE", 107.5), ("VERGE", 123.5)]
    assert section_callouts.profile_words([field], glyphs(field.text, 100, 173)) == [field]
    assert section_callouts.profile_words([field], chars[1:]) == [field]


def road_values(words, unit="m"):
    note = {
        "unit": unit,
        "method": "layout",
        "raw": "ALL DIMENSIONS ARE IN METRES",
        "bbox": [1, 2, 82, 7],
        "confidence": None,
    }
    return list(
        sections.road_widths(list(dimensions._segments(words)), note, dimensions._candidate)
    )


def test_single_lane_strip_needs_peers_units_and_its_own_size():
    entries = [centred("SECTION", 55, 58)]
    for text, amount, x, y in [
        ("VERGE", "2.48", 120, 229),
        ("HARDSTRIP", "0.70", 151, 229),
        ("LANE", "3.87", 166, 205),
        ("HARDSHOULDER", "3.22", 194, 229),
    ]:
        entries += [centred(text, x, y), centred(amount, x, y + 8)]
    assert {v["value_mm"] for v in road_values(entries)} == {"2480", "700", "3870", "3220"}
    assert not road_values(entries, "mm")
    assert not road_values(entries[1:])
    assert not road_values(entries[:-1])
    assert not road_values(entries + [centred("max", 166, 221)])
    assert not road_values(entries + [centred("3.86", 166, 213)])


def test_four_line_path_caption_is_not_just_a_footway():
    words = [centred("SECTION", 270, 120), centred("LANE", 290, 125), centred("HARDSTRIP", 80, 160)]
    words += [
        centred(v, 180, 210 + i * 8)
        for i, v in enumerate(["SHARED", "CYCLE", "WAY/", "FOOTWAY", "3.08"])
    ]
    words += [centred(txt, x, y) for x in (158, 202) for txt, y in [("VERGE", 252), ("0.63", 260)]]
    entries = road_values(words)
    assert {v["label"] for v in entries} == {"Shared cycleway/footway width", "Verge width"}
    assert not road_values(words[:-1])
    assert not road_values(words[:3] + words[4:])


def test_two_votes_can_veto_a_cell_and_never_supply_a_letter(monkeypatch):
    def cell(text, x, y):
        return replace(centred(text, x, y, 6), confidence=95)

    def frame(end="101212", version="C01", where="$02"):
        data = [
            cell(v, 839 + i * 22, 910 + 19 * (i >= 3))
            for i, v in enumerate(("HX123456", "ABC", "XYZ", where, "-DR-RD-", end))
        ]
        return data, cell("Location", 871, 938), cell("Revision", 954, 956), cell(version, 954, 967)

    def run(first, second):
        votes = iter([first, second])
        monkeypatch.setattr(component_grid, "_drawing_rows", lambda _: next(votes))
        return component_grid.printed_pair([], lambda *_: None, lambda *_: [])

    monkeypatch.setattr(component_grid, "_letter_digits", lambda *_: None)
    assert not run(frame(), frame())

    def reread(crop, ocr, bounds, count):
        return cell("S02", 874, 926) if bounds[1] < 950 else cell("C01", 954, 967)

    monkeypatch.setattr(component_grid, "_letter_digits", reread)
    assert [v["value"] for v in run(frame(), frame(version="CO1"))] == [
        "HX123456-ABC-XYZ-S02-DR-RD-101212",
        "C01",
    ]
    for mismatch in [
        frame(end="101213"),
        frame(where="$03"),
        frame(version="C02"),
        frame(where="R02"),
    ]:
        assert not run(frame(), mismatch)


def test_empty_raster_cannot_supply_a_title_or_figure(monkeypatch):
    image = Image.new("L", (1400, 900), 255)
    frame = component_grid.Grid(811, 941, 900, 939, "")
    assert not raster_sections._title(image, frame, lambda *_: [], None)
    assert not raster_sections._width(image, lambda *_: [], (330, 360, 351, 6))
    monkeypatch.setattr(raster_sections, "_values", lambda *a, **kw: centred("5.40m", 330, 351))
    # Without a caption no number may stand alone as a width.
    assert not raster_sections._width(image, lambda *_: [], (330, 360, 351, 6))


@pytest.mark.parametrize(
    "extra",
    [
        "OR",
        "5.3",
        "To",
        "0+430",
        "±",
        "MAX",
        "TBC",
        "Varies",
        "MIN.",
        "APPROX",
        "asphalt",
        "nominal",
        "proposed",
        "NOT",
    ],
)
def test_read_width_checks_the_neighbouring_print(monkeypatch, extra):
    image = Image.new("L", (1800, 1200), 255)
    caption = replace(centred("Verge", 330, 360), confidence=98)
    width = replace(centred("5.40m", 330, 351), confidence=93)
    monkeypatch.setattr(
        raster_sections,
        "_values",
        lambda p, r, pattern, *a, **kw: width if pattern.startswith("[") else caption,
    )

    def read(words):
        return raster_sections._width(image, lambda *_: words, (330, 360, 351, 6))

    assert read([caption, width])["value_mm"] == "5400"
    assert not read([caption, width, centred(extra, 340, 351)])
    assert not read([])
    assert read([caption, width, centred(extra, 350, 351)])


def test_scan_page_footer_is_a_locator_only():
    footer = [centred(t, 450 + i * 18, 968, 10) for i, t in enumerate(["Page", "8", "of", "12"])]
    assert traffic_layout.paginated(footer)
    for bad in (
        footer[:-1],
        footer + footer,
        [*footer[:3], centred("7", 504, 968, 10)],
        [*footer[:3], centred("12", 504, 827, 10)],
    ):
        assert not traffic_layout.paginated(bad)

    def label(s, x, y):
        return replace(centred(s, x, y, 8), confidence=92)

    arr = [label("GENERAL", 851, 848), label("ARRANGEMENT", 892, 848)]
    assert not traffic_layout._arrangement(arr)
    arr.extend([label("TRAFFIC", 851, 762), label("MANAGEMENT", 890, 762)])
    assert traffic_layout._arrangement(arr)
    assert not traffic_layout._arrangement([*arr, label("NO", 820, 762)])
    assert not traffic_layout._arrangement(arr + arr)
    assert not traffic_layout._arrangement([*arr[:-1], replace(arr[-1], confidence=39)])


def test_traffic_issue_requires_duplicate_heading_and_value():
    def row(rev, code):
        def w(txt, x, y):
            return replace(centred(txt, x, y, 6), confidence=92)

        return [
            w("Drawing", 837, 928),
            w("No.", 850, 928),
            w("Rev", 939, 928),
            w(code, 879, 942),
            w(rev, 939, 942),
        ]

    serial = "AD-ZZ1025-24-982"
    a = row("3", serial)
    assert [h["value"] for h in traffic_layout._identifiers([a, a])] == [serial, "3"]
    for b in [a[:-1], a[1:], a + [a[3]], a + [a[4]], row("4", serial), row("3", serial[:-1] + "3")]:
        assert not traffic_layout._identifiers([a, b])


def test_traffic_decimal_needs_a_real_point_and_no_qualifiers():
    im = Image.new("L", (476, 83), 255)
    pen = ImageDraw.Draw(im)
    for x in (205, 226, 240):
        pen.rectangle((x, 28, x + 10, 46), fill=0)
    pen.rectangle((255, 32, 270, 46), fill=0)
    assert not traffic_layout._decimal(im, 54)
    pen.rectangle((219, 44, 221, 46), fill=0)
    assert traffic_layout._decimal(im, 54)
    pen.rectangle((192, 38, 201, 40), fill=0)
    assert not traffic_layout._decimal(im, 54)


def test_unmarked_rule_is_insufficient_for_traffic_offset():
    row = [(i, 20, i + 12, 38) for i in (20, 40, 54, 68)]
    im = Image.new("L", (476, 83), 255)
    pen = ImageDraw.Draw(im)
    pen.line((82, 54, 280, 54), fill=0, width=2)
    assert not traffic_layout._straightened(im, row)
    pen.polygon([(109, 50), (109, 58), (127, 54)], fill=0)
    assert not traffic_layout._straightened(im, row)
    pen.polygon([(180, 50), (180, 58), (162, 54)], fill=0)
    assert traffic_layout._straightened(im, row)


def test_traffic_offset_needs_the_shaded_side_of_the_leader():
    patch = Image.new("L", (476, 83), 255)
    assert not traffic_layout._road_band(patch, 17, 140)
    ImageDraw.Draw(patch).rectangle((330, 0, 470, 82), fill=210)
    assert traffic_layout._road_band(patch, 17, 140)
    assert not traffic_layout._road_band(patch, -140, -17)
    ImageDraw.Draw(patch).rectangle((10, 0, 168, 82), fill=210)
    assert not traffic_layout._road_band(patch, 17, 140)


def traffic_cells(issue="Q08", stage="Stage"):
    def word(text, x, y, h=3):
        return replace(centred(text, x, y, h), confidence=95)

    cells = []
    for text, coords, y, h in (
        ("Drawing Number Revision", (808, 819, 957), 922, 3),
        ("Project Originator Volume", (807, 879, 913), 928, 3),
        ("HX432190 YYY MPA", (815, 879, 913), 936, 6),
        ("PW " + stage + " Code", (954, 961, 969), 943, 3),
        ("M7F DR AX 2746", (880, 895, 914, 934), 949, 6),
        ("Section Type ID Direction Type Role Number", (807, 828, 846, 880, 895, 914, 934), 956, 3),
    ):
        cells.extend(word(t, x, y, h) for t, x in zip(text.split(), coords, strict=True))
    if issue:
        cells.append(word(issue, 963, 932, 6))
    return cells


@pytest.mark.parametrize("stage", ["Stage", "Stg"])
@pytest.mark.parametrize("method", ["ocr", "layout"])
def test_revision_does_not_cross_a_stage_heading(stage, method):
    for version in ("Q08", None):
        words = traffic_cells(version, stage)
        words.append(replace(centred("3", 963, 953), confidence=96))
        assert [
            v["value"] for v in title_block.recognise(words, method) if v["key"] == "revision"
        ] == ([version] if version else [])


def test_component_grid_requires_repeated_ink_and_an_independent_issue(monkeypatch):
    cells = traffic_cells()

    def run(first, second, third=None):
        return component_grid.direction_pair(
            first, lambda *_: None, lambda *args: second if args[-1] == 11 else third or []
        )

    monkeypatch.setattr(component_grid, "_letter_digits", lambda *_: None)
    assert [v["key"] for v in run(cells, cells)] == ["drawing_id"]
    monkeypatch.setattr(component_grid, "_letter_digits", lambda *_: cells[-1])
    assert [v["value"] for v in run(cells, cells)] == ["HX432190-YYY-MPA-M7F-DR-AX-2746", "Q08"]
    assert not run(cells, traffic_cells(None))
    for bad in ("Q09", "R08"):
        assert [v["key"] for v in run(cells, traffic_cells(bad))] == ["drawing_id"]
    vague = traffic_cells("QOB")
    assert [v["key"] for v in run(vague, vague)] == ["drawing_id"]
    assert [v["key"] for v in run(vague, vague, cells)] == ["drawing_id", "revision"]
    changed = [replace(w, text="2745") if w.text == "2746" else w for w in cells]
    assert not run(cells, changed)
    assert not run(cells, cells + [cells[-2]])
