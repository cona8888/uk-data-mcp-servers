"""Additional dimension controls. Use only printed units and explicit, aligned labels."""

import pytest
from test_dimensions import line
from test_section_dimensions import read

from uk_data_mcp.assurance.title_block import Word


@pytest.mark.parametrize(
    ("text", "kind", "mm"),
    [
        ("PCC HB Kerb 140mm Upstand", "height", "140"),
        ("PCC BN Dropped Kerb (27mm Upstand at vehicular crossings)", "height", "27"),
        ("HB2 KERB (185X215 22mm UPSTAND) (4m)", "height", "22"),
        ("2300mm mounting height.", "height", "2300"),
        ("1650mm). 2500mm mounting height.", "height", "2500"),
        ("Ø1250 PIPE x 1.6mm THK", "thickness", "1.6"),
        ("Stop lines are 250mm wide.", "width", "250"),
        ("125mm dia. traffic signal duct", "diameter", "125"),
        ("16mm dowel bars 900mm long", "length", "900"),
        ("Pile embedment into cap to be 65mm.", "depth", "65"),
        ("Pile cut-off level to be 350mm below top of pile cap level.", "depth", "350"),
        ("25mm thick fibreboard", "thickness", "25"),
        ("175mm thick GEN 2 CONCRETE", "thickness", "175"),
        ("50mm blinding", "thickness", "50"),
        ("525mm Dia Max Depth 2.4m", "diameter", "525"),
    ],
)
def test_read_actual_dimension_and_not_adjacent_number(text, kind, mm):
    [v] = read(text)
    assert v["kind"] == kind and v["value_mm"] == mm
    assert v["unit_basis"] == "value" and v["review_required"]
    assert v["context"] and v["label_bbox"]


@pytest.mark.parametrize(
    "text",
    [
        "Ø750 x 1.5 PIPE",
        "MINIMUM 75mm BLINDING",
        "Kerb 125mm Upstand minimum",
        "Max 200mm thick GEN 3",
        "2250mm mounting height approximately",
        "proposed 2.4 mounting height",
        "900mm maximum Dia Max Depth 1.5m",
        "Pile cut-off level to be 600mm",
        "65mm binder course with 25mm",
        "100mm thick concrete ±5mm",
        "min Ø300mm x 2.5mm pipe",
    ],
)
def test_unspecified_unit_qualified_or_incomplete_size_is_not_a_confirmed_value(text):
    assert not read(text)


def test_minimum_cover_not_confused_with_pipe_dimensions():
    values = read("A minimum cover of 600mm is required above the crown of a Ø700mm x 2.1mm pipe")
    assert [(v["kind"], v["value_mm"]) for v in values] == [
        ("diameter", "700"),
        ("thickness", "2.1"),
    ]


def test_both_layers_require_their_own_name_and_value():
    first = line("55mm Footway binder course with 28mm")
    second = line("Surface course", y=227)
    assert [(r["label"], r["value_mm"]) for r in read(first + second)] == [
        ("Binder course", "55"),
        ("Surface course", "28"),
    ]
    assert not read(first + line("Surface course", x=130, y=228))
    assert not read(first + line("Surface course minimum", y=228))
    [concrete] = read(line("Outline of 125mm") + line("Concrete surround", y=227))
    assert concrete["value_mm"] == "125" and "surround" in concrete["label"]


def test_pipe_trench_table_needs_two_complete_unit_headings_and_matching_rows():
    headers = line("Pipe diameter", x=100, y=100) + line("Trench width", x=211, y=100)
    units = line("'A' (mm)", x=111, y=112) + line("'B' (mm)", x=218, y=112)
    rows = (
        line("225", x=119, y=135)
        + line("630", x=227, y=135)
        + line("300", x=119, y=156)
        + line("720", x=227, y=156)
    )
    values = read(rows + headers + units)
    assert [v["value_mm"] for v in values] == ["225", "630", "300", "720"]
    assert {v["unit_basis"] for v in values} == {"table_heading"}
    assert all(v["unit_note"]["unit"] == "mm" and v["label_bbox"] for v in values)
    assert "225 mm pipe" in values[1]["context"]
    assert not read(headers + rows)
    assert not read(headers + units + rows[:-1])
    assert not read(headers + units + rows + line("MIN", x=137, y=156))


def test_access_section_requires_two_flanking_verges_and_a_general_unit_note():
    units = line("All dimensions are in metres", y=50)
    halves = [Word("VERGE", x - 10, 215, x + 10, 224) for x in (100, 440)]
    centre = line("PRIVATE MEANS OF ACCESS", x=225)
    nums = [
        Word(n, x - 8, 227, x + 8, 236) for n, x in zip(("1.00", "4.20", "1.25"), (100, 269, 440))
    ]
    values = read(halves + centre + nums + units)
    assert [v["value_mm"] for v in values] == ["1000", "4200", "1250"]
    assert all(v["unit_note"]["unit"] == "m" for v in values)
    assert not read(halves + centre + nums)
    assert not read(halves[:1] + centre + nums + units)
