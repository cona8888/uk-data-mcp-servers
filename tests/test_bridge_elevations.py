"""Synthetic, licence-free bridge details. Check abstentions as well as useful reads."""

from dataclasses import replace

import pytest
from PIL import Image, ImageDraw

from uk_data_mcp.assurance import bridge_elevations as elevation
from uk_data_mcp.assurance import (
    culvert_section,
    dimensions,
    recognition,
    section_notes,
    small_chain,
)
from uk_data_mcp.assurance import inspection_sketch as sketch
from uk_data_mcp.assurance import repeated_title as title
from uk_data_mcp.assurance import scan_chain as chain
from uk_data_mcp.assurance.title_block import Word
from uk_data_mcp.bridge_check import linework

NOTE = dict(
    unit="mm", method="layout", confidence=None, raw="ALL DIMENSIONS IN MM", bbox=[810, 60, 916, 67]
)
candidate = dimensions._candidate


def row(text, left=70, top=100):
    words = []
    for value in text.split():
        r = left + 3 * len(value)
        words.append(Word(value, left, top, r, top + 5))
        left = r + 1
    return words


def test_named_supports_need_adjacency_and_unique_line():
    left = row("PIER 1", 92, 160)
    right = row("PIER 2", 292, 160)
    fig = Word("22.965m", 191, 193, 209, 199)
    arrows = [(False, (100, 300, 200, []))]
    words = [*row("BRIDGE ELEVATION"), *left, *right, fig]

    def get(extra=(), axes=arrows):
        return list(elevation.metric([*words, *extra], axes, candidate))

    (hit,) = get()
    assert hit["kind"] == "span" and hit["value_mm"] == "22965"
    assert hit["unit_basis"] == "value" and hit["line_bbox"] and hit["label_bbox"]
    assert hit["review_required"]
    assert not get(axes=arrows * 2)
    assert not get([Word("MIN", 210, 193, 223, 199)])
    assert get(row("PIER 8", 192, 160))[0]["kind"] == "unassigned"
    words[5] = replace(right[1], text="4")
    assert get()[0]["kind"] == "unassigned"
    words[-1] = replace(fig, text="22,965m")
    assert not get()


def test_navigation_requires_caption_and_interrupted_vertical_arrow():
    caption = [Word("NAVIGATION", 308, 193, 340, 199), Word("CLEARANCE", 309, 201, 339, 207)]
    fig = Word("7.6m", 294, 197, 306, 203)
    axis = [(True, (142, 291, 300, [(196, 204)]))]
    words = [*row("BRIDGE ELEVATION PIER"), fig]
    assert not list(elevation.metric(words, axis, candidate))
    words.extend(caption)
    (hit,) = elevation.metric(words, axis, candidate)
    assert hit["kind"] == "clearance" and hit["value_mm"] == "7600"
    assert not list(elevation.metric(words, [(True, (142, 291, 300, []))], candidate))
    words.append(Word("MIN", 341, 196, 355, 202))
    assert not list(elevation.metric(words, axis, candidate))


@pytest.mark.parametrize(
    "text,kind,mm",
    [
        ("overall height of 1.1m above", "height", "1100"),
        ("78mm overall thickness of surfacing", "thickness", "78"),
        ("300 THICK RC SLAB", "thickness", "300"),
        ("860 DEEP PLATE GIRDER", "depth", "860"),
    ],
)
def test_complete_requirements_and_qualifiers(text, kind, mm):
    (hit,) = section_notes.notes([row(text)], NOTE, candidate)
    assert hit["kind"] == kind and hit["value_mm"] == mm
    assert hit["label_bbox"] and hit["review_required"]
    for extra in ("MIN.", "TBC", "APPROXIMATE", "VARIABLE", "nominal", "±"):
        assert not list(section_notes.notes([row(extra + " " + text)], NOTE, candidate))
        assert not list(section_notes.notes([row(text + " " + extra)], NOTE, candidate))


def test_joint_and_multiline_component_notes():
    text = "25mm (JOINT WIDTH) x 15mm (EDGE PLATE THICKNESS)"
    assert not list(section_notes.notes([row("MIN. " + text)], NOTE, candidate))
    assert len(list(section_notes.notes([row("Movement ±20%. " + text)], None, candidate))) == 2
    pair = list(section_notes.notes([row(text)], None, candidate))
    assert [(v["kind"], v["value_mm"]) for v in pair] == [("width", "25"), ("thickness", "15")]
    assert not list(section_notes.notes([row(text.replace("15mm", "15"))], NOTE, candidate))
    rows = [row("390 THICK"), row("RETAINING WALL", top=107)]
    (v,) = section_notes.notes(rows, NOTE, candidate)
    assert v["label"] == "Retaining wall thickness"
    assert not list(section_notes.notes(rows, None, candidate))
    assert not list(section_notes.notes(rows, {**NOTE, "unit": "m"}, candidate))


def test_total_is_printed_and_matches_complete_labelled_components():
    widths = []
    for x, label, value in [
        (100, "Footway width", "2100"),
        (200, "Carriageway width", "6100"),
        (300, "Verge width", "900"),
    ]:
        widths.append(
            candidate(
                "width",
                label,
                Word(value, x, 130, x + 14, 135),
                value,
                "mm",
                "sheet_note",
                "layout",
                note=NOTE,
                ref=Word(label, x, 137, x + 23, 142),
            )
        )
    fig = candidate(
        "unassigned",
        "Dimension",
        Word("9100", 197, 120, 213, 125),
        "9100",
        "mm",
        "sheet_note",
        "layout",
        note=NOTE,
    )
    fig["line_bbox"] = [80, 125, 330, 126]
    section_notes.totals([fig], widths[:-1])
    assert fig["kind"] == "unassigned"
    false = {**fig, "value_mm": "9200"}
    section_notes.totals([false], widths)
    assert false["kind"] == "unassigned"
    section_notes.totals([fig], widths)
    assert fig["label"] == "Printed cross-section width"
    assert fig["bbox"] == [197, 120, 213, 125] and fig["value_mm"] == "9100"


def test_culvert_does_not_confuse_outer_and_inner_width():
    horizontal = [
        Word(text, 191, y - 6, 209, y) for y, text in [(110, "2600"), (202, "1900"), (315, "2600")]
    ]
    height = Word("850", 165, 193, 171, 211)
    words = [*horizontal, *row("SECTION A-A", 183, 375)]
    arrows = [
        (True, (147, 257, 172, [])),
        (False, (70, 330, 110, [])),
        (False, (97, 303, 202, [])),
        (False, (70, 330, 315, [])),
    ]

    def read(axes):
        return list(
            culvert_section.openings(
                words, horizontal, axes, [("short", height, None)], NOTE, candidate
            )
        )

    values = read(arrows)
    assert [(v["kind"], v["value_mm"]) for v in values] == [
        ("width", "2600"),
        ("width", "2600"),
        ("width", "1900"),
        ("height", "850"),
    ]
    assert values[-1]["rotate_ccw"] == 270
    assert not read(arrows[:-1]) and not read(arrows[1:])
    assert not read([*arrows, arrows[0]])
    words[-1] = replace(words[-1], text="A-F")
    assert not read(arrows)


def test_two_reads_of_whole_number_in_opposite_corners():
    a = Word("120/Q/801/09", 839, 45, 957, 60)
    b = Word(a.text, 859, 912, 937, 918)
    assert title.find([a, b]) is b
    assert not title.find([a, replace(b, text=b.text + "2")])
    assert not title.find([a, b, b])
    assert not title.find([replace(a, top=870, bottom=885), b])
    rev = Word("Rev.", 939, 912, 950, 918)
    digit = Word("2", 952, 912, 956, 918)
    assert title._issue(b, [rev, digit]) is digit
    assert not title._issue(b, [rev, digit, digit])
    assert not title._issue(b, [replace(rev, text="Date"), digit])


def test_status_needs_two_complete_headed_cells_and_blank_margins(monkeypatch):
    b = Word("127/S/381/02", 859, 912, 937, 918)
    panel = Image.new("L", (190, 120), 255)

    def rules(image, vertical, ratio):
        return [24, 160] if vertical else [25, 75]

    monkeypatch.setattr(title.ruled_scans, "rules", rules)

    def check(headings=("Status", "Status"), inside=(), ink=False):
        seq = iter(headings)

        def region(src, rect, edge):
            patch = panel.copy()
            if ink and rect[0] == 826:
                ImageDraw.Draw(patch).line((0, 2, 6, 2), fill=0)
            return patch

        def read(api, image, box, mode=11):
            if mode != 7:
                return list(inside)
            if box[0] == 826:
                return [Word(next(seq), 828, 715, 860, 723, 95)]
            return [Word("As", 870, 729, 882, 740, 93), Word("Built", 886, 729, 913, 740, 94)]

        return title._status(None, None, b, [], region, read)

    status = check()
    assert status["key"] == "document_type" and status["value"] == "as-built"
    assert status["method"] == "ocr" and status["source_text"] == "As Built"
    assert not check(("Status", "History"))
    assert not check(inside=[Word("NOT", 854, 729, 869, 740, 94)])
    assert not check(ink=True)


@pytest.mark.parametrize(
    "other",
    [
        "DIMENSIONS IN METRES",
        "DIMENSIONS IN FEET",
        "DIMENSIONS IN MM",
        "DIMENSIONS IN INCHES",
        "DIMENSIONS ARE IN M",
    ],
)
def test_later_unit_instructions_prevent_using_first(monkeypatch, other):
    panel = Image.new("L", (540, 310), 255)
    monkeypatch.setattr(
        chain, "_rows", lambda _: [(36, 20, 297, 35, True), (36, 44, 216, 56, True)]
    )

    def get(first, second):
        monkeypatch.setattr(
            chain, "_phrase", lambda image, box, *args: (first if box[1] == 20 else second, 93)
        )
        return chain._note(panel, None, (0, 0, 540, 310))

    assert get("ALL DIMENSIONS ARE IN MM", "EXISTING LEVELS")["unit"] == "mm"
    assert not get("ALL DIMENSIONS ARE IN MM", other)
    assert not get("DIMENSIONS IN MM UNLESS", "STATED")


def test_multiline_scope_cannot_jump_to_next_number(monkeypatch):
    panel = Image.new("L", (540, 310), 255)
    rows = [(36, 20, 297, 35, True), (36, 40, 216, 56, False)]
    monkeypatch.setattr(chain, "_rows", lambda _: rows)
    monkeypatch.setattr(
        chain,
        "_phrase",
        lambda image, box, *args: (
            "DIMENSIONS IN MM UNLESS" if box[1] == 20 else "OTHERWISE NOTED.",
            90,
        ),
    )
    assert chain._note(panel, None, (0, 0, 540, 310))["raw"].endswith("OTHERWISE NOTED.")
    rows[1] = (36, 40, 216, 56, True)
    assert not chain._note(panel, None, (0, 0, 540, 310))


def test_frame_and_centred_punctuation_on_synthetic_scan():
    src = Image.new("L", (4200, 400), 255)
    draw = ImageDraw.Draw(src)
    draw.rectangle((3500, 43, 4100, 370), outline=0, width=2)
    assert chain._frame(src) == (3505, 0, 4094, 335)
    draw.line((3600, 43, 3600, 331), fill=0, width=2)
    assert not chain._frame(src)
    mask = Image.new("L", (680, 110))
    ink = ImageDraw.Draw(mask)
    for x in range(320, 360, 8):
        ink.rectangle((x, 40, x + 4, 51), fill=255)
    assert chain._centred(mask, 55, 338, 71)
    ink.rectangle((305, 45, 311, 46), fill=255)
    assert not chain._centred(mask, 55, 338, 71)


def test_spans_need_matching_explicit_numbered_captions(monkeypatch):
    image = Image.new("L", (480, 300), 255)

    def span(a, b):
        words = iter([a, b])
        monkeypatch.setattr(
            recognition, "tess_words", lambda *args: [Word(next(words), 0, 0, 70, 14, 90)]
        )
        return chain._span(image, None, 125, 270, 16)

    assert span("BRIDGE SPAN 3", "bridge span 3")[0] == "BRIDGE SPAN 3"
    assert not span("BRIDGE SPAN 1", "BRIDGE SPAN 4")
    assert not span("ROAD SPAN 1", "ROAD SPAN 1")


def test_small_figure_needs_wide_and_tight_reads_and_no_decimal_conflict(monkeypatch):
    image = Image.new("L", (420, 240), 255)
    disputes = []

    def verify(vals, punctuation=True):
        digits = iter(vals)
        monkeypatch.setattr(
            small_chain, "_value", lambda *args: Word(next(digits), 0, 0, 10, 6, 92)
        )
        monkeypatch.setattr(linework, "punctuation", lambda *args: punctuation)
        return small_chain._read(image, None, (80, 110, 106, 119), disputes)

    assert verify(["12341"] * 4).text == "12341"
    assert not verify(["12341"] * 4, False)
    assert not disputes
    assert not verify(["12341", "12341", "12347", "12341"])
    (issue,) = disputes
    assert issue["wide_read"] == "12341" and issue["isolated_read"] == "12347"
    assert issue["bbox"] and issue["review_required"]


@pytest.mark.parametrize(
    "change", ["57mm", "575mm", "57.50mm", "57.5m", "57,5mm", "57.5", "5.75mm"]
)
def test_decimal_on_spring_inspection_requires_exact_read_and_visible_point(monkeypatch, change):
    image = Image.new("L", (1300, 1000), 255)

    def check(last, dot=True):
        values = iter(["57.5mm", "57.5mm", last])

        def ocr(*a, **kw):
            return [Word("OD=", 221, 245, 239, 255, 93), Word(next(values), 240, 245, 280, 255, 91)]

        monkeypatch.setattr(sketch, "_read", ocr)
        monkeypatch.setattr(linework, "punctuation", lambda *args: dot)
        return sketch._verified(image, None, (211, 212, 304, 268), sketch._DIAMETER)

    assert check("57.5mm")[0].text == "57.5mm"
    assert not check(change)
    assert not check("57.5mm", False)


def test_only_verified_inner_outer_pair_is_a_diameter(monkeypatch):
    labels = [Word("ID=", 200, 250, 218, 259, 91), Word("OD=", 200, 282, 218, 291, 91)]
    monkeypatch.setattr(sketch, "_read", lambda *a: labels)

    def check(values):
        choices = iter(zip(labels, values))

        def pair(*a):
            w, v = next(choices)
            return Word(v, 219, w.top, 258, w.bottom, 90), w

        monkeypatch.setattr(sketch, "_verified", pair)
        return list(sketch._diameters(None, None, candidate))

    assert [v["value_mm"] for v in check(["30mm", "65.8mm"])] == ["30", "65.8"]
    assert not check(["55mm", "39mm"])
    labels.append(replace(labels[1], top=315, bottom=324))
    assert not check(["30mm", "65mm", "76mm"])


def test_cubic_paths_trigger_layout_only_and_matrices_do_not(monkeypatch):
    from types import SimpleNamespace

    import pypdf

    from uk_data_mcp.assurance import _pdf_worker as worker

    class Page:
        def __init__(self, stream):
            self.stream = stream

        def get_contents(self):
            return SimpleNamespace(get_data=lambda: self.stream)

        def extract_text(self):
            if not self.stream:
                raise pypdf.errors.LimitReachedError("Text parser limit")
            return "form"

    reader = SimpleNamespace(
        is_encrypted=False,
        pages=[
            Page(b"1 2 3 4 5 6 c\n" * 3),
            Page(b"1 0 0 1 0 0 cm\n/A cs\n" * 5),
            Page(b"1 2 3 4 5 6 c\n" * 6),
            Page(b""),
        ],
    )
    monkeypatch.setattr(pypdf, "PdfReader", lambda *a, **k: reader)
    monkeypatch.setattr(worker, "MAX_PATH_STEPS", 2)
    monkeypatch.setattr(worker, "MAX_RENDER_STEPS", 5)
    result = worker._strict(b"")
    assert result["pages"] == [None, "form", None, None]
    assert result["dense"] == [0, 2, 3] and result["no_render"] == [2]


def test_tilt_evidence_keeps_unit_note_in_original_frame(monkeypatch):
    image = Image.new("L", (1320, 840), 255)
    note = {**NOTE, "method": "ocr", "confidence": 92}
    monkeypatch.setattr(chain, "_strips", lambda img: [(250, [(210, 440), (440, 670), (670, 900)])])
    monkeypatch.setattr(chain, "_centred", lambda img, y, cx, half: (cx - 12, 230, cx + 12, 245))
    monkeypatch.setattr(linework, "votes", lambda *a: [("5210", 96)] * 3)
    monkeypatch.setattr(linework, "punctuation", lambda *a: True)
    raw = list(chain._annotate(image, None, note, 0, candidate))
    turned = list(chain._annotate(image, None, note, -0.5, candidate))
    assert len(raw) == len(turned) == 3
    assert all(v["kind"] == "unassigned" and v["unit_note"] == note for v in turned)
    assert all(v["page_deskew_degrees"] == -0.5 for v in turned)
    assert raw[0]["bbox"] != turned[0]["bbox"] and raw[0]["line_bbox"] != turned[0]["line_bbox"]
    assert note["bbox"] == NOTE["bbox"]
