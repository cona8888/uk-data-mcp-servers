"""Fail closed on missing checks, OCR disagreement or incomplete drawings."""

import io
import time
import zlib
from dataclasses import replace
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from test_bridge_field_titles import phrase
from test_bridge_fields import MM, centred
from test_dimensions import line

from uk_data_mcp.assurance import film_details, microfilm, recognition, ruled_footer, scan_widths
from uk_data_mcp.assurance import gantry_panels as panels
from uk_data_mcp.assurance import outline_evidence as evidence
from uk_data_mcp.assurance import outlined_extents as extents
from uk_data_mcp.assurance import outlined_runs as outlines
from uk_data_mcp.assurance.title_block import Word


def voted(text, score=92):
    return Word(text, 25, 25, 150, 45, score)


def test_stencil_shape_must_keep_one_enclosed_counter_at_both_thresholds():
    im = Image.new("L", (14, 32), 255)
    draw = ImageDraw.Draw(im)
    draw.rectangle((0, 0, 13, 31), outline=0, width=3)
    assert film_details._counter(im, (0, 0, 14, 32)) == "0"
    draw.line((1, 15, 13, 15), fill=0, width=3)
    assert not film_details._counter(im, (0, 0, 14, 32))
    draw.rectangle((3, 18, 12, 31), fill=255)
    assert film_details._counter(im, (0, 0, 14, 32)) == "9"
    draw.rectangle((0, 0, 13, 31), outline=146, width=3)
    assert not film_details._counter(im, (0, 0, 14, 32))


def test_disputed_zero_requires_original_pair_group_and_isolated_read(monkeypatch):
    im = Image.new("L", (38, 32), 255)
    draw = ImageDraw.Draw(im)
    draw.rectangle((0, 0, 13, 31), outline=0, width=3)
    draw.rectangle((23, 0, 32, 31), fill=0)

    def run(pairs, digits="0000000", seen=("04", "84")):
        monkeypatch.setattr(evidence, "_reads", lambda *args: ([voted(x)] for x in pairs))
        votes = iter(digits)
        monkeypatch.setattr(recognition, "tess_words", lambda *args: [voted(next(votes))])
        return microfilm._stencil_pair(None, im, [(0, 14), (23, 33)], seen)

    assert run(["04"] * 4)[0] == "04"
    assert not run(["04"] * 2)
    assert not run(["04"] * 4, digits="0000080")
    assert not run(["04"] * 3 + ["84"])
    assert not run(["04"] * 4, seen=("04", "88"))
    assert not run(["04"] * 4, seen=("64", "84"))


@pytest.mark.parametrize("extra", ["NOT", "VOID", "PROPOSED", "SUPERSEDED", "DRAFT", "CANCELLED"])
def test_numbered_reproduction_needs_title_and_excludes_negation(extra):
    info = centred("DrawingTitle", 735, 835)
    headers = [{"key": "drawing_id"}, {"key": "revision"}]

    def caption(text):
        return [info, *line(text, x=725, y=850, height=5)]

    s = "FIGURE 6.2 WEST BRIDGE AS-BUILT DRAWING"
    assert microfilm.record_figure(caption(s), headers).text == s
    assert not microfilm.record_figure(caption(s), headers[:1])
    assert not microfilm.record_figure(caption(s.replace("WEST", extra)), headers)
    assert not microfilm.record_figure(caption(s[11:]), headers)


def test_faint_stamp_restoration_must_retain_both_votes_and_reject_late_negation(monkeypatch):
    image = Image.new("L", (1050, 800), 255)
    panel = image.crop((0, 0, 230, 56))
    monkeypatch.setattr(
        microfilm,
        "_windows",
        lambda im, *, faint=False: [(panel, 0, 8, 8, (10, 10, 240, 66))] if faint else [],
    )
    monkeypatch.setattr(microfilm, "_single_line", lambda im: panel)

    def vote(second):
        readings = iter([phrase(), [], [], [], [], [], second, [], [], []])
        monkeypatch.setattr(recognition, "tess_words", lambda *args: next(readings))
        api = SimpleNamespace(started=(time.monotonic(), time.process_time()))
        return microfilm.stamp(image, api, faint=True)

    assert vote(phrase())["separate_mark"]
    assert not vote([])
    assert not vote(phrase("CONSTRUCTED"))
    assert not vote([voted("VOID"), *phrase()])
    assert not vote(phrase(confidence=69))


def test_outline_headroom_preserves_minimum_and_needs_the_second_caption_line():
    a = Word("MIN.", 120, 135, 134, 141, 89)
    v = Word("6450", 136, 135, 150, 141, 92)
    label = Word("HEADROOM", 120, 143, 150, 149, 90)
    item = evidence._headroom([a, v, label], MM)
    assert item["value_mm"] == "6450" and item["label"] == "Minimum headroom"
    assert not evidence._headroom([a, v, replace(label, confidence=62)], MM)
    assert not evidence._headroom([a, v, replace(label, text="HEIGHT")], MM)
    assert not evidence._headroom([a, v, label, voted("PROPOSED")], MM)


def test_deck_level_is_height_not_headroom():
    text = "Approximate height of structure (deck surface level) at midpoint above existing road = 7.45m"
    words = line(text, score=94)
    item = evidence._height(words)
    assert item["value_mm"] == "7450" and item["kind"] == "height"
    assert "at midpoint" in item["label"] and "above existing road" in item["label"]
    assert not evidence._height(words + [voted("TBC")])
    assert not evidence._height([*words[:-1], replace(words[-1], confidence=64)])
    assert not evidence._agreed([item, {**item, "raw": "7.46m"}])


def test_widths_need_both_directions_and_the_whole_sum():
    cells = [
        ("220", None),
        ("2500", "VERGE"),
        ("7800", "A123NORTHBOUND"),
        ("4000", "CENTRALRESERVE"),
        ("7800", "A123SOUTHBOUND"),
        ("2500", "VERGE"),
        ("220", None),
    ]
    pairs = [(voted(num), voted(title) if title else None) for num, title in cells]
    total = voted(str(sum(int(n) for n, _ in cells)))
    values = scan_widths._widths(pairs, total, MM)
    assert len(values) == 6 and all(z["kind"] == "width" for z in values)
    assert not scan_widths._widths(pairs[1:], total, MM)
    assert not scan_widths._widths(pairs, voted("24990"), MM)
    pairs[4] = (pairs[4][0], voted("A124SOUTHBOUND"))
    assert not scan_widths._widths(pairs, total, MM)


def test_ruled_footer_needs_separate_issue_column():
    image = Image.new("L", (520, 170), 0)
    pen = ImageDraw.Draw(image)
    for y in (50, 120):
        pen.line((12, y, 512, y), 255, 4)
    for x in (45, 510):
        pen.line((x, 50, x, 120), 255, 4)
    assert not ruled_footer._pair(image)
    pen.line((433, 50, 433, 120), 255, 4)
    code, revision = ruled_footer._pair(image)
    assert code[2] < revision[0]


def test_full_component_read_rejects_different_strokes(monkeypatch):
    words = [Word("DX", 5, 10, 24, 20, 92), Word("204", 40, 10, 57, 20, 93)]

    def check(trials):
        monkeypatch.setattr(evidence, "_reads", lambda *args: trials)
        return ruled_footer._components(True, [r"[A-Z]{2}", r"\d{3}"], None)

    assert check([words, words]).text == "DX-204"
    assert not check([words, [words[0], replace(words[1], text="201")]])
    assert not check([words])
    assert not check([[words[0], replace(words[1], left=26)]] * 3)


def test_stroke_clearance_retains_allowance_warning(monkeypatch):
    g = [outlines.Path(i, 7, 50 + 2 * i, 100, 51 + 2 * i, 104) for i in range(13)]
    w = outlines._box(g)
    monkeypatch.setattr(outlines, "_below", lambda *args, **kwargs: voted("CLEARANCEENVELOPE"))

    def check(text):
        def read(group, pattern):
            if len(group) == 3:
                return voted("MIN") if text else None
            return voted("6100")

        return outlines._clearance(g, w, [], read)

    value, _, label = check(True)
    assert value.text == "6100" and "base only" in label and "additional" in label
    assert not check(False)
    assert not outlines._vote([("6100", 98), ("6100", 96), ("5100", 90)], r"\d{4}")


def test_polygonal_resampling_rejects_a_competing_read_in_the_original(monkeypatch):
    g = [outlines.Path(i, 7, 50 + 2 * i, 100, 51 + 2 * i, 104) for i in range(4)]
    monkeypatch.setattr(recognition, "region", lambda *a: Image.new("L", (114, 32)))
    monkeypatch.setattr(recognition, "tess_words", lambda *a: [voted("6570", 96)])

    def read(initial):
        reader = outlines._Ink(None, None)
        reader.seen[(0, 3)] = [initial]
        return reader.smoothed(g, r"[1-9]\d{3}")

    assert read(("6570", 71)).text == "6570"
    assert not read(("6520", 90))


def test_extent_captions_require_two_readings_including_the_status(monkeypatch):
    page = Image.new("L", (750, 750), 0)

    def check(words):
        monkeypatch.setattr(extents, "_reads", lambda *a: words)
        return extents._votes(
            page, None, (250, 120, 330, 128), r"(?:EXISTING|PROPOSED) CARRIAGEWAY EXTENT - \d{5}"
        )

    a = line("EXISTING CARRIAGEWAY EXTENT - 17635", score=93)
    assert check([a, a])[1].text == "17635"
    assert not check([a])
    assert not check([a, [replace(a[0], text="PROPOSED"), *a[1:]]])
    assert not check([a, [*a[:-1], voted("17685")]])


def test_panel_decode_uses_half_resolution_checks_dimensions_and_rejects_trailing_data():
    def encoded(progressive):
        data = io.BytesIO()
        Image.new("RGB", (240, 160), "white").save(data, format="JPEG", progressive=progressive)
        return zlib.compress(data.getvalue())

    jpeg = encoded(False)
    with panels._reduced(jpeg, (240, 160)) as view:
        assert view.mode == "L" and view.size == (80, 120)
    assert not panels._reduced(jpeg, (240, 161))
    assert not panels._reduced(jpeg + b"wrong", (240, 160))
    assert not panels._reduced(encoded(True), (240, 160))
    assert not panels._reduced(zlib.compress(b"A" * 4000001), (240, 160))


def test_two_gantry_captions_must_refer_to_the_same_type():
    lines = line("FRONT ELEVATION OF TYPICAL TRUSS", x=334, y=312)
    lines += line("CANTILEVER GANTRY", x=348, y=326)
    lines += line("REAR ELEVATION OF TYPICAL TRUSS", x=334, y=596)
    lines += line("CANTILEVER GANTRY", x=348, y=610)
    assert panels._captions(lines)[2]
    assert not panels._captions(lines[:-2])
    assert not panels._captions(lines[:-2] + line("SUPER-SPAN GANTRY", x=348, y=610))


def test_independent_gantry_preparations_disagree(monkeypatch):
    core = Image.new("L", (72, 24), 0)

    def check(sequence):
        iterator = iter(sequence)
        monkeypatch.setattr(recognition, "tess_words", lambda *a: next(iterator))
        return panels._digits(core, None, 4)

    group = [[voted("6100")]] * 4
    assert check(group * 3)[0] == "6100"
    assert not check(group + [[]] * 8)
    assert not check(group * 2 + [[voted("6700")]] * 4)
