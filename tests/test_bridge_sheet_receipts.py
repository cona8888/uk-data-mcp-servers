"""The offline comparison must fail closed on stale or incomplete results."""

import gzip
import json

import pytest

from scripts import compare_bridge_sheets as report


def test_fresh_widths_and_title_revisions_before_further_tuning():
    results = report.compute("heldout")
    groups = results["comparisons"]["carriageways"]
    main = groups["highways"]
    assert (main["sheets"], main["target_pages"], main["targets"]) == (116, 14, 247)
    assert [o["dimensions"] for o in main["observations"]] == [
        {"correct": 134, "unresolved": 113},
        {"correct": 193, "unresolved": 54},
    ]
    assert main["dimension_changes"]["gained"] == 59
    assert main["dimension_changes"]["lost"] == 0
    assert main["pair"]["after"] == 101
    assert main["pair"]["lost"] == 2
    assert main["drawing_id"]["lost"] == 6
    assert main["as_built"]["eligible"] == 0
    assert main["as_built"]["spurious"] == [0, 0]
    assert groups["a66_headroom"]["sheets"] == 12
    assert groups["a66_headroom"]["observations"][1]["dimensions"] == {
        "correct": 6,
        "unresolved": 1,
    }
    assert groups["a66_headroom"]["drawing_id"]["lost"] == 3
    assert results["readings"]["carriageways"]["lockthames"]["off_panel"] == 5


def test_initial_highway_evaluation_stays_separate_from_retests():
    results = report.compute("unseen")
    panels = results["comparisons"]["corridors"]
    highways = panels["highways"]
    assert (highways["sheets"], highways["targets"]) == (102, 176)
    assert [v["dimensions"] for v in highways["observations"]] == [
        {"correct": 86, "unresolved": 90},
        {"correct": 128, "unresolved": 48},
    ]
    assert highways["drawing_id"]["lost"] == 3
    assert highways["pair"]["after"] == 38
    assert highways["as_built"]["eligible"] == 0
    assert panels["other_status"]["as_built"]["eligible"] == 3
    for checks in results["exclusions"].values():
        assert checks == {
            "compound": {"positions": 6, "flagged": []},
            "invisible": {"positions": 1, "flagged": []},
        }


def test_rebuild_first_pass():
    data = report.trials()
    assert data["first_77"]["targets"] == 592
    assert data["development_77"]["drawing_id"]["after"] == 77
    assert data["next_100"]["drawing_id"]["lost"] == 7
    assert data["next_100"]["dimension_changes"]["lost"] == 7
    assert data["next_100"]["dimension_changes"]["gained"] == 12
    assert data["controls"]["shared"]["targets"] == 315
    assert data["controls"]["ferry"]["as_built"]["eligible"] == 26
    assert data["controls"]["railway"]["as_built"]["spurious"] == [0, 0]
    for mode in report.sheets.COQUET:
        assert [o["stamp_hits"] for o in data["controls"][mode]["observations"]] == [1, 18]


def test_reject_extra_members(tmp_path, monkeypatch):
    path = tmp_path / "one.json.gz"
    value = {"group": {"size": 3}}
    digest = report.pack(path, value)
    assert report.unpack(path, digest, {"group"}) == value
    for pin, members in [(digest, {"../group"}), ("0" * 64, {"group"})]:
        with pytest.raises(ValueError):
            report.unpack(path, pin, members)
    path.write_bytes(path.read_bytes() + gzip.compress(b""))
    with pytest.raises(ValueError):
        report.unpack(path, report.digest(path.read_bytes()), {"group"})
    path.write_bytes(gzip.compress(report.c.compact(value)))
    monkeypatch.setattr(report, "MAX_JSON", 3)
    with pytest.raises(ValueError):
        report.unpack(path, report.digest(path.read_bytes()), {"group"})


def test_different_reader_or_missing_sheet():
    report.sheets.check_selection()
    case = "field"
    side = "sections"
    path = report.STUDY / f"trials-{side}.json.gz"
    data = json.loads(gzip.decompress(path.read_bytes()))[case]
    with pytest.raises(ValueError):
        report.panel(data, case, "microfilm")
    rows = report.panel(data, case, side)
    del rows[next(iter(rows))]
    with pytest.raises(ValueError):
        report.panel(data, case, side)


def test_flag_changed_summary_and_missing_visual_check():
    case = "approach"
    side = "sections"
    path = report.STUDY / f"trials-{side}.json.gz"
    data = json.loads(gzip.decompress(path.read_bytes()))
    rows = report.panel(data[case], case, side)
    review = data["review"][case]
    with pytest.raises(ValueError):
        report.reviewed({case: rows}, {})
    assert report.reviewed({case: rows}, {case: review})[case]["exceptions"] == {"unit": 1}
    key = next(iter(review["pages"]))
    rows[key]["readings"][0]["value_mm"] = "1"
    with pytest.raises(ValueError):
        report.reviewed({case: rows}, {case: review})
    data[case]["sets"][case]["summary"]["returned"] = 0
    with pytest.raises(ValueError):
        report.panel(data[case], case, side)
