"""Synthetic bridge and drainage drawings. No archive images or identifiers required."""

from dataclasses import replace

from PIL import Image
from test_bridge_scans import fail, metric, row

from uk_data_mcp.assurance import article_sections as article
from uk_data_mcp.assurance import (
    bridge_labels,
    issue_panel,
    ruled_scans,
    scan_callouts,
    scheme_panel,
    section_axes,
)
from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import grid_spacing as grid
from uk_data_mcp.assurance import paired_elevation as elev
from uk_data_mcp.assurance import pipe_sections as pipes
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance import report_figures as figures
from uk_data_mcp.assurance import ruled_folio as folio
from uk_data_mcp.assurance.title_block import Word, bbox


def w(text, x, y, q=96, h=6):
    return Word(text, x - len(text), y - h / 2, x + len(text), y + h / 2, q)


def test_no_inference_across_scanned_folio_cells(monkeypatch):
    cell = Image.new("L", (300, 66), 255)

    def run(heading, full, suffix, prefix):
        reads = iter([heading, full, suffix, prefix])
        monkeypatch.setattr(folio, "_read", lambda *a, **kw: iter(next(reads)))
        return folio._serial(cell, None, 55, 128)

    header = [("NO", 88), ("N°", 64)]
    full = [("BR4/8", 62), ("B.R.4/8", 73)]
    suffix = [("4/8", 84), ("4/8", 65)]
    letters = [("BR", 90), ("BR", 71)]
    assert run(header, full, suffix, letters) == "BR4/8"
    assert not run(header[:1], full, suffix, letters)
    assert not run(header, [("BR4/8", 0)], suffix, letters)
    assert not run(header, [("BR4/8", 12), ("BR5/8", 12)], suffix, letters)
    assert not run(header, full, suffix + [("4/3", 82)], letters)
    assert not run(header, full + [("BR5/8", 80)], suffix, letters)
    assert not run(header, full, suffix, [("BA", 91), ("BA", 86)])
    assert not run(header, full, [("4/B", 83), ("4/B", 93)], letters)


def test_old_drawing_series_conflict_never_uses_most_frequent_alternative():
    assert folio._agree([("XX", 81)] * 3 + [("XY", 53)], r"[A-Z]{2}", 50) is None
    assert folio._agree([("XX", 89), ("XX", 57)], r"[A-Z]{2}", 50) == "XX"
    assert not folio._agree([("XX", 89)], r"[A-Z]{2}", 50)


def test_damage_screen_uses_real_text_and_page_geometry():
    bad = [w("%", 12, 14)] * 38 + [w("0", 22, 44)] * 22
    assert issue_panel.damaged(bad, bad, 0.7)
    assert not issue_panel.damaged(bad, bad, 1.3)
    assert not issue_panel.damaged(bad, bad + [w("DRAWING", 140, 260)], 0.7)
    assert not issue_panel.damaged(bad[30:], bad, 0.7)
    assert not issue_panel.damaged(bad, bad + [w("Bridge", 140, 260)] * 35, 0.7)


def stacked(code="Q2451-ABC-XX-ZZ-DR-T-17", rev="P02", job="Q2451"):
    words = [
        w("Job", 900, 933),
        w("Revision", 930, 933),
        w("Suitability", 965, 933),
        w(job, 901, 941),
        w(rev, 930, 941),
        w("D3", 963, 941),
        w("Drawing", 865, 969),
        w("No.", 876, 969),
        w(code, 921, 976),
    ]
    return issue_panel._row(words, ([912, 930, 947, 965, 983], 852, 988))


def test_stacked_suitability_is_never_the_revision():
    pair = stacked()
    assert pair and pair[2]
    assert not issue_panel._combine([pair])
    a, b = issue_panel._combine([pair, pair])
    assert a["key"] == "drawing_id" and a["value"].endswith("T-17")
    assert b["key"] == "revision" and b["value"] == "P02"
    assert a["review_required"] and b["review_required"]
    assert not issue_panel._combine([pair, pair, stacked(rev="P03")])
    assert not stacked(rev="D3")
    assert not stacked(rev="PO2")


def test_damaged_drawing_number_can_keep_the_independent_revision():
    for pair in (stacked(code="Q2451-ABC-XX-ZZ-DR-T~-17"), stacked(job="Z3533")):
        (revision,) = issue_panel._combine([pair, pair])
        assert revision["value"] == "P02"
    a = stacked()
    (revision,) = issue_panel._combine([a, a, stacked(code="Q2451-ABC-XX-ZZ-DR-T-19")])
    assert revision["key"] == "revision"


def test_keep_separators_and_reject_letter_digit_conflict():
    code = "123456-ABC/DEF/ZZ-DR/B/0056"
    h = row("Scheme Job DFT Drawing Revision 123456-ABC DEF B/0056|Rev.A0")
    headers = [h, h]
    reads = [("A0", 91), ("A0", 78)]
    assert scheme_panel._combine(headers, [code, code], reads) == (code, "A0")
    assert scheme_panel._combine(headers, [code, code], reads + [("AO", 74)]) == (code, None)
    assert not scheme_panel._combine(headers, [code, code.replace("B/", "B-")], reads)
    assert not scheme_panel._combine([h, h[6:]], [code, code], reads)


def test_square_and_skew_spans_have_separate_positions():
    placed = [
        w("23600", 365, 406),
        w("-", 378, 406),
        w("SQUARE", 391, 406),
        w("27050", 365, 418),
        w("-", 378, 418),
        w("SKEW", 391, 418),
    ]
    heading = row("Square elevation", 350, 447, h=6)
    values = list(elev._spans(placed + heading, 410, 422, 378, metric("ocr")))
    assert [item["label"] for item in values] == ["Square span", "Skew span"]
    assert [item["value_mm"] for item in values] == ["23600", "27050"]
    assert values[0]["bbox"] != values[1]["bbox"] and all(v["review_required"] for v in values)
    for bad in (
        placed,
        placed[:-1] + heading,
        placed + heading + [w("min", 401, 418)],
        placed[:3] + [w("21210", 365, 418)] + placed[4:] + heading,
    ):
        assert not list(elev._spans(bad, 410, 422, 378, metric("ocr")))


def test_paired_crops_reject_qualifiers_or_different_digits(monkeypatch):
    box = (115, 95, 401, 712)
    monkeypatch.setattr(rec, "region", lambda *a: Image.new("L", (125, 70)))
    first = [w("5060", 220, 214), w("Footway", 240, 218)]

    def read(views):
        crops = iter(views)
        monkeypatch.setattr(rec, "tess_words", lambda *a: next(crops))
        return list(elev._pairs(None, None, box, (3000, 4400)))

    assert read([first, first]) == first
    for qualifier in ("MIN", "VARIES", "±", "MAX", "NOMINAL"):
        assert read([first, first + [w(qualifier, 271, 214)]]) == []
    assert read([first, [w("5080", 220, 214), first[1]]]) == first[1:]


def test_clearance_stays_minimum_and_vertical_boxes_are_unturned():
    words = [
        Word("4480", 121, 132, 251, 176, 96),
        Word("MIN.", 278, 132, 408, 176, 96),
        Word("1930", 438, 614, 568, 658, 96),
        Word("STEEL", 348, 728, 478, 772, 96),
        Word("BEAM", 518, 728, 648, 772, 96),
    ]
    readings = list(elev._vertical(words, (180, 215, 265, 312), metric("ocr")))
    assert [v["kind"] for v in readings] == ["clearance", "depth"]
    assert readings[0]["label"] == "Minimum clearance"
    assert readings[1]["value_mm"] == "1930"
    for v in readings:
        assert v["rotate_ccw"] == 270
        x, t, r, b = v["bbox"]
        assert 180 <= x < r <= 265 and 215 <= t < b <= 312
    assert not list(elev._vertical(words[1:], (180, 215, 265, 312), metric("ocr")))


def test_grid_support_needs_every_tick_and_circle():
    ticks = [(100, 244), (150, 244), (200, 244), (250, 244)]
    circles = [(x, 225) for x, _ in ticks]
    rules = [(x, y, z, u) for (x, y), (z, u) in zip(ticks, ticks[1:])]
    assert len(list(grid._chains(rules, ticks, circles))) == 1
    for lines, pts, bad in (
        (rules[:-1], ticks, circles),
        (rules, ticks[1:], circles),
        (rules, ticks, circles[1:]),
        (rules, ticks, circles + [(150, 227)]),
        (rules + rules[1:2], ticks, circles),
        (rules, ticks, [(x, 260) for x, _ in circles]),
    ):
        assert not list(grid._chains(lines, pts, bad))


def test_grid_transcribes_printed_figure_and_never_fills_missing_bay(monkeypatch):
    def read(text, alt):
        crops = iter([text, alt])
        monkeypatch.setattr(grid, "_read", lambda *a: next(crops))
        return grid._figure(None, None, (110, 244, 110, 225), (166, 244, 166, 225), metric("ocr"))

    a = w("1480", 138, 240)
    matched = read([a], [a])
    assert matched["value_mm"] == "1480"
    assert matched["line_bbox"] == [110, 244, 166, 244]
    assert matched["kind"] == "spacing" and matched["unit_note"] == metric("ocr")
    for bad in (
        [],
        [replace(a, text="1490")],
        [replace(a, confidence=65)],
        [a, w("approx", 151, 240)],
        [replace(a, text="1:480")],
    ):
        assert not read([a], bad)


def test_unit_note_for_broken_text_requires_both_crops(monkeypatch):
    words = row("General Scale Figured Levels") + row(
        "All dimensions are in millimetres.", 100, 230
    )
    monkeypatch.setattr(rec, "region", lambda *a: None)
    monkeypatch.setattr(rec, "tess_words", lambda *a: words)
    assert grid._note(None, None)["unit"] == "mm"
    reads = iter([words, row("All levels are in metres.")])
    monkeypatch.setattr(rec, "tess_words", lambda *a: next(reads))
    assert grid._note(None, None) is None


def test_pipe_diameter_keeps_role_count_and_units():
    new = row("2 No. 525mm DIA. NEW PIPE", y=200)
    existing = row("EXISTING 750mm DIA. PIPE CULVERT", y=304)
    kept = row("TO BE RETAINED", y=313)
    raw = [new, existing, kept]
    items = list(
        pipes.diameters(raw, new + existing + kept, dim._candidate, bridge_labels._open_area)
    )
    assert [(v["label"], v["value_mm"]) for v in items] == [
        ("New pipe diameter", "525"),
        ("Existing pipe diameter", "750"),
    ]
    assert "Quantity 2" in items[0]["context"]
    assert all(v["label_bbox"] and v["unit_basis"] == "value" for v in items)
    for phrase in [
        "2 No. 550 DIA NEW PIPE",
        "2 No. 500mm DIA. EXISTING PIPE",
        "2 No. 300mm DIA. NEW",
        "2 No. 200mm DIA. NEW PIPE TYP",
        "MIN 200mm DIA. NEW PIPE",
    ]:
        partial = row(phrase)
        assert not list(
            pipes.diameters([partial], partial, dim._candidate, bridge_labels._open_area)
        )


def test_split_culvert_length_needs_printed_total_and_same_endpoints():
    plan = [w("Plan", 130, 200), w("on", 150, 200), w("culvert", 170, 200)]
    caption = [w("SECTION", 138, 310), w("H-H", 166, 310)]
    total = [w("TOTAL", 144, 282), w("LENGTH", 155, 282)]

    def read(n, split):
        parts = [
            {
                "kind": "unassigned",
                "line_bbox": [left, 265, r, 265],
                "method": "layout",
                "unit_basis": "sheet_note",
                "unit_note": metric(),
                "raw": v,
                "bbox": [left, 259, left + 8, 263],
            }
            for left, r, v in [(95, 148, "1000"), (split, 205, "1210")]
        ]
        rows = [plan, caption, total]
        if n:
            rows.append([w(n, 150, 274)])
        pipes.printed_totals(rows, sum(rows, []), parts, bridge_labels._open_area, dim._candidate)
        return parts[2:]

    (item,) = read("2210", 148)
    assert item["kind"] == "length" and item["label_bbox"]
    assert item["raw"] == "2210"
    assert not read(None, 148)
    assert not read("2200", 148)
    assert not read("2210", 155)


def test_minimum_slab_depth_remains_qualified():
    for caption in ("100 MIN. SURFACING", "260 MIN R.C. DECK SLAB"):
        band = row(caption)
        (item,) = section_axes.minima([band], band, dim._candidate, metric())
        assert item["label"].startswith("Minimum")
        assert item["kind"] == "thickness" and item["label_bbox"]
        assert not list(section_axes.minima([band], band + [w("MAX", 96, 203)], fail, metric()))


def test_span_chain_needs_support_letters_and_a_complete_elevation():
    labels = [w(letter, x, 90, None, 8) for x, letter in zip((100, 150, 200, 250), "ABCD")]
    numbers = [w(str(v), x, 96, None, 5) for x, v in zip((125, 175, 225), (7500, 12600, 11200))]
    cap = [w("EAST", 160, 210, None, 8), w("ELEVATION", 184, 210, None, 8)]

    def kinds(words):
        items = [
            {
                "kind": "unassigned",
                "raw": v.text,
                "line_bbox": [x, 100, x + 50, 100],
                "bbox": bbox(v),
            }
            for v, x in zip(numbers, (100, 150, 200))
        ]
        section_axes.qualify([cap], numbers + words, items, bridge_labels._open_area)
        return [v["kind"] for v in items]

    assert kinds(labels) == ["span"] * 3
    assert kinds(labels[:-1]) == ["unassigned"] * 3
    assert kinds(labels + [w("D", 100, 90)]) == ["unassigned"] * 3


def test_counted_spans_need_local_caption_and_matching_digits():
    title = row("Fig. 9 Two concrete spans on piers")
    n, caption = article._span_caption(title)
    assert n == 2
    a = [w("12600", 140, 291), w("mm", 149, 291), w("12600", 208, 291), w("mm", 217, 291)]
    readings = list(article._spans(a, a, n, caption))
    assert len(readings) == 2
    assert readings[0]["bbox"] != readings[1]["bbox"]
    assert all(
        v["kind"] == "span" and v["value_mm"] == "12600" and v["unit_basis"] == "value"
        for v in readings
    )
    for alt in [a[:2], a[1:], a + [w("VARIES", 166, 281)], [w("12609", 140, 291), *a[1:]]]:
        assert not list(article._spans(a, alt, n, caption))
    assert not list(article._spans(a, a, 3, caption))
    assert not article._span_caption(row("Fig. 5 Two concrete piers on piles"))


def test_plate_requires_visible_figure_and_rejects_ranges():
    words = row("Figures from earlier and later bridge surveys near a second bridge")
    words.extend(row("Fig. 3 CROSS-SECTIONS OF BRIDGE DECKS", 300, 754))
    assert article.plate_caption(words)
    assert not article.plate_caption(words[:-1])
    valid = w("14.2m", 500, 163)
    assert article._row_word([valid], 173) == valid
    for other in [w("~", 485, 163), w("VARIES", 474, 163), w("to", 515, 163)]:
        assert not article._row_word([valid, other], 173)
    assert not article._row_word([w("14,2m", 500, 163)], 173)
    assert not article._row_word([w("14.2", 500, 163)], 173)


def test_reverse_caption_unit_cannot_come_from_another_illustration(monkeypatch):
    section = row("Fig. 7 Cross-section of roadway (all dimensions in mm)")
    elevation = row("Fig. 6 Elevation (all dimensions in mm)")
    assert figures._caption(section) and figures._caption(elevation)
    assert not figures._caption(row("All dimensions in mm"))
    assert not figures._caption(row("Fig. 7 Elevation (all dimensions in ft)"))
    monkeypatch.setattr(rec, "region", lambda *a: Image.new("L", (150, 100), 128))
    for other in [elevation, [], section[:-1], section]:
        cases = iter([section, other])
        monkeypatch.setattr(rec, "tess_words", lambda *a: next(cases))
        result = figures._local_note(None, None, (0, 0, 900, 100))
        if other == section:
            assert result[1]["scope"] == "figure" and result[1]["unit"] == "mm"
        else:
            assert not result


def test_scattered_callouts_and_duplicates_do_not_create_a_width_chain():
    header = w("Cross-section", 300, 390)
    set1 = [w(v, 140 + 40 * i, 302) for i, v in enumerate(("1100", "2100", "1100"))]
    out = list(figures._chain(set1, set1, header, metric("ocr")))
    assert [q["value_mm"] for q in out] == ["1100", "2100", "1100"]
    assert len({tuple(q["bbox"]) for q in out}) == 3
    for variant in [set1[1:], set1 + [set1[1]], set1[:2] + [replace(set1[2], text="1109")]]:
        assert not list(figures._chain(set1, variant, header, metric("ocr")))
    spaced = [w("12", 212, 300), w("360", 219, 300)]
    (fig,) = figures._figures(spaced)
    assert fig.token == "12360"
    assert not list(figures._figures([w("12", 171, 300), spaced[1]]))


def test_bars_preserve_approximate_extent_and_spacing_context():
    words = row("Extent of grouting (approx. 29m)", 200, 586)
    words += row("20 mm diameter stitching bars", 110, 624)
    words += row("at 1.2m centres", 110, 644)
    result = list(figures._bars(words))
    assert {t[0] for t in result} == {"length", "diameter", "spacing"}
    assert next(t[1] for t in result if t[0] == "length").startswith("Approximate")
    assert not list(figures._bars(row("at 1.2m centres")))
    assert not list(figures._bars(row("20 mm diameter duct")))


def test_disagreeing_faded_digits_create_a_review_pointer_only(monkeypatch):
    box = (32, 44, 58, 54)
    panel = ruled_scans.Panel(Image.new("L", (100, 100), 255), rec.PAGE, None)

    def trial(a, b):
        vals = iter([a, a, b, b, b, b])
        monkeypatch.setattr(scan_callouts, "_read", lambda *args: [w(next(vals), 125, 320)])
        return scan_callouts._damaged(panel, box)

    assert not trial("2870", "2870")
    assert not trial("2870", "2675")
    bad = trial("2870", "2878")
    assert bad["review_required"] and "value_mm" not in bad
    assert (bad["wide_read"], bad["isolated_read"]) == ("2870", "2878")


def test_image_only_and_text_budget_do_not_load_ocr_for_empty_inputs(monkeypatch):
    monkeypatch.setattr(rec.Reader, "engine", fail)
    with Image.new("L", (200, 200), 255) as page:
        result = rec.Reader().examine(page, allow_ocr=False, show=False, text_only=True)
    assert not result["dimensions"] and not result["hits"]
