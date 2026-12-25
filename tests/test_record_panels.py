"""Original, offline controls for issue context and small engineering details."""

from dataclasses import replace

import pytest
from PIL import Image, ImageDraw

from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance.title_block import (
    Word,
    centred_serial,
    competing_issue,
    contractor_disclaimer,
    proposed_title,
    recognise,
    status_hits,
    status_warnings,
)


def row(text, x=100, y=700, h=8, confidence=96):
    result = []
    for part in text.split():
        width = 3 * len(part)
        result.append(Word(part, x, y, x + width, y + h, confidence))
        x += width + 2
    return result


def test_retains_whole_centred_serial_and_holds_a_fragment():
    labels = row("Drawing No.", 800, 900, 5) + row("Rev", 924, 900, 5)
    parts = row("QX32890 - DT - 014", 837, 910, 9)
    assert centred_serial(labels + parts).text == "QX32890-DT-014"
    assert not centred_serial(labels + parts[:-1])
    assert not centred_serial(labels + parts[:1] + parts[2:])
    assert not centred_serial(labels + [replace(parts[0], confidence=50), *parts[1:]])
    for method in ("ocr", "layout"):
        assert not any(h["key"] == "drawing_id" for h in recognise(labels + parts[:-1], method))
    [hit] = recognise(labels + parts, "layout")
    assert hit["value"] == "QX32890-DT-014" and hit["bbox"][2] == parts[-1].right


def test_history_footer_with_border_numbers_is_not_a_revision():
    words = row("Drawing No.", 780, 922, 6) + row("QT-8045", 781, 933, 7)
    words += row("Rev Date Purpose Drawn Checked Approved", 542, 922, 6)
    words += row("10", 548, 934, 6) + row("11", 581, 934, 6)
    assert not [h for h in recognise(words, "ocr") if h["key"] == "revision"]


@pytest.mark.parametrize("letter", ["Q", "©"])
def test_full_id_may_start_with_a_detached_letter(letter):
    words = row("Drawing No.", 780, 922, 6) + row(letter + " 4721/07/06A", 780, 935, 8)
    assert not [h for h in recognise(words, "ocr") if h["value"] == "4721/07/06A"]


def test_status_revision_date_layout_has_independent_issue():
    ws = row("Status", 821, 860, 4) + row("Revision", 930, 860, 4)
    ws += row("Date", 931, 878, 4) + row("Drawing number", 819, 934, 5)
    assert rec._issue_cell(ws + row("P02", 933, 869, 4))["value"] == "P02"
    assert not rec._issue_cell(ws + row("202", 933, 869, 4))
    assert not rec._issue_cell(ws + row("P02", 933, 869, 4, 67))
    assert not rec._issue_cell([w for w in ws if w.token != "DATE"] + row("P02", 933, 869, 4))


@pytest.mark.parametrize("val", ["201", "806"])
def test_ocr_pass_cannot_restore_an_unverified_numeric_revision(monkeypatch, val):
    im = Image.new("L", (300, 230), "white")
    reader = rec.Reader()
    monkeypatch.setattr(reader, "engine", lambda: object())
    monkeypatch.setattr(
        rec,
        "scan",
        lambda *_: (
            [{"key": "revision", "method": "ocr", "value": val, "bbox": [910, 860, 920, 868]}],
            [],
        ),
    )
    monkeypatch.setattr(rec, "_dimensions", lambda *_: [])
    result = reader.examine(im, allow_ocr=True, show=False)
    assert not result["hits"] and "check_ocr_revision" in result["issues"]


def test_unmarked_checkbox_despite_low_confidence_in_neighbour():
    cells = row("O", 810, 875, 9, 51) + row("CONSTRUCTION", 819, 875, 9, 48)
    cells += row("©", 902, 875, 9, 54) + row("AS CONSTRUCTED", 909, 875, 9)
    assert "check_status_options" in status_warnings(cells)
    assert not status_hits(cells, [], "ocr")


def test_double_checked_lower_left_mark_needs_rules_and_clear_context(monkeypatch):
    img = Image.new("L", (1300, 900), "white")
    ws = row("AS BUILT", 193, 909, 12)
    bounds = (0, 820, 560, 1000)
    assert not rec._boxed_marks(img, bounds, ws)
    for y in (899, 926):
        py = round((y - 820) * 5)
        ImageDraw.Draw(img).line((50, py, 1170, py), fill=0, width=2)
    assert rec._boxed_marks(img, bounds, ws)[0]["source_text"] == "AS BUILT"
    for other in (
        row("NOT", 181, 909, 12),
        row("REQUIRED", 196, 924, 8),
        row("TENDER", 194, 891, 10),
    ):
        assert not rec._boxed_marks(img, bounds, ws + other)
    monkeypatch.setattr(rec, "region", lambda *_: img)
    monkeypatch.setattr(rec, "tess_words", lambda *_: ws)
    monkeypatch.setattr(
        rec,
        "_boxed_marks",
        lambda im, rect, words: [
            {
                "bbox": [193, 909, 222, 921] if rect == bounds else [193, 890, 222, 902],
                "key": "document_type",
                "value": "as-built",
            }
        ],
    )
    hits = []
    rec._left_stamp(img, None, [], hits, [])
    assert not hits


def test_upper_corner_mark_is_boxed_and_repeated_with_context(monkeypatch):
    im = Image.new("L", (1000, 1000), "white")
    ws = row("AS BUILT", 880, 60, 18)

    def marks(other, flags=()):
        hits = []
        scans = iter([ws, other])
        monkeypatch.setattr(rec, "tess_words", lambda *_: next(scans))
        rec._upper_stamp(im, None, hits, list(flags))
        return hits

    assert not marks(ws)
    for y in (49, 88):
        ImageDraw.Draw(im).line((842, y, 946, y), fill=0, width=2)
    [hit] = marks(ws)
    assert hit["pass"] == "stamp" and hit["bbox"][:2] == [880, 60]
    assert not marks(ws, ["check_status_options"])
    assert not marks(ws + row("VOID", 870, 35, 8))
    assert not marks(row("AS BUILT", 880, 71, 18))
    assert not marks(row("AS BUILT", 880, 60, 18, 70))
    assert not marks([])


def test_parenthesised_record_requires_complete_existing_drawing_title():
    labels = row("Drawing Title", 810, 899, 4, None)
    title = row("Existing building (as-built) floor plans", 810, 906, 8, None)
    [mark] = status_hits(labels + title, [], "layout")
    assert mark["label"] == "As-built drawing title"
    assert mark["source_text"] == "(as-built)"
    assert not status_hits(title, [], "layout")
    assert not status_hits(labels + title, [], "ocr")
    assert not status_hits(labels + [replace(title[0], text="Proposed")] + title[1:], [], "layout")
    assert not status_hits(labels + title[2:3], [], "layout")


def test_short_serial_beside_revision_excludes_project_above():
    top = row("Project No.", 900, 902, 4, None) + row("64354", 927, 909, 8, None)
    heads = row("DRG. No.", 900, 920, 4, None) + row("Rev", 940, 920, 4, None)
    cells = row("253", 914, 926, 12, None) + row("B7", 942, 926, 12, None)
    data = {v["key"]: v["value"] for v in recognise(top + heads + cells, "layout")}
    assert data == {"drawing_id": "253", "revision": "B7"}
    assert not any(v["key"] == "drawing_id" for v in recognise(top + heads + cells[:1], "layout"))


def test_contractor_sentence_needs_its_verification_clause_and_a_separate_record_mark():
    text = row("THIS DRAWING HAS BEEN", 36, 681)
    text += row("PRODUCED FROM AS-BUILT INFORMATION", 36, 692)
    text += row("RECEIVED FROM THE AREA 8 CONTRACTOR", 36, 703)
    text += row("AND HAS NOT BEEN INDEPENDENTLY VERIFIED", 36, 714)
    assert not status_hits(text, [], "ocr")
    note = contractor_disclaimer(text)
    assert note["basis"] == "contractor_verification_disclaimer"
    assert note["bbox"][0] == 36 and "NOT BEEN" in note["raw"]
    assert not contractor_disclaimer(text[:-1])
    assert not contractor_disclaimer([w for w in text if w.token != "NOT"])
    assert not contractor_disclaimer(
        [replace(w, confidence=42) if w.token == "NOT" else w for w in text]
    )


def test_qualified_heading_does_not_hide_proposed_title_or_conflicting_issue():
    words = row("AS BUILT DRAWING", 834, 601, 7)
    words += row("THIS DRAWING IS THE FINAL", 822, 611, 7)
    words += row("CONSTRUCTION ISSUE AND DOES", 820, 619, 7)
    words += row("NOT PURPORT TO BE A SURVEY OF", 820, 627, 7)
    words += row("THE WORKS AS CONSTRUCTED", 822, 635, 7)
    words += row("Drawing", 820, 730, 5) + row("Proposed Road", 835, 745)
    words += row("Status", 820, 843, 5) + row("Final Construction", 835, 854)
    [mark] = status_hits(words, [], "layout")
    assert mark["record_note"]["basis"] == "survey_disclaimer"
    assert competing_issue(words, "layout")["raw"] == "Final Construction"
    assert proposed_title(words)


@pytest.mark.parametrize(
    "description",
    ["12mm thick repair plate", "25.4mm thick bearing plate", "12.7mm thick buckle plate"],
)
def test_plate_size_needs_an_explicit_unit_and_object(description):
    [value] = dim.labelled(row(description), "layout")
    assert value["kind"] == "thickness" and value["review_required"]
    assert "Plate detail" in value["context"]
    assert not list(dim.labelled(row("Minimum " + description), "layout"))
    assert not list(dim.labelled(row(description.replace("mm", "")), "layout"))
    before, after = description.split(" thick ")
    [split] = dim.labelled(row(before + " thick") + row(after, y=711), "layout")
    assert split["value_mm"] == value["value_mm"]


def test_asphalt_specification_preserves_kind_without_reading_the_mix_code():
    words = row("60mm AC20 dense bin 40/60")
    [item] = dim.labelled(words, "layout")
    assert item["kind"] == "thickness" and item["value_mm"] == "60"
    assert item["context"].startswith("Layer specification")
    assert not list(dim.labelled(row("min 40mm AC 10 dense surf 100/150"), "layout"))
    assert not list(dim.labelled(row("100mm AC20"), "layout"))


def test_schedule_keeps_units_in_their_own_column():
    columns = [
        ("width", Word("WIDTH(MM)", 210, 128, 215, 162)),
        ("depth", Word("DEPTH(MM)", 245, 131, 250, 162)),
    ]
    figures = [Word("680", 207, 180, 218, 187), Word("530", 242, 180, 253, 187)]
    results = list(dim.schedule_row(figures, columns))
    assert [r["value_mm"] for r in results] == ["680", "530"]
    assert all(
        r["unit_note"]["bbox"] == r["label_bbox"] and r["unit_basis"] == "table_heading"
        for r in results
    )
    assert not list(dim.schedule_row(figures, columns[:1]))
    assert not list(dim.schedule_row(figures + row("min", 196, 179), columns))


def test_dimensions_block_cannot_lend_units_to_another_table():
    labels = row("Dimensions (mm)", 120, 610, 10)
    rows = row("Width: 1050", 100, 636, 10) + row("Height: 920", 100, 654, 10)
    assert [v["value_mm"] for v in dim.labelled(labels + rows, "ocr")] == ["1050", "920"]
    assert not list(dim.labelled(rows, "ocr"))
    assert not list(dim.labelled(labels + row("Other details", 101, 623) + rows, "ocr"))
    assert not list(dim.labelled(labels + rows[:2], "ocr"))
