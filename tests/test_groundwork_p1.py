"""Groundwork 1.1 regression and end-to-end evidence tests. No live requests."""

import copy
import csv
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from pyproj import Geod
from starlette.testclient import TestClient
from study_examples import SITE, index_page, linked_report, observation, rebuild

from uk_data_mcp.adapters.environment import hydrology_readings
from uk_data_mcp.civil_coverage import civil_coverage
from uk_data_mcp.deskstudy import _source_id, build_desk_study
from uk_data_mcp.geo import bbox_around
from uk_data_mcp.groundwater import history_summary, station_scope, valid_series
from uk_data_mcp.reporting import export_csv, prepare_report, render_html, render_markdown
from uk_data_mcp.results import envelope
from uk_data_mcp.study_snapshot import evidence_checksum
from uk_data_mcp.transport import DataAccessError, FetchResult, HttpClient
from uk_data_mcp.webapp import create_app

GEOD = Geod(ellps="WGS84")
ROOT = Path(__file__).resolve().parents[1]
SOBI = "onshoreboreholeindex"
BBOX = bbox_around(SITE["latitude"], SITE["longitude"], 1)


def point(key, distance):
    lon, lat, _ = GEOD.fwd(SITE["longitude"], SITE["latitude"], 0, distance)
    return {
        "id": key,
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {"precision": "± 10 METRES", "length": 4},
    }


def response(tool, args, rows=None, total=None, continuation=None, metadata=None):
    return envelope(
        _source_id(tool, args),
        rows or [],
        query=args.copy(),
        total=total,
        metadata=metadata,
        next_page=continuation,
        truncated=bool(continuation),
        requests=[
            FetchResult(
                data={},
                url="https://example.test/items",
                retrieved_at="2026-12-22T12:00:00Z",
                sha256="a" * 64,
            )
        ],
    )


@pytest.mark.asyncio
async def test_wide_plus_adaptive_widening_continuation_provenance_and_budget():
    calls = []
    tiny = bbox_around(SITE["latitude"], SITE["longitude"], 0.1)
    medium = bbox_around(SITE["latitude"], SITE["longitude"], 0.2)

    async def call(tool, args):
        if args.get("collection") != SOBI:
            return response(tool, args)
        calls.append((args["bbox"], args["offset"]))
        if args["bbox"] == BBOX:
            return response(tool, args, [point(1, 190), point(2, 1000.04)], 8, {"offset": 2})
        if args["bbox"] == tiny:
            return response(tool, args, total=0)
        if not args["offset"]:
            return response(tool, args, [point(1, 190), point(3, 180)], 4, {"offset": 2})
        return response(tool, args, [point(4, 160), point(5, 150)], 4)

    report = await build_desk_study(call, **SITE, max_borehole_pages=1, limit_per_source=2)
    assert calls == [(BBOX, 0), (tiny, 0), (medium, 0), (medium, 2)]
    assert prepare_report(report) == report
    records = report["investigations"]
    assert [r["provider_id"] for r in records] == ["5", "4", "3", "1", "2"]
    assert records[-2]["duplicate_records"] == 1 and len(records[-2]["evidence_ids"]) == 2
    assert records[-1]["distance_m"] == 1000.0 and records[-1]["within_radius"] is False
    coverage = report["index_coverage"][0]
    assert coverage["box_percent_retrieved"] == 62.5
    assert coverage["nearby_added"] == 3 and coverage["within_radius"] == 4
    assert coverage["outside_radius"] == coverage["boundary_sensitive"] == 1
    assert coverage["nearest_retrieved_m"] == 150
    assert report["summary"]["incomplete_query_count"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "radius,budget,expected", [(0.1, 5, 1), (0.15, 5, 2), (1, 0, 1), (1, 1, 2)]
)
async def test_nearby_never_repeats_wide_search_or_exceeds_limit(radius, budget, expected):
    calls = []

    async def call(tool, args):
        if args.get("collection") != SOBI:
            return response(tool, args)
        calls.append(args["bbox"])
        if len(calls) == 1:
            return response(tool, args, [point(1, 35)], total=22, continuation={"offset": 1})
        return response(tool, args, total=0)

    report = await build_desk_study(
        call, **SITE, radius_km=radius, max_borehole_pages=1, max_nearby_pages=budget
    )
    assert len(calls) == len(set(map(tuple, calls))) == expected
    assert prepare_report(report) == report


@pytest.mark.asyncio
async def test_nearby_failure_does_not_erase_wide_search():
    async def call(tool, args):
        if args.get("collection") == SOBI:
            if args["bbox"] != BBOX:
                raise DataAccessError("Endpoint unavailable", code="timeout")
            return response(tool, args, [point(1, 450)], total=18, continuation={"offset": 1})
        return response(tool, args)

    report = await build_desk_study(call, **SITE, max_borehole_pages=1)
    assert prepare_report(report)["summary"]["failed_query_count"] == 1
    assert report["index_coverage"][0]["retrieved"] == 1
    assert report["status"] == "partial"


def test_duplicate_with_conflicting_location_is_not_silently_ranked_first():
    first = index_page([point(1, 50)], total=2, next_page={"offset": 1})
    first["pagination_followed"] = True
    final = index_page([point(1, 200)], total=2, offset=1, seq=2)
    report = rebuild([first, final])
    record = prepare_report(report)["investigations"][0]
    assert record["position_conflict"] and record["distance_m"] is None
    assert report["index_coverage"][0]["position_unknown"] == 1
    assert report["index_coverage"][0]["nearest_retrieved_m"] is None


def test_coverage_unknown_for_unidentified_rows_and_no_inferred_positions():
    report = rebuild(
        [index_page([{"properties": {"easting": 397000, "northing": 283455}}], total=1)]
    )
    info = prepare_report(report)["index_coverage"][0]
    assert info["position_unknown"] == info["precision_unknown"] == 1
    assert info["box_percent_retrieved"] is None


def station(key, d, series, **kwargs):
    xy = point(1, d)["geometry"]["coordinates"]
    return {
        "notation": key,
        "lat": xy[1],
        "long": xy[0],
        "label": "Water " + key,
        "measures": [{"notation": s, "parameterName": "GroundwaterLevel"} for s in series],
        **kwargs,
    }


def description(key="gw", sid="near", **kwargs):
    return {
        "notation": key,
        "station": {"notation": sid},
        "unitName": "mAOD",
        "parameterName": "GroundwaterLevel",
        "qualifier": "Groundwater Dipped",
        **kwargs,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("fail_history", [False, True])
async def test_station_scope_precedes_budget_and_history_keeps_latest(fail_history):
    stations = [
        station("far", 1000.04, ["far1"]),
        station("next", 860, ["next1"]),
        station("near", 222, ["gw"], aquifer={"label": "Aquifer A"}, screenInterval="11 to 15 m"),
        {"notation": "none", "measures": [{"notation": "unknown"}]},
    ]
    calls = []

    async def call(tool, args):
        if tool == "hydrology_stations":
            return response(tool, args, stations)
        if tool == "hydrology_readings":
            calls.append(args)
            if args.get("history_days"):
                if fail_history:
                    raise DataAccessError("Unavailable", code="timeout")
                result = response(
                    tool,
                    args,
                    [observation("gw", 123, "2026-12-02", "Good")],
                    metadata={"measure": description()},
                )
                result["query"].update(start_date="2025-12-23", end_date="2026-12-22")
                return result
            return response(tool, args, [observation("gw")], metadata={"measure": description()})
        return response(tool, args)

    report = await build_desk_study(call, **SITE, max_groundwater_measures=1)
    assert prepare_report(report) == report
    assert [args["measure_id"] for args in calls] == ["gw", "gw"]
    assert calls[-1] == {"measure_id": "gw", "history_days": 365, "limit": 400}
    g = report["groundwater"][0]
    assert g["readings"][0]["value"] == 115.2
    assert g["reliability"]["distance_m"] == 222
    assert (
        g["reliability"]["aquifer"] == "Aquifer A"
        and g["reliability"]["screen_interval"] == "11 to 15 m"
    )
    assert any("90 days" in message for message in g["reliability"]["flags"])
    assert report["groundwater_stations"][0]["within_radius"] is False
    assert report["groundwater_stations"][-1]["within_radius"] is None
    if fail_history:
        assert g["history"] is None and report["summary"]["failed_query_count"] == 1
    else:
        assert g["history"]["bands"]["Good"]["seasons"]["Winter"]["max"] == 123


def test_conflicting_or_shared_ids_cannot_be_assigned_to_a_station():
    a = station("a", 3, ["shared", "bad", "other"])
    b = station("b", 10, ["shared"])
    a["measures"][1]["@id"] = "https://environment.data.gov.uk/hydrology/id/measures/wrong"
    a["measures"][2]["observedProperty"] = "rainfall"
    missing = station("x", 2, ["x"])
    missing.pop("notation")
    rows, selected = station_scope([a, b, missing], {**SITE, "radius_km": 1})
    assert not selected and rows[0]["invalid_references"] == 1
    assert rows[0]["ambiguous_ids"] == ["shared", "other"]
    assert "missing" in rows[2]["scope"]


@pytest.mark.parametrize(
    "change",
    [
        lambda m, r: m.pop("notation"),
        lambda m, r: m.update(station={"notation": "other"}),
        lambda m, r: m["station"].update(lat=53.0),
        lambda m, r: m.update(observedProperty="rainfall"),
        lambda m, r: r.update(measure={"notation": "other"}),
        lambda m, r: r.pop("measure"),
        lambda m, r: r.update(unitName="mASD"),
    ],
)
def test_returned_water_measure_must_be_consistent(change):
    m, r = description(), observation("gw")
    change(m, r)
    result = {"metadata": {"measure": m}, "data": [r]}
    assert not valid_series(result, "gw", station("near", 50, ["gw"]))


def test_history_excludes_incompatible_dates_values_flags_and_duplicate_times():
    history = linked_report(historic=True)["evidence"][-1]
    raw = history["result"]["data"]
    raw.extend(
        [
            observation(day="2026-04-03", quality="Estimated"),
            observation(day="2026-04-04", quality="Missing"),
            observation(day="2026-04-05", value=None),
            observation(day="2026-04-05"),
            observation(day="2026-04-06", value=False),
            observation(day="2025-05-01"),
            observation(day="2027-01-01"),
            observation(day="invalid"),
        ]
    )
    summary = history_summary(history)
    assert summary["excluded"] == 8
    assert summary["bands"]["Good"]["count"] == summary["bands"]["Unchecked"]["count"] == 1
    assert summary["bands"]["Good"]["seasons"]["Spring"]["min"] is None
    history["result"]["metadata"]["measure"]["unitName"] = "mASD"
    assert history_summary(history)["excluded"] == len(raw)


@pytest.mark.asyncio
@pytest.mark.parametrize("qualifier", ["Groundwater Logged", "Groundwater Dipped"])
async def test_history_adapter_inclusive_dates_and_sampling(qualifier):
    urls = []

    def handler(request):
        urls.append(request.url)
        data = (
            []
            if request.url.path.endswith("/readings.json")
            else [description(qualifier=qualifier)]
        )
        return httpx.Response(200, json={"items": data})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as raw:
        client = HttpClient(client=raw, rate_interval=0)
        result = await hydrology_readings(client, "gw", limit=400, history_days=1)
    params = urls[-1].params
    assert "latest" not in params
    assert params["mineq-date"] == params["maxeq-date"] == result["retrieved_at_utc"][:10]
    assert params.get("time") == ("09:00:00" if "Logged" in qualifier else None)
    assert result["metadata"]["observation_type"] == "history"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs",
    [
        {"history_days": -1},
        {"history_days": 367},
        {"history_days": True},
        {"history_days": 1, "metadata_only": True},
        {"limit": 101},
        {"limit": 401, "history_days": 366},
    ],
)
async def test_history_budget_checked_before_requests(kwargs):
    with pytest.raises(ValueError):
        await hydrology_readings(None, "gw", **kwargs)


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r["investigations"][0].update(depth_m=10),
        lambda r: r["investigations"][0].update(within_radius=True),
        lambda r: r["investigations"][0]["links"].clear(),
        lambda r: r["investigations"].clear(),
        lambda r: r["index_coverage"][0].update(box_percent_retrieved=100),
        lambda r: r["groundwater_stations"][0].update(scope="outside radius"),
        lambda r: r["groundwater"][0]["readings"][0].update(quality="Good"),
        lambda r: r["groundwater"][0]["history"]["bands"]["Good"].update(max=55),
        lambda r: r["groundwater"][0]["reliability"].update(aquifer="Unrecorded claim"),
        lambda r: r["gaps"][0].update(priority="low"),
        lambda r: r["gaps"][0].update(status="closed", notes="  "),
        lambda r: r["gaps"][1]["actions"].clear(),
        lambda r: r["warnings"].clear(),
        lambda r: r["evidence"][0]["result"]["source"]["licence"].update(name="Other"),
        lambda r: r["evidence"][0]["result"]["data"][0]["properties"].update(length=55),
        lambda r: r["site"].update(longitude=-1.0),
        lambda r: r.pop("request_limits"),
        lambda r: r.pop("evidence_sha256"),
        lambda r: r.update(schema_version="1.0"),
        lambda r: r["design_parameters"]["soil_stiffness_MPa"].update(value=False),
    ],
)
def test_all_export_routes_reject_inconsistent_studies(change):
    r = linked_report(historic=True)
    change(r)
    for export in (prepare_report, render_html, render_markdown, export_csv):
        with pytest.raises(ValueError):
            export(r)


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r["evidence"][0]["result"]["provenance"].clear(),
        lambda r: r["evidence"][-1]["result"]["query"].update(start_date="2025-11-01"),
        lambda r: r["evidence"][-1]["result"]["query"].update(time="09:00:00"),
        lambda r: r["evidence"][-1]["result"]["query"].update(end_date="2025-10-29"),
        lambda r: r["evidence"][0]["result"]["pagination"].update(returned=0),
        lambda r: r["evidence"][0]["result"]["query"].update(limit=2),
        lambda r: r["evidence"][0]["result"].update(source_id="ea_flood"),
        lambda r: r["evidence"][0].update(pagination_followed=True),
        lambda r: r["evidence"][2]["result"]["data"][0]["measure"].update(notation="other"),
        lambda r: r["evidence"][2]["result"]["metadata"]["measure"].update(notation="other"),
        lambda r: r["evidence"][2]["result"]["metadata"]["measure"]["station"].update(
            notation="other"
        ),
    ],
)
def test_independent_checks_even_if_snapshot_digest_updated(change):
    r = linked_report(historic=True)
    change(r)
    r["evidence_sha256"] = evidence_checksum(r)
    with pytest.raises(ValueError):
        prepare_report(r)


def test_digest_accepts_json_number_round_trip_but_detects_evidence_only_edits():
    r = linked_report(historic=True)
    r["site"]["radius_km"] = 1
    r["summary"]["open_gap_count"] = 471
    r["gaps"][1].update(status="closed", notes="Drawing A checked by reviewer")
    r["investigations"][0]["review"].update(status="relevant", notes="Record located")
    saved = prepare_report(json.loads(json.dumps(r)))
    assert saved["summary"]["open_gap_count"] == len(r["gaps"]) - 1
    assert saved["investigations"][0]["review"]["notes"] == "Record located"
    assert saved["evidence_sha256"] == r["evidence_sha256"]
    r["evidence"][0]["result"]["data"][0].update(note="Edited note")
    with pytest.raises(ValueError, match="changed since collection"):
        prepare_report(r)


def test_saved_study_web_validation_and_downloads_use_the_same_rules():
    report = linked_report(historic=True)
    damaged = copy.deepcopy(report)
    damaged["groundwater"][0]["readings"][0]["value"] = 998
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        for endpoint in (
            "validate-report",
            "export/report",
            "export/investigations",
            "export/gaps",
        ):
            response = client.post("/api/" + endpoint, json=report)
            assert response.status_code == 200
            if endpoint in ("export/investigations", "export/gaps"):
                assert response.content.startswith(b"\xef\xbb\xbf")
                assert "\r\r\n" not in response.text
            bad = client.post("/api/" + endpoint, json=damaged)
            assert bad.status_code == 400 and "groundwater" in bad.json()["error"]
        raw = json.dumps(report).replace(
            '{"schema_version"', '{"kind":"other", "schema_version"', 1
        )
        assert (
            client.post(
                "/api/validate-report", content=raw, headers={"Content-Type": "application/json"}
            ).status_code
            == 400
        )


def test_dated_v1_examples_must_also_match_their_evidence():
    for path in (
        "src/uk_data_mcp/demo_desk_study.json",
        "examples/leeds_small_house_example_2026-10-29.json",
        "examples/birmingham_desk_study.json",
    ):
        r = json.loads((ROOT / path).read_text(encoding="utf8"))
        assert prepare_report(r) == r
        r["investigations"][0]["depth_m"] = 999
        with pytest.raises(ValueError, match="investigations"):
            render_html(r)


def test_legacy_console_and_unicode_path_produce_readable_exports(tmp_path):
    dest = tmp_path / "공학 study"
    args = [
        sys.executable,
        "-m",
        "uk_data_mcp",
        "report",
        "--input",
        str(ROOT / "src/uk_data_mcp/demo_groundwork_1_1.json"),
        "--output-dir",
        str(dest),
    ]
    result = subprocess.run(
        args, capture_output=True, env={**os.environ, "PYTHONIOENCODING": "ascii"}, check=True
    )
    receipt = json.loads(result.stdout)
    assert receipt["output_directory"] == str(dest.resolve())
    assert len(receipt["files"]) == 5
    saved = json.loads((dest / "desk-study.json").read_text(encoding="utf-8"))
    assert prepare_report(saved) == saved
    for name, rows in [("investigations", "investigations"), ("gi-gaps", "gaps")]:
        data = (dest / (name + ".csv")).read_bytes()
        assert b"\r\r\n" not in data
        assert len(list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))) == 1 + len(
            saved[rows]
        )
    html = (dest / "desk-study.html").read_text(encoding="utf8")
    md = (dest / "desk-study.md").read_text(encoding="utf8")
    assert "2026-03, 2026-04, 2026-12" in html and "2026-03, 2026-04, 2026-12" in md
    for token in (
        "168.7",
        "200.7",
        "129.38",
        "Unchecked",
        "Winter",
        "2.13%",
        "Aquifer unconfirmed",
    ):
        assert token in html and token in md


def test_coverage_language_and_country_boundaries():
    for query in ("groundwater level", "ground water level", "water table"):
        first = civil_coverage(query, "England")["data"][0]["next_call"]
        assert first["tool"] == "hydrology_stations"
        assert first["arguments"]["observed_property"] == "groundwaterLevel"
        for nation in ("Wales", "Scotland", "Northern Ireland"):
            assert civil_coverage(query, nation)["data"][0]["next_call"] is None
    for query in ("desk-study", "GI gap planner", "ground investigation"):
        call = civil_coverage(query, "Wales")["data"][0]["next_call"]
        assert call["tool"] == "desk_study" and call["arguments"]["nation"] == "Wales"
    assert civil_coverage("water level")["data"][0]["next_call"] is None
    assert (
        civil_coverage("water leakage", "England")["data"][0]["next_call"]["tool"]
        == "company_leakage"
    )


def test_rerun_receipt_includes_real_application_membership_and_budget_control():
    from scripts.replay_sobi import load_receipt, summarise

    groups, manifest = load_receipt(ROOT / "docs/validation/sobi-p1-2026-12-22")
    results = {r["plan"]: r for r in summarise(groups, manifest) if r["phase"] == "all"}
    assert len(groups) == 16 and manifest["control"]["sobi_omitted"]
    assert (results["outer3"]["hits"], results["matched"]["hits"], results["p1"]["hits"]) == (
        1,
        3,
        16,
    )
    assert results["p1"]["inside_100"] == results["index"]["inside_100"] == 53
    assert results["p1"]["inside_1000"] == 485
    assert sum(len(s["nearby_pages"]) for s in manifest["cases"].values()) == 25
    assert all(
        d <= 1000 for s in manifest["cases"].values() for d in s["groundwater_series_offsets_m"]
    )


def test_source_geometry_boxes_portable_but_material_shifts_are_rejected():
    saved = linked_report()
    for delta, accepted in [(1e-14, True), (0.0001, False)]:
        r = copy.deepcopy(saved)
        r["site"]["bgs_bbox_crs84"][0] += delta
        r["evidence"][0]["arguments"]["bbox"][0] += delta
        r["evidence_sha256"] = evidence_checksum(r)
        if accepted:
            assert prepare_report(r) == r
        else:
            with pytest.raises(ValueError):
                prepare_report(r)


def test_archived_leeds_uses_the_source_rock_label_for_whitespace_descriptions():
    path = ROOT / "examples/leeds_small_house_example_2026-10-29.json"
    saved = json.loads(path.read_text(encoding="utf8"))
    assert "CLAY, SILT AND SAND (rock_d)" in render_html(saved)
