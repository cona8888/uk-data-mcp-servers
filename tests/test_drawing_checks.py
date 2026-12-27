"""A second reading can challenge a value but cannot sign it off."""

import sys
from copy import deepcopy

import pytest

from examples import read_drawing
from uk_data_mcp.drawing_checks import paired_figures


def example():
    old = {"bbox": [259, 638, 266, 642], "value_mm": "2760", "page": 1}
    new = {"bbox": [258, 638, 266, 643], "value_mm": "2750"}
    return (
        {"sha256": "a" * 64, "dimensions": [old]},
        {"sha256": "a" * 64, "dimensions": [new], "page": 1},
    )


def test_compare_only_shared_ink_on_the_same_page():
    a, b = example()
    before = deepcopy((a, b))
    link = {"standard": 0, "bridge": 0, "disagree": True}
    assert paired_figures(a, b) == [link]
    assert before == (a, b)
    b["dimensions"][0]["value_mm"] = "2760.00"
    assert paired_figures(a, b) == [{**link, "disagree": False}]
    a["dimensions"][0]["page"] = 2
    assert paired_figures(a, b) == []
    for change in [{"sha256": "b" * 64}, {"page": 2}, {"sha256": None}]:
        with pytest.raises(ValueError, match="different"):
            paired_figures(a, {**b, **change})


@pytest.mark.parametrize(
    "box",
    [
        [10, 35, 20, 45],
        None,
        [],
        [0, 0, 999, 999],
        [258, -1, 266, 640],
        [259, 638, 259, 642],
        [259, 638, False, 642],
        [258, 641, 266, 645],
    ],
)
def test_no_link_for_a_bad_or_distant_box(box):
    a, b = example()
    b["dimensions"][0]["bbox"] = box
    assert paired_figures(a, b) == []


def test_repeated_readings_in_either_direction_are_ambiguous():
    a, b = example()
    for doc in (a, b):
        doc["dimensions"] *= 2
        assert paired_figures(a, b) == []
        doc["dimensions"].pop()
    b["dimensions"][0]["value_mm"] = "2.75e3"
    with pytest.raises(ValueError, match="millimetre"):
        paired_figures(a, b)


def test_command_flags_a_real_digit_conflict_and_keeps_inputs(monkeypatch, capsys):
    a, b = example()
    seen = []

    async def read(data, *, bridge):
        seen.append((data, bridge))
        return b if bridge else a

    monkeypatch.setattr(sys, "argv", ["example", "--compare"])
    monkeypatch.setattr(read_drawing, "source", lambda *_: b"one page")
    monkeypatch.setattr(read_drawing, "extract", read)
    monkeypatch.setattr(read_drawing, "show", lambda doc: None)
    read_drawing.main()
    text = capsys.readouterr().out
    assert "2760 mm" in text and "2750 mm" in text
    assert "Readings differ" in text and "Check the original" in text
    assert seen == [(b"one page", False), (b"one page", True)]


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [True, False])
async def test_cli_displays_partial_results_and_signals_failure(monkeypatch, capsys, fail):
    seen = []

    async def read(data, *, bridge):
        if bridge == fail:
            raise ValueError("Read stopped")
        return example()[bridge]

    monkeypatch.setattr(read_drawing, "extract", read)
    monkeypatch.setattr(read_drawing, "show", seen.append)
    with pytest.raises(ValueError, match="incomplete"):
        await read_drawing.compare_sheet(b"one page")
    assert seen == [example()[not fail]]
    assert "Read stopped" in capsys.readouterr().out
