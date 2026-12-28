"""Synthetic cases for ticked dimensions on turned survey figures."""

from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from scripts import check_archive_marks as bench
from uk_data_mcp import _survey_figures as survey
from uk_data_mcp.assurance.title_block import Word


def test_note_requires_two_matching_unqualified_references(monkeypatch):
    def line(phrase):
        return [
            Word(t, 840 + i * 53, 687, 878 + i * 53, 698, 92) for i, t in enumerate(phrase.split())
        ]

    note = "Not to Scale. Dimensions in (mm)"
    for other in (
        note,
        note.replace("(mm)", "(m)"),
        "Except: " + note,
        "Only for layouts. " + note,
        note + " except where noted",
        "Scale. Dimensions in (mm)",
    ):
        answers = iter([line(note), line(other)])
        monkeypatch.setattr(survey.ocr, "tess_words", lambda *_: next(answers))
        with Image.new("L", (1200, 830), 255) as img:
            reply = survey._note(img, object())
        assert bool(reply) == (other == note)


@pytest.mark.parametrize("flip", [True, False])
def test_sheet_coordinates_follow_the_image_turn(flip):
    area = (100, 120, 900, 920)
    rect = (120, 80, 240, 200)
    with Image.new("L", (1200, 800), 255) as view:
        found = survey._map(area, view, rect, 90 if flip else 270)
    assert found == ([700, 200, 820, 280] if flip else [180, 760, 300, 840])


def test_diagonal_alone_does_not_supply_a_length():
    with Image.new("L", (480, 240), 255) as im:
        draw = ImageDraw.Draw(im)
        draw.line((140, 120, 300, 120), fill=0)
        for x in (140, 300):
            draw.line((x - 5, 125, x + 5, 115), fill=0)
        assert not list(survey._pairs(im, 18))
        for x in (140, 300):
            draw.line((x, 120, x, 140), fill=0)
        assert list(survey._pairs(im, 18)) == [(120, 140, 300)]
        assert not survey._label(im, 120, 140, 300, 18)


@pytest.mark.parametrize(
    "change", ["", "dot", "short-digit", "extra-digit", "low-confidence", "disagree", "unit"]
)
def test_physical_ink_must_support_the_digit_count(monkeypatch, change):
    results = [("315", 95)] * 3
    if change == "low-confidence":
        results[0] = ("315", 42)
    if change == "disagree":
        results[1] = ("375", 96)
    if change == "unit":
        results = [("315m", 94)] * 3
    monkeypatch.setattr(survey.linework, "votes", lambda *_: results)
    with Image.new("L", (72, 24), 255) as im:
        draw = ImageDraw.Draw(im)
        for x in (6, 24, 42):
            top = 19 if x == 24 and change == "short-digit" else 2
            draw.rectangle((x, top, x + 8, 22), fill=0)
        if change == "dot":
            draw.rectangle((18, 19, 20, 21), fill=0)
        if change == "extra-digit":
            draw.rectangle((56, 2, 60, 22), fill=0)
        assert survey._number(im, (0, 0, 72, 24), None) == (None if change else "315")


def test_no_note_no_number_even_if_the_image_is_clear(monkeypatch):
    monkeypatch.setattr(survey, "_image", lambda _: ((50, 50, 950, 950), (), (800, 1200), 270))
    monkeypatch.setattr(survey, "_note", lambda *_: None)
    monkeypatch.setattr(survey, "_figures", lambda *_: pytest.fail("no unit note"))
    result = {}
    survey.inspect(
        None, SimpleNamespace(engine=lambda: None), result, lambda *_: Image.new("L", (800, 1200))
    )
    assert not result


def test_reduced_note_fallback_needs_both_complete_reads_and_no_competing_unit(monkeypatch):
    text = "Not to Scale. Dimensions in (mm)"

    def words(phrase):
        return [
            Word(t, 911 + i * 45, 721, 951 + i * 45, 734, 93) for i, t in enumerate(phrase.split())
        ]

    for first, last, accept in [
        ("", text, True),
        ("", "", False),
        ("", text + " unless indicated", False),
        (text.replace("(mm)", "(m)"), text, False),
        ("Except: " + text, text, False),
    ]:
        answers = iter([words(first), words(text), words(last)])
        monkeypatch.setattr(survey.ocr, "tess_words", lambda *_: next(answers))
        with Image.new("L", (1200, 850), 255) as img:
            assert bool(survey._note(img, None)) == accept


def test_tight_crop_vetoes_a_tick_misread_as_a_digit(monkeypatch):
    for token, confidence, approve in [("415", 97, False), ("115", 65, False), ("115", 98, True)]:
        reads = iter([("115", 96), (token, confidence), ("115", 94)])

        def ocr(*_):
            value, confidence = next(reads)
            return [Word(value, 15, 16, 74, 60, confidence)]

        monkeypatch.setattr(survey.ocr, "tess_words", ocr)
        with Image.new("L", (55, 36), 255) as im:
            assert survey._confirm(im, (10, 4, 39, 21), None, "115") is approve


def test_reduced_number_still_requires_complete_separate_digits():
    with Image.new("L", (180, 60), 255) as im:
        draw = ImageDraw.Draw(im)
        for x in (72, 83, 94):
            draw.rectangle((x, 24, x + 6, 36), fill=0)
        assert survey._row_below(im, 20, 65, 108, 13) == (72, 24, 101, 37)
        draw.rectangle((80, 34, 81, 36), fill=0)
        assert survey._row_below(im, 20, 65, 108, 13) is None


def test_conflict_discards_both_readings(monkeypatch):
    monkeypatch.setattr(survey, "_confirm", lambda *_: True)
    monkeypatch.setattr(
        survey,
        "_regions",
        lambda *_: [
            ((320, 110, 348, 125), (300, 100, 370, 130)),
            ((320, 111, 348, 125), (300, 100, 370, 130)),
        ],
    )
    values = iter(["330", "380"])
    monkeypatch.setattr(survey, "_number", lambda *_: next(values))
    issues = []
    with Image.new("L", (1200, 800), 255) as view:
        assert survey._figures(view, None, (0, 0, 1000, 1000), 270, issues) == []
    assert issues == ["inset_conflict"]


def test_two_views_are_required_below_the_rule_on_reductions(monkeypatch):
    box, line = (307, 107, 335, 118), (296, 97, 347, 121)
    monkeypatch.setattr(survey, "_regions", lambda *_: [(box, line)])
    monkeypatch.setattr(survey, "_number", lambda *_: "415")
    monkeypatch.setattr(survey, "_confirm", lambda *_: False)
    with Image.new("L", (1200, 800), 255) as view:
        assert survey._figures(view, None, (0, 0, 1000, 1000), 270, []) == []


def test_repeat_cannot_score_twice_and_locations_must_match():
    hit = {
        "page": 1,
        "rotate_ccw": 270,
        "bbox": [255, 400, 274, 419],
        "line_bbox": [240, 370, 283, 456],
        "source_text": "310",
    }
    result = {
        "kind": "archive_marks",
        "sha256": "xxx",
        "status": "partial",
        "review_required": True,
        "issues": [],
        "figure_note": {"unit": "mm", "bbox": [695, 113, 720, 322], "rotate_ccw": 270},
        "figure_leads": [hit, hit],
    }
    target = {
        "dimensions": [
            {"kind": "unassigned", "centre": [260, 410], "value_mm": "310"},
            {"kind": "unassigned", "centre": [260, 600], "value_mm": "310"},
        ]
    }
    checked = bench.score(result, target, "xxx")
    assert [r["matched_index"] for r in checked["figures"]] == [0, None]
    assert "source_text" not in str(checked)
