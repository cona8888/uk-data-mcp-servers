"""Negative and positive geometry tests for the two optional section checks."""

from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from scripts import check_printed_widths as checks
from uk_data_mcp import _divided_sections as divided
from uk_data_mcp import _open_sections as sections
from uk_data_mcp.assurance.title_block import Word


def stripe(dot):
    image = Image.new("L", (95, 26), 255)
    draw = ImageDraw.Draw(image)
    for a, b in ((0, 17), (30, 42), (50, 67), (71, 94)):
        draw.rectangle((a, 0, b, 25), fill=0)
    if dot:
        draw.rectangle(dot, fill=0)
    return image


def test_only_an_inked_decimal_can_be_separated():
    assert not sections._decimal(stripe(None))
    assert not sections._decimal(stripe((18, 0, 22, 3)))
    assert not sections._decimal(stripe((18, 7, 22, 25)))
    assert not sections._decimal(stripe((26, 22, 26, 25)))
    tiny = stripe((18, 22, 22, 25))
    original = tiny.tobytes()
    dot = sections._decimal(tiny)
    assert dot == (18, 23)
    split = divided._spacing(tiny, dot)
    assert split.width > tiny.width and split.histogram()[0] == tiny.histogram()[0]
    assert tiny.tobytes() == original
    separate = stripe((22, 22, 25, 25))
    assert divided._spacing(separate, sections._decimal(separate)) is separate


def line(value="2.50m", score=93):
    return [Word(value, 7, 5, 60, 27, score)]


def test_distinct_decimal_unit_and_competing_number_rules():
    reads = [line(), line(), line()]
    assert sections._consensus(reads).text == "2.50m"
    assert not sections._consensus(reads[:2])
    assert not sections._consensus(reads + [line("2.80m")])
    assert not sections._consensus(reads + [line("250m")])
    assert not sections._consensus([line("2.50")] * 5)
    assert not sections._consensus([line("2.50mm")] * 5)
    assert not sections._consensus([line("0.00m")] * 2)
    assert not sections._consensus([line(score=63)] * 5)
    assert not sections._consensus([line() + line()] * 3)


def test_overall_and_inner_witness_pairs_both_required():
    edges = [(x, 800, 1040) for x in (120, 920)]
    assert sections._ends(edges, 1000, 120, 920) == edges
    assert not sections._ends(edges + [(121, 851, 1010)], 1000, 120, 920)
    assert not sections._ends(edges, 1000, 123, 940)
    assert not sections._upper(edges, (1000, 120, 920), edges)
    inner = (900, 301, 750)
    assert not sections._lower(edges, (1000, 120, 920), edges, inner)
    bars = [(x, 596, 788) for x in (320, 515, 713)]
    cols, spans = sections._upper(edges + bars, (1000, 120, 920), edges)
    assert cols == [120, 320, 515, 713, 920] and len(spans) == 4
    assert not sections._upper(edges + bars[:2] + [(713, 706, 805)], (1000, 120, 920), edges)


def test_divided_road_needs_a_double_edge_and_two_outer_arrows():
    outer = (1300, 105, 1905)
    lines = [
        (651, 575, 1435),
        (688, 545, 1465),
        (920, 210, 510),
        (920, 1500, 1840),
        (958, 210, 547),
        (958, 1465, 1840),
    ]
    assert divided._platforms(lines, outer)
    assert not divided._platforms(lines[:-1], outer)
    assert not divided._platforms([*lines, (959, 1470, 1840)], outer)
    image = Image.new("L", (2048, 1500), 255)
    draw = ImageDraw.Draw(image)
    draw.line((105, 1302, 1905, 1302), fill=0, width=5)
    assert not divided._head(image, 105, 1300, 1)
    assert not divided.divided(SimpleNamespace(image=image), lines, [], outer, [])
    draw.polygon([(105, 1302), (161, 1290), (161, 1314)], fill=0)
    assert divided._head(image, 105, 1300, 1)
    assert not divided._head(image, 1905, 1300, -1)


def figure(x, text, label="Section width"):
    value = checks._width_cells.mm(text, None)
    return dict(
        kind="width",
        label=label,
        printed=text,
        value_mm=value,
        method="ocr",
        unit_basis="value",
        bbox=[x, 150, x + 10, 160],
        context_bbox=[x - 3, 140, x + 13, 170],
    )


def test_do_not_claim_a_closed_chain_when_the_arrow_covers_more():
    widths = ["1.00m", "3.65m", "2.00m", "3.00m", "2.00m"]
    figures = [figure(400, "30m", "Overall width")]
    figures.extend(figure(i * 24 + 100, w) for i, w in enumerate(widths + ["3.50m"] + widths[::-1]))
    items = [{**f, "extent_bbox": [80, 120, 530, 190]} for f in figures]
    checks.check_figures(items)
    with pytest.raises(ValueError, match="partial extent"):
        checks.check_figures([{**items[0], "value_mm": "10000", "printed": "10m"}, *items[1:]])
    with pytest.raises(ValueError, match="partial extent"):
        checks.check_figures([*items[:-1], {**items[-1], "value_mm": "1100", "printed": "1.10m"}])
    row = dict(
        sha256="0" * 64,
        engine="tesseract 5.0",
        outcome="partial",
        issues=["check_title_manually"],
        title=None,
        figures=items,
    )
    with pytest.raises(ValueError, match="flag"):
        checks.check_row(row)
    row["issues"].append("check_partial_extent")
    checks.check_row(row)
