"""Small, independent examples of rotated plans, highway sections and pipe details."""

import math
from dataclasses import replace

import pytest
from test_bridge_fields import MM, centred
from test_dimensions import line

from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import (
    drainage_arrows,
    profile_pipes,
)
from uk_data_mcp.assurance import footpath_views as plan
from uk_data_mcp.assurance import section_chains as chains
from uk_data_mcp.assurance import structure_sizes as structures
from uk_data_mcp.assurance.title_block import join


def test_labelled_opening_is_not_an_overall_road_width():
    full = centred("12500", 310, 212)
    rule = chains.Rule(220, 400, 216)
    widths = [
        (chains.Rule(a, b, 248), None, None, "", centred(label, (a + b) / 2, 253))
        for a, b, label in (
            (220, 260, "VERGE"),
            (260, 365, "CARRIAGEWAY"),
            (365, 400, "FOOTWAY"),
        )
    ]

    def overall(caption):
        return list(chains._overall([(rule, full, full, "")], [], widths, [caption], MM, set()))

    assert not overall(centred("SPAN", 317, 220))
    assert not overall(centred("Opening", 310, 204))
    assert not overall(centred("Clearance", 310, 220))
    for label in (centred("SPAN", 398, 220), centred("SPAN", 311, 176)):
        [item] = overall(label)
        assert item["kind"] == "width" and item["value_mm"] == "12500"


def test_stacked_units_need_exception_and_alignment():
    a = line("ALL DIMENSIONS ARE IN")
    b = line("MILLIMETRES UNLESS STATED", y=227)
    c = line("OTHERWISE.", y=239)
    assert dim._continued_units(a, [a, b, c]) == a + b + c
    assert dim._continued_units(a, [a, b]) == a
    assert dim._continued_units(a, [a, b, line("OTHERWISE.", x=100, y=239)]) == a
    assert dim._continued_units(a, [a, b, c, c]) == a


def test_metres_clause_for_levels_checks_both_lines():
    a = line("ALL DIMENSIONS AND LEVELS ARE IN METRES UNLESS STATED")
    b = line("OTHERWISE", y=227)
    assert dim._shared_units(a, [a, b]).text.endswith("UNLESS STATED OTHERWISE")
    assert dim._shared_units(a, [a]) is None
    assert dim._shared_units(a, [a, b, b]) is None
    assert (
        dim._shared_units(line("ALL DIMENSIONS AND LEVELS ARE IN METRES UNLESS OTHERWISE"), [])
        is None
    )


def test_drawing_size_is_only_a_unit_note_in_the_title_area():
    def read(x, y):
        return dim.unit_notes(
            line("Original Drawing Size : A1 Dimensions : Millimetres", x=x, y=y, height=6),
            "layout",
        )

    assert read(720, 910)[0]["unit"] == "mm"
    assert not read(20, 80)


@pytest.mark.parametrize("token", ["DEG", "degrees", "RADIANS"])
def test_angular_measurement_is_not_a_size(token):
    assert not list(dim._label_readings(line("RADIUS 4500 " + token), "layout", MM, 80))


def test_adjacent_pipe_labels_preserve_both_locations():
    a = line("600mm DIAMETER PIPE")
    b = line("450mm DIAMETER PIPE", x=180)
    items = list(dim._postfix(a + b, "layout", 80))
    assert [v["value_mm"] for v in items] == ["600", "450"]
    close = line("450mm DIAMETER PIPE", x=a[-1].right + 1)
    assert not any(v["value_mm"] == "600" for v in dim._postfix(a + close, "layout", 80))


def test_scanned_diameter_needs_the_same_annotation_and_invert_context():
    def scan(text):
        return line(text, height=6, score=93)

    a = scan("500mm DIAMETER PIPE")
    words = (
        line("CHAINAGE 15", y=206, height=6, score=91)
        + a
        + line("INVERT 3.12", y=224, height=6, score=91)
    )
    item = profile_pipes._pair(a, a, words)
    assert item["value_mm"] == "500"
    assert item["raw"] == "500mm DIAMETER PIPE"
    assert item["method"] == "ocr" and item["review_required"]
    assert not profile_pipes._pair(a, scan("600mm DIAMETER PIPE"), words)
    assert not profile_pipes._pair(a, a, words[:-2])
    assert not profile_pipes._pair(a, a, words + line("TBC", y=224, score=93))
    assert not profile_pipes._pair(a, a[:-1], words)
    assert not profile_pipes._row(scan("500 DIAMETER PIPE"))
    assert not profile_pipes._row(line("500mm DIAMETER PIPE"))


def test_repeated_scanned_bands_need_three_aligned_lines():
    centre = [15, 111, 44, 50]
    group = [[14, 139, 35, 40], centre, [15, 116, 54, 59]]
    assert list(profile_pipes._centres(group)) == [centre]
    assert not list(profile_pipes._centres(group[:-1]))
    assert not list(profile_pipes._centres(group * 120))


def test_gully_width_requires_grating_and_plan():
    fig = centred("1200", 181, 140)
    linework = [(fig, chains.Rule(160, 202, 145))]
    labels = [centred("PLAN", 181, 201), centred("GRATING", 212, 148), centred("GULLY", 214, 158)]
    (w,) = drainage_arrows._gully(labels, linework, MM)
    assert w["kind"] == "width" and w["line_bbox"] == [160, 144, 202, 146]
    assert not list(drainage_arrows._gully(labels[:-1], linework, MM))


@pytest.mark.parametrize(
    ("text", "pos", "prefix"),
    [
        ("(MIN. 2.50)", 1, "Minimum "),
        ("3.25 APPROX.", 0, "Approximate "),
        ("(VARIES) 4.00 MIN", 1, "Variable minimum "),
        ("3.50 CARRIAGEWAY", 0, ""),
    ],
)
def test_road_qualifiers_preserve_what_is_printed(text, pos, prefix):
    row = line(text)
    full, found = chains._qualified(row, row[pos])
    assert (full.text, found) == (text, prefix)


@pytest.mark.parametrize("text", ["3.25 TBC", "3.25 OR", "3.25)", "3.25 AOD", "3.25 +/-"])
def test_road_exclusions(text):
    row = line(text)
    assert not chains._qualified(row, row[0])


def test_road_chain_needs_four_clear_pairs_and_captions():
    labels = [centred("LANE", x, 240) for x in (150, 220, 290, 360)]
    figures = [centred("3.50", w.cx, 210) for w in labels]
    arrows = [(False, (w.cx - 35, w.cx + 35, 215, ())) for w in labels]

    def get(ws, axes):
        return list(chains.road(ws, {**MM, "unit": "m"}, axes))

    got = get(labels + figures, arrows)
    assert len(got) == 4 and {v["value_mm"] for v in got} == {"3500"}
    assert not get(labels + figures, arrows[:-1])
    assert not get(figures, arrows)
    assert not get(labels + figures + [centred("4.50", 150, 210)], arrows)
    assert not get(labels + figures, arrows[:-1] + [(False, (325, 395, 215, ((322, 340),)))])


def test_minimum_clearance_is_not_a_sag_corrected_measurement():
    tokens = {"GANTRY", "ELEVATION", "PLAN", "WORKING"}
    rows = [line("5600 + SAG"), line("MINIMUM HEADROOM", x=70, y=226)]

    def get(rows):
        return list(structures.clearances(rows, sum(rows, []), MM, tokens, lambda *args: True))

    (value,) = get(rows)
    assert value["value_mm"] == "5600" and "only" in value["label"]
    assert "SAG" in value["raw"] and "unresolved" in value["context"]
    assert not get(rows[:1])
    assert not get(rows + [rows[1]])
    assert not get([line("5600 - SAG"), rows[1]])


def test_assign_support_axis_span_needs_both_ends_and_no_conflicting_label():
    fig = dict(raw="12345", kind="unassigned", bbox=[134, 107, 166, 113])
    supports = [
        centred("CL", 100, 100),
        centred("ABUTMENT", 119, 100),
        centred("CL", 200, 100),
        centred("PIER", 213, 100),
    ]

    def role(words, with_line=True):
        q = fig.copy()
        if with_line:
            q["line_bbox"] = [100, 112, 200, 113]
        structures.assign(words, [q])
        return q["kind"]

    assert role(supports) == "span"
    assert role(supports, False) == "unassigned"
    assert role(supports[:-1]) == "unassigned"
    assert role(supports + [centred("SKEW", 152, 104)]) == "unassigned"


@pytest.mark.parametrize("suffix", ["MIN", "(MIN)", "(MIN", "MIN)"])
def test_minimum_on_a_rotated_railway_dimension(suffix):
    v = line("5500 " + suffix, x=320, y=100, height=6)
    mid = 1000 - join(v).cx
    axes = [(True, (mid - 50, mid + 50, 109, ()))]
    result = list(
        structures.vertical_limits(
            [centred("RAILWAY", 139, mid)], v, MM, axes, {"RAILWAY", "ELEVATION", "MVL"}
        )
    )
    if suffix in ("MIN", "(MIN)"):
        assert len(result) == 1 and result[0]["kind"] == "clearance"
    else:
        assert not result


def test_arrowhead_needs_base_on_shaft_and_tip_outside():
    assert plan._head((1, 5), (55, 5), [(1, 4.5), (1, 5.5), (-2, 5)]) == (-2, 5)
    for triangle in (
        [(1, 4.5), (1, 5.5), (4, 5)],
        [(2, 4.5), (2, 5.5), (-2, 5)],
        [(1, 4.5), (1, 5.5), (-2, 6)],
    ):
        assert not plan._head((1, 5), (55, 5), triangle)


def test_platform_ramp_and_total_require_every_printed_figure():
    def item(a, b, s, term):
        v = centred(s, (a + b) / 2, 100)
        return plan.Mark(plan.Axis((a, 100), (b, 100), 1), v, v, term, 0)

    marks = [
        item(100, 160, "6000", "ramp (1 in 15 slope)"),
        item(160, 170, "1000", "platform"),
        item(100, 170, "7000", ""),
    ]
    items = list(plan._plan(marks, MM))
    assert [v["value_mm"] for v in items] == ["6000", "1000", "7000"]
    assert not list(plan._plan(marks[:-1], MM))
    assert not list(plan._plan(marks[:2] + [item(100, 170, "7010", "")], MM))
    assert not list(plan._plan([marks[0], item(161, 171, "1000", "platform"), marks[2]], MM))


def test_sloping_clearance_cannot_shed_its_qualification():
    axis = plan.Axis((100, 100), (160, 160), 1)

    def chars(s, dy):
        return [
            centred(
                v,
                130 + ((i - (len(s) - 1) / 2) * 2 - dy) / math.sqrt(2),
                130 + ((i - (len(s) - 1) / 2) * 2 + dy) / math.sqrt(2),
                4,
            )
            for i, v in enumerate(s.replace(" ", ""))
        ]

    rows = [(chars(s, dy), axis.theta, s) for s, dy in (("2500 approx.", -3), ("clearance", 3))]
    point = plan._match(axis, rows)
    (value,) = plan._plan([point], MM)
    assert value["raw"] == "2500 approx." and value["kind"] == "clearance"
    assert value["label"].startswith("Approximate")
    assert not plan._match(axis, [*rows, rows[0]])
    assert not plan._match(replace(axis, end=(170, 145)), rows)
