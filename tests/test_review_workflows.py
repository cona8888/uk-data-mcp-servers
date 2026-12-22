"""Offline regression checks for the review tools. No live requests or edited evidence saved."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import check_groundwork as check
from scripts import collect_sobi as collect
from scripts import replay_sobi as replay

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def demo():
    return json.loads((ROOT / "src/uk_data_mcp/demo_desk_study.json").read_text(encoding="utf-8"))


def test_human_review_is_preserved_and_coverage_is_separate(demo):
    demo["investigations"][0]["review"] = {"status": "needs_review", "notes": "Check scan"}
    demo["gaps"][0].update(status="closed", notes="Local workflow note")
    saved = copy.deepcopy(demo)
    result = check.inspect_study(demo)
    assert demo == saved
    assert not result["issues"]
    assert result["retrieval"] == "partial"
    assert result["groundwater_series"][0]["within_radius"] is True


def test_leeds_exports_both_sides_of_the_radius():
    path = ROOT / "examples/leeds_small_house_example_2026-10-29.json"
    result = check.inspect_study(json.loads(path.read_text(encoding="utf-8")))
    assert result["candidate_positions"] == {"inside": 10, "outside": 10, "unknown": 0}
    assert result["incomplete_queries"] == 2
    assert not result["issues"]


@pytest.mark.parametrize(
    ("change", "issue"),
    [
        (lambda r: r["site"].update(latitude=55), "search box"),
        (lambda r: r["site"].update(nation="Scotland"), "England-specific"),
        (lambda r: r["investigations"][0].update(depth_m=None), "investigations"),
        (lambda r: r["investigations"][0].update(within_radius=False), "investigations"),
        (lambda r: r["groundwater"][0]["readings"][0].update(value=None), "groundwater"),
        (lambda r: r["groundwater"][0]["readings"][0].update(quality="changed"), "groundwater"),
        (lambda r: r["groundwater"][0]["measure"].update(unitName="changed"), "groundwater"),
        (lambda r: r["evidence"][0]["result"].update(provenance=[]), "provenance"),
        (lambda r: r["evidence"][0]["result"]["query"].update(limit=4), "query differs"),
        (lambda r: r["gaps"][0].update(status="closed", notes=" "), "review note"),
        (lambda r: r["gaps"].pop(), "gaps"),
        (lambda r: r["warnings"].clear(), "warnings"),
    ],
)
def test_inconsistent_fields_are_reported(demo, change, issue):
    change(demo)
    assert any(issue in item for item in check.inspect_study(demo)["issues"])


def test_measure_identity_checked_even_if_copied_reading_also_changed(demo):
    demo["evidence"][-1]["result"]["data"][0]["measure"] = {"@id": "other"}
    demo["groundwater"][0]["readings"][0]["measure"] = {"@id": "other"}
    assert any("series IDs" in issue for issue in check.inspect_study(demo)["issues"])


def test_cli_rejects_malformed_input_without_echoing_it(tmp_path):
    path = tmp_path / "bad-study.json"
    path.write_text('{"private-material":"omitted", "a":1, "a":2}', encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/check_groundwork.py"), str(path)],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2
    assert b"private-material" not in result.stderr + result.stdout


def test_offline_reference_totals_and_equal_budgets():
    groups, manifest = replay.load_receipt()
    table = {(s["phase"], s["plan"]): s for s in replay.summarise(groups, manifest)}
    expected = {
        "index": (10293, 16, 53, 8731),
        "outer3": (471, 1, 6, 386),
        "focus3": (377, 11, 48, 321),
        "outer4": (621, 3, 6, 504),
        "focus4": (524, 11, 48, 439),
    }
    for plan, totals in expected.items():
        s = table["all", plan]
        assert s["scorable"] == s["sites_with_match"] == s["sites"] == 16
        assert (s["rows"], s["hits"], s["inside_100"], s["inside_1000"]) == totals
    assert table["repeat", "outer3"]["hits"] == 0
    assert table["repeat", "focus3"]["hits"] == 5
    assert table["all", "index"]["edge_1000"] == 269
    assert table["all", "index"]["clear_100"] == 39
    assert manifest["control"]["sobi_omitted"] is True
    studies = [*manifest["cases"].values(), manifest["control"]]
    assert sum(s["queries"] for s in studies) == 164
    assert sum(len(s["errors"]) for s in studies) == 3
    assert all(s["unknown_design_fields"] == 7 for s in studies)


def test_empty_circle_ties_boundary_and_overlap():
    row = dict(offset_m=100.0, outer_page=1, inner_page=1, precision_m=None)
    assert replay.metrics([], "focus3")["nearest_hit"] is None
    assert replay.metrics([{**row, "offset_m": 1001}], "outer3")["nearest_hit"] is None
    tied = [{**row, "inner_page": 0, "outer_page": 4}, row]
    result = replay.metrics(tied, "focus3")
    assert result["nearest_hit"] is True
    assert result["rows"] == result["inside_100"] == 1
    assert result["clear_100"] == 0
    assert replay.metrics(tied, "index")["rows"] == 2


def test_changed_offsets_rejected_and_windows_line_endings_supported(tmp_path):
    raw = (replay.RECEIPT / "offsets.csv").read_bytes().replace(b"\r\n", b"\n")
    (tmp_path / "receipt.json").write_bytes((replay.RECEIPT / "receipt.json").read_bytes())
    csv_path = tmp_path / "offsets.csv"
    csv_path.write_bytes(raw.replace(b"\n", b"\r\n"))
    assert len(replay.load_receipt(tmp_path)[0]) == 16
    csv_path.write_bytes(raw[:-8])
    with pytest.raises(ValueError, match="SHA-256"):
        replay.load_receipt(tmp_path)


def test_collection_rejects_drift_and_duplicate_ids():
    bbox = [-2, 52, -1, 53]
    feature = {
        "id": 1,
        "geometry": {"type": "Point", "coordinates": [-1.5, 52.5]},
        "properties": {"precision": "± 10 METRES"},
    }
    document = {"numberMatched": 1, "numberReturned": 1, "features": [feature]}
    points = collect.reference([{"data": document}], bbox)
    request = {
        "query": {
            "collection": collect.INDEX,
            "bbox": bbox,
            "limit": 10,
            "offset": 0,
            "include_geometry": True,
        },
        "status": "ok",
        "pagination": {"total_reported_by_provider": 1},
        "data": [feature],
    }
    assert collect.members(request, points, bbox, 0, 1) == {"1"}
    feature["geometry"]["coordinates"][0] = -1.6
    with pytest.raises(ValueError, match="position"):
        collect.members(request, points, bbox, 0, 1)
    document.update(numberMatched=2, numberReturned=2, features=[feature, feature])
    with pytest.raises(ValueError, match="Duplicate"):
        collect.reference([{"data": document}], bbox)


def test_reference_does_not_score_a_failed_or_truncated_page():
    for total in (None, 1, 4001):
        page = {"data": {"numberMatched": total, "features": [], "numberReturned": 0}}
        with pytest.raises(ValueError):
            collect.reference([page], [-2, 52, -1, 53])


def test_nominal_edge_is_separate_from_precision_check():
    edge = dict(offset_m=1000.0, outer_page=1, inner_page=0, precision_m=10)
    result = replay.metrics([edge], "outer3")
    assert result["inside_1000"] == result["edge_1000"] == 1
    assert result["clear_1000"] == 0
