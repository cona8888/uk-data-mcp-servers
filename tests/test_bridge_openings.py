"""Protection against plausible but incomplete title and section readings."""

from dataclasses import replace

import pytest

from uk_data_mcp import _bridge_layout as layout
from uk_data_mcp import printed_dimensions
from uk_data_mcp.assurance import component_grid as grid
from uk_data_mcp.assurance import mixed_panels as panels
from uk_data_mcp.assurance import road_sections as road
from uk_data_mcp.assurance import sheet_reference
from uk_data_mcp.assurance.title_block import Word


def line(text, x, y, *, h=4, size=1.7):
    group = []
    for name in text.split():
        right = x + size * len(name)
        group.append(Word(name, x, y, right, y + h, 96))
        x = right + 1.2
    return group


def combined():
    return [
        *line("ALL DIMENSIONS, CHAINAGES, LEVELS AND", 720, 71),
        *line("COORDINATES ARE IN MILLIMETRES UNLESS", 720, 77),
        *line("DEFINED OTHERWISE.", 720, 83),
    ]


def test_combined_note_includes_entire_exception_and_rejects_interference():
    words = combined()
    layer = layout.Layer({0: words}, [])
    note = road._units(layer)
    assert note["unit"] == "mm"
    assert note["raw"].endswith("MILLIMETRES UNLESS DEFINED OTHERWISE.")
    assert not road._units(layout.Layer({0: words[:-1]}, []))
    assert not road._units(layout.Layer({0: words, 90: line("FEET", 11, 65)}, []))
    assert not road._units(replace(layer, suspects=[words[4]]))
    assert not road._units(replace(layer, shaded=[words[5]]))
    assert not road._units(replace(layer, hidden=[words[6]]))


@pytest.mark.parametrize("bad", ["±", "2", "0.5", "NOM", "m", "OFFSET", "MAX", "TBC", "-"])
def test_no_bare_or_qualified_number_and_no_overprint(bad):
    fig = Word("3250", 121, 310, 134, 315)
    label = [Word("LANE", 121, 291, 134, 295)]
    layer = layout.Layer({0: [*label, fig]}, [])
    note = road._units(layout.Layer({0: combined()}, []))
    assert not road._read(layer, fig, label, "Lane width", None)
    item = road._read(layer, fig, label, "Lane width", note)
    assert item["value_mm"] == "3250" and item["unit_note"] == note
    assert item["review_required"] and item["label_bbox"]
    assert not road._read(replace(layer, suspects=[fig]), fig, label, "Lane width", note)
    assert not road._read(replace(layer, shaded=label), fig, label, "Lane width", note)
    layer.words[0].append(Word(bad, 110, 310, 120, 315))
    assert not road._read(layer, fig, label, "Lane width", note)


def test_section_names_require_the_same_occurrence(monkeypatch):
    box = [121, 310, 134, 315]
    value = dict(
        bbox=box,
        value_mm="4250",
        kind="clearance",
        text_rotation=270,
        unit_note={"unit": "mm"},
        printed_unit="mm",
        mixed_text=True,
    )
    monkeypatch.setattr(printed_dimensions, "inspect", lambda layer: {"figures": [value.copy()]})
    line1 = dict(bbox=box, value_mm="4250", kind="unassigned", line_bbox=[120, 319, 154, 319])
    line2 = dict(line1, line_bbox=[120, 319, 185, 319])

    def update(*items, unit="mm"):
        return list(road._additional(None, items, {"unit": unit}, []))

    [reading] = update(line1, line2)
    assert reading["rotate_ccw"] == 270 and "line_bbox" not in reading
    assert "Hidden text" in reading["context"] and "actual clearance" in reading["context"]
    assert update(line1)[0]["line_bbox"] == line1["line_bbox"]
    assert not update(line1, dict(line2, value_mm="425"))
    assert not update(dict(line1, bbox=[122, 310, 134, 315]))
    assert not update(dict(line1, kind="width"))
    assert not update(line1, unit="m")


def test_spaced_section_in_one_drawing_cell():
    heads = [*line("Drawing Number", 841, 918, h=6), *line("Rev", 969, 918, h=6)]
    row = [
        Word("HE123456-ABC-GEN-Section", 841, 934, 903, 942),
        Word("C-WD-C-101", 905, 934, 952, 942),
        Word("0", 970, 934, 973, 942),
    ]
    ref, rev = sheet_reference.section_reference(heads + row)
    assert ref["value"] == "HE123456-ABC-GEN-Section C-WD-C-101"
    assert rev["value"] == "0"
    assert not sheet_reference.section_reference(heads + row[:-1])
    assert not sheet_reference.section_reference(heads + row + line("1", 965, 934))
    assert not sheet_reference.section_reference(
        heads + [row[0], replace(row[1], left=912), row[2]]
    )


def test_raised_revision_needs_the_prefix_and_both_reads(monkeypatch):
    words = [
        *line("Original Size", 938, 876),
        Word("Revision", 965, 876, 979, 880, 96),
        Word("A1", 943, 885, 948, 890, 96),
        Word("Po2", 968, 885, 975, 890, 81),
    ]
    identifier = {
        "key": "drawing_id",
        "method": "ocr",
        "value": "HE123456-ABC-DR-S-01234",
        "bbox": [832, 959, 968, 965],
    }
    cell = grid.raised_cell(words, [identifier])
    assert cell and not grid.raised_cell(words, [])
    assert not grid.raised_cell(words[1:], [identifier])
    assert not grid.raised_cell(words + [words[-1]], [identifier])

    class Image:
        height = 200

    monkeypatch.setattr(
        grid, "Panel", lambda image, rect, ocr: type("TestPanel", (), {"image": image})
    )

    def read(a, b):
        results = iter([a, b])
        monkeypatch.setattr(
            grid,
            "_ruled_issue",
            lambda panel, top, prefix: replace(words[-1], text=next(results), confidence=93),
        )
        return grid.complete_issue(cell, lambda rect, edge: Image(), None)

    assert read("P02", "P02")["value"] == "P02"
    assert not read("P02", "P12")
    assert not read("P03", "P03")


def column(rev="AB2"):
    texts = [
        "DRAWING NUMBER",
        "ABC-XYZ-XX-XX-DR-C-1324",
        "Purpose of Issue",
        "As Built",
        "Revision",
        rev,
        "Status",
        "AB",
    ]
    return [w for i, text in enumerate(texts) for w in line(text, 370, 882 + 12 * i, h=5, size=2.5)]


def test_purpose_is_attached_to_one_issue_and_ocr_must_agree():
    def read(a, b):
        return panels.read_column((350, 860, 490, 1000), lambda rect, n: a if n == 5100 else b)

    ink = column()
    fields = read(ink, ink)
    assert [v["value"] for v in fields] == ["ABC-XYZ-XX-XX-DR-C-1324", "AB2", "as-built"]
    assert fields[2]["label"] == "Purpose of issue"
    assert not read(ink, column("AB1"))
    assert not read(ink, column("P02"))
    assert not read(ink, ink[:-1])
    assert not read(ink, ink + line("NOT", 410, 918))
    assert not read(ink, ink + line("/", 410, 918))
    assert not read(ink, [replace(w, left=w.left + 6, right=w.right + 6) for w in ink])


def test_qualifying_context_has_to_be_visible():
    mark = Word("AS BUILT", 880, 455, 922, 465)
    heading = Word("STATUS", 850, 458, 870, 462)
    layer = layout.Layer({0: [heading, mark]}, [])
    assert panels._context(layer, layer.words[0], mark)
    layer.suspects.append(heading)
    assert not panels._context(layer, layer.words[0], mark)


def test_pending_approval_attached_only_with_consistent_visible_ink(monkeypatch):
    pending = {"raw": "Awaiting Approval", "bbox": [884, 926, 918, 935]}
    monkeypatch.setattr(
        panels.tb, "competing_issue", lambda words, method: words[0] if words else None
    )
    monkeypatch.setattr(panels.tb, "status_warnings", lambda words: False)

    def dated(second):
        return panels.dated(
            None,
            None,
            lambda rect, n: [pending] if n == 5900 else second,
            lambda source, api: {"value": "as-built"},
        )

    assert dated([pending])["issue_cell"] == pending
    assert not dated([])
    assert not dated([dict(pending, raw="Approved")])
    assert not dated([dict(pending, bbox=[877, 926, 918, 935])])
