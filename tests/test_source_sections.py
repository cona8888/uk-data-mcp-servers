"""Redrawn cases for source PDF checks. No external drawing is used."""

from __future__ import annotations

from dataclasses import replace

import pytest
from mcp import Client
from test_printed_dimensions import encoded, pdf

from scripts import check_printed_dimensions as check
from scripts import check_source_sections as results
from uk_data_mcp import _double_plot, _typical_sections, bridge_dimensions
from uk_data_mcp._bridge_layout import Layer
from uk_data_mcp.assurance.title_block import Word, join
from uk_data_mcp.civil_server import create_server
from uk_data_mcp.title_review import cells


def word(text, x, y, w=None, h=4):
    width = len(text) * 1.68 if w is None else w
    return Word(text, x - width / 2, y - h / 2, x + width / 2, y + h / 2)


def phrase(text, x, y, h=4):
    out = []
    for t in text.split():
        w = word(t, x + len(t) * 0.8, y, len(t) * 1.6, h)
        out.append(w)
        x = w.right + 1.1
    return out


def twin(with_strips=True):
    """The two carriageways have different printed values on purpose."""
    ws = phrase("8. All dimensions are metres unless otherwise stated.", 40, 490)
    ws += phrase(
        "9. All levels are in metres above ordnance datum unless otherwise stated.", 40, 496
    )
    ws += phrase("Typical cross section (NTS)", 478, 605, 5.6)
    for x, heading in [(459, "Eastbound"), (541, "Westbound")]:
        ws.extend([word(heading, x, 489), word("Carriageway", x, 494)])
    ws.extend([word("Central", 500, 489), word("Reserve", 500, 494)])
    for x, lane, val in [(447, 1, "3.15"), (471, 2, "3.40"), (529, 2, "3.2"), (553, 1, "4")]:
        ws.extend(
            [word("Lane", x - 1.2, 505, 7), word(str(lane), x + 4.1, 505, 1.6), word(val, x, 515)]
        )
    if with_strips:
        for x, val in zip((430, 487, 513, 570), ("1", "0.7", "1.25", "0.5"), strict=True):
            ws.extend([word("Hard", x, 502), word("Strip", x, 507), word(val, x, 515)])
    for x in [417, 500, 583]:
        ws.extend([word("Min.", x, 509), word("2.5", x, 515)])
    return Layer({0: ws, 90: [], 270: []}, [])


@pytest.mark.parametrize("with_strips", [True, False])
def test_ordered_widths_link_to_their_own_labels_and_original_units(with_strips):
    layer = twin(with_strips)
    readings = _typical_sections.inspect(layer)
    expected = ["3150", "3400", "3200", "4000"]
    if with_strips:
        expected = ["1000", *expected[:2], "700", "1250", *expected[2:], "500"]
    assert [q["value_mm"] for q in readings] == expected
    for item in readings:
        assert item["review_required"] and item["printed_unit"] == "m" and item["unit"] == "mm"
        assert item["unit_note"]["raw"] == "8. All dimensions are metres unless otherwise stated."
        assert item["bbox"] != item["label_bbox"] != item["unit_note"]["bbox"]
        check.check_figure(check.reduce_figure(item))


def test_print_ruler_not_a_second_instruction():
    layer = twin()
    ruler = [
        word(text, x, 15)
        for text, x in zip(("0", "10", "Millimetres", "100"), (710, 730, 804, 910), strict=True)
    ]
    layer.words[90].extend(ruler)
    assert len(_typical_sections.inspect(layer)) == 8
    layer.words[90].append(word("Dimensions", 575, 15))
    assert not _typical_sections.inspect(layer)
    layer.words[90] = [replace(w, top=w.top + 40, bottom=w.bottom + 40) for w in ruler]
    assert not _typical_sections.inspect(layer)


@pytest.mark.parametrize(
    "extra",
    [
        word("Min.", 447, 510),
        word("Varies", 553, 510),
        word("-", 443, 515),
        word("1.25", 430, 510),
        word("Max", 513, 521),
        word("Approx.", 570, 511),
        word("4", 529, 522),
        word("mm", 782, 160),
        word("feet", 638, 577),
        word("Dimensions:", 80, 301),
        word("200mm", 246, 60),
        word("Dimensions:mm", 40, 124),
        word("DIMENSIONSINFEET", 305, 180),
    ],
)
def test_qualifiers_extra_figures_and_conflicting_units_abstain(extra):
    layer = twin()
    layer.words[0].append(extra)
    assert not _typical_sections.inspect(layer)


@pytest.mark.parametrize(
    "field,new",
    [
        ("metres", "feet"),
        ("stated.", "shown."),
        ("1.25", "125"),
        ("0.5", "0.5m"),
        ("3.40", "3,40"),
        ("4", "9"),
        ("2", "3"),
        ("1", "11"),
        ("Hard", "Soft"),
        ("Eastbound", "Westbound"),
        ("Carriageway", "Shoulder"),
        ("Central", "Shared"),
        ("Reserve", "Reservation"),
        ("Lane", "Bus"),
        ("Typical", "Proposed"),
        ("(NTS)", "(1:10)"),
    ],
)
def test_bad_peer_rejects_the_section(field, new):
    layer = twin()
    row = layer.words[0]
    i = next(i for i, w in enumerate(row) if w.text == field)
    row[i] = replace(row[i], text=new)
    assert not _typical_sections.inspect(layer)


def test_hidden_angled_or_broken_print_is_not_used():
    layer = twin()
    enough = _typical_sections.inspect(layer)
    assert len(enough) == 8
    assert not _typical_sections.inspect(replace(layer, orientation=90))
    assert not _typical_sections.inspect(replace(layer, hidden=[word("4", 10, 55)]))
    for part in ("3.40", "metres", "Reserve", "(NTS)", "Strip"):
        w = next(v for v in layer.words[0] if v.text == part)
        assert not _typical_sections.inspect(replace(layer, suspects=[w]))
        assert not _typical_sections.inspect(replace(layer, shaded=[w]))
    layer.words[270] = [word("±", 485, 447)]
    assert not _typical_sections.inspect(layer)


def _double(layer):
    pairs = {}
    words = []
    for w in layer.words[0]:
        dist = (w.right - w.left) / len(w.text)
        glyphs = []
        for j, c in enumerate(w.text):
            v = Word(c, w.left + dist * j, w.top, w.left + dist * (j + 1), w.bottom)
            pairs[join([v, v])] = v
            glyphs.extend([v, v])
        words.append(join(glyphs, ""))
    return Layer({0: words, 90: [], 270: []}, list(pairs)), pairs


def test_never_halve_numbers_by_string_pattern():
    layer, pairs = _double(twin())
    assert not _typical_sections.inspect(layer)
    assert not _double_plot.normalise(layer, {})
    normal = _double_plot.normalise(layer, pairs)
    assert len(_typical_sections.inspect(normal)) == 8
    assert all(q["raw"] != "11" for q in _typical_sections.inspect(normal))
    suspect = next(v for v in pairs if v.text == ". ." and v.cy == 515)
    del pairs[suspect]
    changed = _double_plot.normalise(layer, pairs)
    assert suspect in changed.suspects
    assert not _typical_sections.inspect(changed)
    layer.hidden.append(word("0", 300, 600))
    assert not _double_plot.normalise(layer, pairs)


def _box(text, x, y, w=10, h=4):
    return word(text, x + w / 2, y, w, h)


def _grid(extra=False):
    top = phrase("Drawing Number", 793, 907)
    high = phrase("HE PIN" if extra else "Project", 793, 913)
    high += [_box("Originator", 854, 913), _box("Volume", 899, 913)]
    first = [
        _box("HE712345", 793, 921, 28, 8),
        _box("XYZ", 854, 921, 13, 8),
        _box("STR", 898, 921, 11, 8),
    ]
    last = [
        _box("Y2" if extra else "0123", 793, 934, 15, 8),
        _box("DR", 853, 934, 9, 8),
        _box("ST", 873, 934, 9, 8),
        _box("006215", 898, 934, 22, 8),
    ]
    lower = [
        _box(s, x, 941)
        for s, x in zip(("Location", "Type", "Role", "Number"), (793, 854, 873, 899), strict=True)
    ]
    right = [_box("Revision", 950, 924, 14), _box("C07", 955, 935, 11, 8)]
    if extra:
        right += phrase("Design Stage", 950, 907) + [_box("3", 955, 915)]
        last.extend([_box("Z4", 816, 934, 8, 8), _box("JB", 835, 934, 8, 8)])
        footer = phrase("XYZ Drawing Number:", 793, 960) + [
            _box("HE712345-XYZ-STR-Y2_Z4_JB-DR-ST-006215", 837, 960, 97, 5)
        ]
    else:
        right += phrase("Project Ref. No.", 950, 907)
        footer = []
    return top + high + first + last + lower + right + footer


@pytest.mark.parametrize("extra", [True, False])
def test_source_grid_uses_project_and_revision_cells_and_keeps_leading_zeros(extra):
    ws = _grid(extra)
    answer = cells(list(reversed(ws)))
    assert (
        answer["drawing_id"]["value"]
        == "HE712345-XYZ-STR-" + ("Y2_Z4_JB" if extra else "0123") + "-DR-ST-006215"
    )
    assert answer["drawing_id"]["source"] == "component_cells"
    assert answer["revision"]["value"] == "C07"
    for other in [
        _box("C08", 955, 944),
        _box("C03", 970, 935),
        _box("Rev", 930, 911),
        _box("A", 823, 934),
    ]:
        assert "drawing_id" not in cells(ws + [other])
    for field, value in [
        ("C07", "C7"),
        ("DR", "XX"),
        ("ST", "ST-"),
        ("Role", "Type"),
        ("Volume", "Issue"),
    ]:
        changes = [replace(w, text=value) if w.text == field else w for w in ws]
        assert "drawing_id" not in cells(changes)


def test_no_guess_at_missing_separator_or_repeated_number():
    words = _grid(True)
    assert "drawing_id" not in cells(words[:-1])
    for code in ("Y2Z4_JB", "Y2_24_JB", "Y2-Z4-JB", "Y2Z4JB"):
        values = [replace(w, text=w.text.replace("Y2_Z4_JB", code)) for w in words]
        assert "drawing_id" not in cells(values)
    extra = word("HA235678-ABC-XXX-0415-DR-T-01231", 881, 978)
    assert "drawing_id" not in cells(words + [extra])


@pytest.mark.parametrize("key", ["title", "include_fragment", "include_titles"])
def test_tool_rejects_unknown_controls(key):
    with pytest.raises(ValueError):
        bridge_dimensions.invoke({**encoded(pdf()), key: True})


async def test_optional_title_keeps_the_same_fingerprint_and_default_shape():
    args = encoded(pdf())
    async with Client(create_server()) as client:
        answer = await client.call_tool(bridge_dimensions.TOOL, {**args, "include_title": True})
    data = answer.structured_content
    review = data.pop("title_review")
    assert data == bridge_dimensions.invoke(args)
    assert review["source_document"] == data["source_document"]
    assert review["review_required"] is True
    assert "decision" not in data and "fields" not in data
    with pytest.raises(ValueError):
        bridge_dimensions.invoke({**args, "include_title": 1})


@pytest.mark.parametrize("error", ["stopped", "stale"])
def test_extra_check_cannot_replace_or_discard_verified_figures(monkeypatch, error):
    def fake(data, page, checkpoint):
        if error == "stopped":
            raise ValueError("private")
        return {"source_document": {"sha256": "another document"}, "fields": {"private": {}}}

    monkeypatch.setattr(bridge_dimensions, "check_pdf_title", fake)
    result = bridge_dimensions.invoke({**encoded(pdf()), "include_title": True})
    assert result["figures"] and result["title_review"]["outcome"] == "unavailable"
    assert result["title_review"]["fields"] == {}
    assert "private" not in str(result)


@pytest.mark.parametrize(
    ("feature", "constraint", "label", "grade"),
    [
        ("lane", "", "Lane 2 width", "correct"),
        ("verge", "", "Hard verge width", "other_feature"),
        ("verge", "if applicable", "Verge width", "wrong_constraint"),
        ("verge", "if applicable", "Verge (if applicable) width", "correct"),
        ("carriageway", "minimum", "Carriageway width (min.)", "correct"),
        ("carriageway", "minimum", "Carriageway width", "wrong_constraint"),
        ("hardstrip", "where applicable", "Hard strip width (where applicable)", "correct"),
        ("hardstrip", "", "Hard strip width (where applicable)", "wrong_constraint"),
        ("surface", "minimum", "Minimum clearance", "other_feature"),
    ],
)
def test_qualification_grade_is_separate_from_point_matching(feature, constraint, label, grade):
    point = {"feature": feature, "qualifier": constraint}
    assert results.context_grade(point, {"label": label}) == grade
    assert results.context_grade(point, None) == "unresolved"


def test_only_one_native_page_exceeds_the_request_limit():
    refs = {
        k: r
        for case in results.HOLDOUT
        for k, r in results.sheets.manifest(case)["targets"].items()
    }
    assert [k for k, r in refs.items() if results.oversized(r)] == ["locked815x4@1"]
    assert not results.oversized({"page_bytes": 9 * 1024**2})


def test_earlier_source_results_cover_same_pages_with_no_lost_fields():
    records, scores = results.checked("section-repeats")
    before, after = scores["before"], scores["after"]
    assert before["pages"] == after["pages"] == 322
    assert before["pair_correct"] == 83 and after["pair_correct"] == 84
    assert before["pair_wrong"] == after["pair_wrong"] == 2
    assert before["dimension_correct"] == after["dimension_correct"] == 273
    assert scores["changes"]["changed_dimensions_pages"] == 0
    assert scores["changes"]["changed_title_pages"] == 1
    assert scores["changes"]["pair_lost"] == 0
    assert after["dimensions_stopped"] == after["title_stopped"] == 0
    assert {
        k
        for panel, rows in records["after"]["sets"].items()
        for k, row in rows.items()
        if row != records["before"]["sets"][panel][k]
    } == {"locked619x3@35"}


def test_development_receipts_keep_all_three_counts_and_methods():
    records, scores = results.checked("section-sources")
    assert scores["before"]["dimension_unresolved"] == 116
    assert scores["before"]["pair_incomplete"] == 32
    for name, via in (("individual", "stdio"), ("after", "local")):
        totals = scores[name]
        assert totals["pages"] == totals["pair_correct"] == totals["via_" + via] == 32
        assert totals["selected"] == totals["suggestions"] == totals["dimension_correct"] == 116
        assert totals["dimension_pages"] == 15 and totals["duplicate_print"] == 8
        assert totals["unmatched_suggestions"] == 0
    assert scores["changes"]["different_dimensions"] == scores["changes"]["different_titles"] == 0
    assert results.fingerprints()["title"] == records["after"]["reader"]["title"]
    assert results.fingerprints()["dimensions"] == records["after"]["reader"]["dimensions"]
    assert len(results.EARLIER) == len(set(results.EARLIER))
    assert not set(results.ORIGINAL).intersection(results.EARLIER)


@pytest.mark.parametrize(
    "key", ["reader", "label", "box", "units", "page", "version", "source", "flag"]
)
def test_changed_public_receipt_fails_closed(key):
    records, _ = results.checked("section-sources")
    progress = records["individual"]
    pages = progress["sets"]["lockoptions"]
    page = next(iter(pages.values()))
    figure = page["dimensions"]["figures"][0]
    if key == "reader":
        progress["reader"]["title"].clear()
    elif key == "label":
        figure["label"] = "Verge width"
    elif key == "box":
        figure["bbox"] = [22, 23, 22, 25]
    elif key == "units":
        figure["printed_unit"] = "mm"
    elif key == "page":
        pages.popitem()
    elif key == "source":
        page["sha256"] = "1" * 64
    elif key == "version":
        progress["reader"]["packages"]["mcp"] = "0"
    else:
        figure["mixed_text"] = True
    with pytest.raises(ValueError):
        results.compare(records, results.ORIGINAL, with_pages=True)
