"""Synthetic controls for road-section figures, scanned cells and raster labels."""

from dataclasses import replace

import pytest
from PIL import Image, ImageDraw
from test_bridge_fields import centred
from test_dimensions import line

from uk_data_mcp.assurance import (
    component_grid,
    dimensions,
    raster_sections,
    recognition,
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
    preliminary = grid[:4] + row("S1 Fit for Co-ordination P03", [822, 842, 858, 882, 950], 913)
    assert issue(preliminary) == ["P03"]
    for i in range(4, len(preliminary)):
        assert not issue(preliminary[:i] + preliminary[i + 1 :])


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


def plotted_widths():
    entries = line("ALL DIMENSIONS ARE IN METRES", y=80)
    entries.append(centred("SECTIONS", 200, 115))
    chars = []
    for label, x in [
        ("Verge", 142),
        ("Hardstrip", 170),
        ("Lane 1", 202),
        ("Lane 2", 230),
        ("Verge", 260),
    ]:
        value = "3.66m" if label.startswith("Lane") else "1m" if label == "Hardstrip" else "2m"
        for word in (centred(label, x, 205), centred(value, x, 213)):
            start = word.left
            for part in word.text.split():
                letters = glyphs(part, start, word.cy, 2)
                chars.extend(letters)
                entries.append(
                    Word(
                        "".join(c.text for c in letters),
                        start,
                        word.top,
                        letters[-1].right,
                        word.bottom,
                    )
                )
                start = letters[-1].right + 3
    return entries, chars


def test_twice_printed_lane_and_width_need_both_copies():
    words, chars = plotted_widths()
    read = section_callouts.overprinted_widths
    actual = read(words, chars)
    assert [v["value_mm"] for v in actual] == ["2000", "1000", "3660", "3660", "2000"]
    assert all(v["review_required"] and v["unit_basis"] == "value" for v in actual)
    assert {v["label"] for v in actual} == {
        "Verge width",
        "Hardstrip width",
        "Lane 1 width",
        "Lane 2 width",
    }
    assert not read(words[1:], chars)
    assert not read(words + line("ALL DIMENSIONS IN MM", y=55), chars)
    assert not read([w for w in words if w.token != "SECTIONS"], chars)
    # A literal 11mm, a shifted duplicate or an extra character inside a
    # twice-plotted hard strip must never become 1m.
    clean = [c for c in chars if abs(c.cx - 170) > 4 or c.cy != 213]
    regular = glyphs("11mm", 164, 213)
    i = next(i for i, c in enumerate(chars) if c.cy == 213 and abs(c.cx - 170) < 4)
    for broken in [
        clean + regular,
        clean,
        chars + [replace(chars[i], text="9")],
        [*chars[:i], replace(chars[i], left=chars[i].left - 0.25), *chars[i + 1 :]],
    ]:
        assert all(v["label"] != "Hardstrip width" for v in read(words, broken))
    for token in ("MIN", "mmaaxx", "±", "TTOO", "NNoomm.."):
        assert all(
            v["label"] != "Hardstrip width" for v in read(words + [centred(token, 181, 213)], chars)
        )


def test_path_requires_the_verge_below_and_two_distinct_lanes():
    words = [centred("SECTION", 200, 105), centred("HARDSTRIP", 155, 125)]
    words.extend([centred("Cycle/footpath", 150, 170), centred("3.50m", 150, 178)])
    words.extend([centred("Verge", 148, 187), centred("2.00m", 148, 195)])
    for index, x in [("1", 170), ("2", 198)]:
        words.extend(
            [centred("Lane", x - 3, 201), centred(index, x + 7.5, 201), centred("2.00m", x, 209)]
        )

    def path(items):
        return [q["value_mm"] for q in road_values(items) if q["label"] == "Cycle/Footpath width"]

    assert path(words) == ["3500"]
    assert not path(words[:-3])
    assert not path(words[:4] + words[6:])
    assert not path([replace(w, text="1") if w.text == "2" else w for w in words])


@pytest.mark.parametrize("caption", ["Ghost island", "Diverge nose region", "Separation"])
def test_junction_width_needs_neighbouring_lanes_and_verge(caption):
    words = [centred(t, 90 + n * 46, 100) for n, t in enumerate(("CROSS", "SECTION", "HARDSTRIP"))]
    words.extend([centred("Verge", 88, 190), centred("4.0m", 88, 198)])
    words.extend(centred(w, 146, 190 - i * 8) for i, w in enumerate(reversed(caption.split())))
    words.append(centred("1.80m", 146, 198))
    for x in (118, 174):
        words.extend([centred("Lane", x, 190), centred("3.65m", x, 198)])

    def island(items, unit="m"):
        return [
            q["value_mm"]
            for q in road_values(items, unit)
            if q["label"] == caption.title() + " width"
        ]

    assert island(words) == ["1800"]
    assert not island(words[:-2])
    assert not island(words[1:])
    assert not island(words, "mm")
    assert not island(words[:3] + words[5:])
    assert not island(words + [centred("MIN", 146, 207)])
    assert not island(words + [centred("2.05m", 146, 198)])


def test_existing_road_section_keeps_work_reference_and_needs_numbered_lanes():
    words = [centred("CROSS", 82, 120), centred("SECTION", 145, 120)]
    words.extend([centred("Verge", 89, 201), centred("5m", 89, 209)])
    for index, x in [("1", 122), ("2", 252)]:
        words.extend(
            [centred("Lane", x - 3, 201), centred(index, x + 7.5, 201), centred("3.65m", x, 209)]
        )
    words.extend([centred("Existing", 181, 193), centred("A82", 200.5, 193)])
    words.extend([centred("(Work", 174, 201), centred("No.", 189, 201), centred("3A)", 201, 201)])
    words.append(centred("24.90m", 188, 209))

    def road(items):
        return [q["label"] for q in road_values(items) if q["value_mm"] == "24900"]

    assert road(words) == ["Existing A82 (Work No. 3A) width"]
    assert not road(words[:5] + words[8:])
    assert not road([w for w in words if w.text != "3A)"])
    assert not road([w for w in words if w.text != "Existing"])


def test_joined_role_requires_all_headings_dashes_and_two_consistent_votes(monkeypatch):
    table = [
        centred(t, x, 937, 5)
        for t, x in zip(
            "Location | Type | Role | Number".split(),
            (877, 916, 924, 933, 942, 950, 966),
            strict=True,
        )
    ]
    table.extend(
        [
            centred("R05", 877, 927, 9),
            centred("-DR-AC-", 933, 927, 10),
            centred("402190", 966, 927, 8),
        ]
    )
    table.extend(
        centred(t, x, 902, 5)
        for x, t in enumerate(("Volume", "Originator", "Revision", "Suitability"), 834)
    )
    assert sheet_reference._joined_role(table)
    for i in range(10):
        assert not sheet_reference._joined_role(table[:i] + table[i + 1 :])
    assert not sheet_reference._joined_role(table + [centred("X", 948, 927)])
    assert not sheet_reference._joined_role(
        [replace(w, text="-DRAC-") if w.text == "-DR-AC-" else w for w in table]
    )
    calls = []

    def spacing(chars, aspect, *, spacing):
        calls.append(spacing)
        return table

    monkeypatch.setattr(title_block, "words_from_glyphs", spacing)
    monkeypatch.setattr(sheet_reference, "issue_fields", lambda *_: None)
    values = [
        hit(
            "drawing_id",
            table[9],
            "Drawing number (components)",
            "layout",
            value="ABC-XYZ-R05-DR-AC-402190",
        ),
        hit("revision", table[7], "Revision", "layout", value="P01"),
    ]

    def query(*results):
        it = iter(results)
        monkeypatch.setattr(title_block, "recognise", lambda *_: next(it))
        calls.clear()
        return sheet_reference.component_pair([], 1)

    assert query([], values, values) == values
    assert calls == [0.16, 0.12, 0.08]
    assert not query(values[:1])
    assert not query([], values, [values[0], {**values[1], "value": "P02"}])
    assert not query([], [], values)


def test_minimum_at_end_of_mixed_stream_excludes_every_other_nearby_character(monkeypatch):
    import pypdfium2 as pdf

    class Text:
        def __init__(self, header, last):
            self.raw = "X " + header + " " + last
            self.boxes = [(0, 0, 2, 6), None]
            for label, y in ((header, 720), (last, 712)):
                self.boxes.extend((240 + i * 3, y, 243 + i * 3, y + 6) for i in range(len(label)))
                self.boxes.append(None)

        def get_charbox(self, i, loose):
            return self.boxes[i]

    monkeypatch.setattr(pdf.raw, "FPDFText_GetTextObject", lambda page, i: i + 1)
    monkeypatch.setattr(pdf.raw, "FPDFTextObj_GetTextRenderMode", lambda j: 3 if j == 1 else 0)
    monkeypatch.setattr(pdf.raw, "FPDFText_GetCharAngle", lambda page, i: 0)

    text = Text("River Road Overbridge", "Minimum Headroom Clearance = 6.45m")

    def read(page, hidden=None):
        return recognition._isolated_minimum(
            page, page.raw, hidden or {0}, (0, 0, 1000, 1000), 0, 1
        )

    printed = read(text)
    assert "".join(w.text for w in printed).endswith("MinimumHeadroomClearance=6.45m")
    assert not read(text, {0, len(text.raw) - 2})
    assert not read(Text("Not River Road Bridge", "Minimum Headroom = 6.45m"))
    assert not read(Text("River Road Bridge", "Minimum Headroom = 6.45m + 0.1m"))
    text.boxes[0] = (230, 712, 233, 718)
    assert not read(text)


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
