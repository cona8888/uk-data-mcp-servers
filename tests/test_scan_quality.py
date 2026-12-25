"""Bounded enhancement and independent evidence for old paper drawings."""

import random
from dataclasses import replace

import pytest
from PIL import Image, ImageDraw
from test_dimensions import line
from test_record_panels import row
from test_scan_insets import page

from uk_data_mcp.assurance import _pdf_worker as worker
from uk_data_mcp.assurance import issue_cells as issues
from uk_data_mcp.assurance import printed_codes as codes
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance import stamp_cells as sc
from uk_data_mcp.assurance.title_block import Word, anchors, hit, recognise, status_hits


def test_dark_edge_cannot_hide_faded_cells_or_erase_later_annotations():
    image = Image.new("L", (1400, 1000), 255)
    ink = ImageDraw.Draw(image)
    ink.rectangle((0, 0, 1399, 999), outline=0, width=10)
    ink.rectangle((1010, 740, 1310, 971), outline=247, width=4)
    ink.line((1011, 840, 1309, 840), fill=247, width=4)
    ink.line((1120, 765, 1220, 811), fill=9, width=2)
    raw = image.tobytes()
    working, _, corrected = rec._prepare_scan(image)
    assert corrected and image.tobytes() == raw
    assert working.crop((1040, 835, 1070, 845)).getextrema()[0] < 110
    assert working.crop((1110, 755, 1230, 825)).getextrema()[0] < 30
    assert working.getpixel((1050, 770)) > 230


def test_only_distributed_isolated_dust_is_removed():
    image = Image.new("L", (1200, 1000), 251)
    ink = ImageDraw.Draw(image)
    rng = random.Random(813)
    for _ in range(3000):
        ink.point((rng.randrange(1200), rng.randrange(1000)), fill=3)
    # A decimal point near two pale digits and a dark pen stroke.
    ink.rectangle((580, 474, 627, 527), fill=251)
    ink.line((600, 489, 600, 506), fill=244, width=3)
    ink.line((609, 489, 609, 506), fill=244, width=3)
    ink.point((604, 506), fill=2)
    ink.line((584, 521, 620, 521), fill=12, width=2)
    clean = rec._isolated_dust(image)
    assert clean is not image and clean.getpixel((604, 506)) == 2
    assert clean.getpixel((600, 521)) == 12
    assert clean.histogram()[3] < image.histogram()[3] * 0.25
    sparse = Image.new("L", image.size, 248)
    sparse.putpixel((604, 506), 2)
    assert rec._isolated_dust(sparse) is sparse


def test_contiguous_strips_only_and_no_bypass_for_overlaps():
    strips = [((0, y, 1000, y + 8), (1220, 10)) for y in range(0, 1000, 8)]
    assert worker._large_image(page(list(reversed(strips)))) == (True, True, None)
    for bad in (
        strips[:99] + strips[100:],
        strips + [strips[0]],
        strips[:-1] + [((0, 992, 1000, 1000), (1111, 10))],
        [((0, y, 1000, y + 8), (5800, 40)) for y in range(0, 1000, 8)],
        [((0, y, 1000, y + 5), (1550, 10)) for y in range(0, 1000, 5)],
    ):
        with pytest.raises(worker.RasterLimit):
            worker._large_image(page(bad))


def test_title_phrase_requires_its_heading_and_history_only_stays_a_hint():
    name = line("Drawing:", x=720, y=699, height=7) + line("Ground Floor as Built", x=720, y=709)
    assert [v["label"] for v in status_hits(name, [], "layout")] == ["As-built drawing title"]
    assert not status_hits(name[1:], [], "layout")
    assert not status_hits(name + line("PROPOSED", x=680, y=709), [], "layout")
    log = line("Z02 07/03/19 Issued As Built", x=740, y=747, height=6) + line(
        "Rev Date", x=740, y=760, height=5
    )
    assert issues.history_hint(log)["review_required"]
    assert not status_hits(log, [], "layout")
    assert not issues.history_hint(log[1:])


def test_handover_mark_requires_whole_caption_and_preserves_warning():
    heading = row("AS BUILT ISSUE", 860, 650, 8)
    complete = heading + row("FOR INCLUSION IN H&S FILE", 844, 661, 8)
    [h] = status_hits(complete, [], "layout")
    assert h["label"] == "As-built handover mark"
    assert not status_hits(heading, [], "layout")
    assert not status_hits(complete + row("NOT", 847, 650, 8), [], "layout")
    disclosure = (
        row("CANNOT GUARANTEE THAT THIS", 810, 607, 5)
        + row("DRAWING IS AN EXACT REPRESENTATION", 810, 614, 5)
        + row("OF WHAT HAS BEEN BUILT", 810, 621, 5)
    )
    result = issues.qualification(disclosure)
    assert result["basis"] == "representation_disclaimer" and "CANNOT" in result["raw"]
    assert not issues.qualification(disclosure[1:])
    assert not status_hits(disclosure, [], "layout")


def test_revision_key_never_selects_a_status_by_itself():
    mark = Word("AS-BUILT", 799, 872, 844, 884)
    evidence = (
        row("Status:", 730, 872, 5)
        + row("Revision:", 916, 920, 5)
        + row("AB3", 916, 926, 10)
        + row("AB# = As Built", 914, 945, 5)
        + row("AB3 14/06/21 As-Built Issue", 742, 745, 6)
    )
    assert issues.current_status(evidence + [mark], mark)
    assert not issues.current_status(evidence[:-1] + [mark], mark)
    assert not issues.current_status(evidence + [mark] + row("☐", 785, 872, 7), mark)
    assert not issues.current_status(
        [replace(w, text="C3") if w.text == "AB3" and w.cy > 900 else w for w in evidence] + [mark],
        mark,
    )
    assert not issues.current_status(evidence + [mark] + row("AB4", 921, 928, 10), mark)
    assert not rec._safe_stamps(
        [hit("document_type", mark, "option", "layout", value="as-built")], ["check_status_options"]
    )


def test_suitability_needs_visible_words_and_whole_header():
    header = row("Suitability & Description", 866, 880, 5)
    value = row("A6 - As Built", 876, 887, 7)
    [h] = status_hits(header + value, anchors(header)[2], "layout")
    assert h["value"] == "as-built" and h["label"] == "As-built suitability description"
    assert not status_hits(header + value[:1], anchors(header)[2], "layout")
    assert not status_hits(value, [], "layout")
    assert not status_hits(
        header + value + row("REQUIRED", 925, 887, 7), anchors(header)[2], "layout"
    )


def test_partial_slash_numbers_do_not_survive_a_broken_seam():
    words = row("DRG. No. EX72 /331/657", 763, 905, 8)
    assert codes.suspect(words)
    assert codes.fragment(hit("drawing_id", words[2], "Drawing number", "ocr"), words)
    assert codes._parts(words)[1].text == "EX72/331/657"
    words[-1] = replace(words[-1], text="{331/657")
    assert codes.fragment(hit("drawing_id", words[2], "Drawing number", "ocr"), words)
    assert not codes._parts(words)
    other = row("Drawing No. 38641/ PW2 /J16", 758, 927, 8)
    assert codes.fragment(hit("drawing_id", other[3], "Drawing number", "ocr"), other)
    assert codes._parts(other)[1].text == "38641/PW2/J16"
    assert not codes._parts(row("Drawing No. 10/03/2019", 758, 927, 8))


def test_repeated_code_required_for_a_missing_pdf_separator():
    prefix = "G21-JTN-ZZ-XX-DR-S"
    head = line("Drawing Number", x=760, y=910, height=6) + line("Revision", x=942, y=910, height=6)
    detached = line(prefix + " 0237", x=761, y=917)
    subject = head + detached + line("B2", x=946, y=917)

    def values(words):
        return [h["value"] for h in recognise(words, "layout") if h["key"] == "drawing_id"]

    assert not values(subject)
    assert not values(subject + line(prefix + "-0123", x=720, y=620))
    assert values(subject + line(prefix + "-0237", x=720, y=620)) == [prefix + "-0237"]


def test_complete_caption_in_rotated_title_required():
    group = row("Scale Drawn", 48, 836, 5) + row("Date", 55, 860, 6) + row("Reference", 64, 915, 6)
    name = row("As Constructed Detail", 75, 890, 7)
    assert sc.rotated_title(group + name).text == "As Constructed Detail"
    assert not sc.rotated_title(group + name + row("NO", 69, 881, 6))
    assert not sc.rotated_title(group + name + row("PROPOSED", 70, 878, 7))
    assert not sc.rotated_title(name)


def test_physical_void_under_percentage_preserves_standalone_cancellation():
    from uk_data_mcp.assurance.title_block import status_warnings

    note = row("(Assumed 25% Void)", x=650, y=490)
    assert "check_void" not in status_warnings(note)
    assert "check_void" in status_warnings(note + row("VOID", x=810, y=712, h=14))


def test_history_label_does_not_supply_revisions():
    heads = row("Drawing No:", 820, 825, 6) + row("REV:", 936, 825, 6)
    value = row("TP10-04-A-0021", 820, 834, 9) + row("B3", 938, 834, 9)
    key = row("Revision Referencing", 820, 852, 6) + row(
        "P = Preliminary A = Approval", 820, 863, 6
    )
    result = recognise(heads + value + key, "layout")
    assert [v["value"] for v in result if v["key"] == "revision"] == ["B3"]


def test_cell_needs_agreement_on_words_and_position(monkeypatch):
    patch = Image.new("L", (380, 50), 255)
    monkeypatch.setattr(rec, "region", lambda *a: patch)
    box = (780, 734, 900, 755)

    def read(first, second):
        answers = iter([first, second])
        monkeypatch.setattr(rec, "tess_words", lambda *a: next(answers))
        return rec._confirm_cell(None, None, box)

    good = row("AS BUILT", 819, 737, 12)
    assert read(good, good)["value"] == "as-built"
    assert not read(good, row("AS BULT", 819, 737, 12))
    assert not read(good, row("AS BUILT", 829, 737, 12))
    assert not read(good, row("NOT AS BUILT", 806, 737, 12))
    assert not read(good, row("AS BUILT", 819, 737, 12, 74))
