"""Offline consistency check for a Groundwork 1.0 JSON file. Never edits a study."""

import argparse
import json
import sys
from pathlib import Path

from pyproj import Geod

from uk_data_mcp.deskstudy import assemble_report
from uk_data_mcp.json_safety import loads_json
from uk_data_mcp.reporting import prepare_report

GEOD = Geod(ellps="WGS84")


def without_edits(records, edits):
    return [{k: v for k, v in row.items() if k not in edits} for row in records]


def series_ids(value):
    if isinstance(value, str):
        value = {"@id": value}
    if not isinstance(value, dict):
        return set()
    return {
        value[k].rstrip("/").rsplit("/", 1)[-1]
        for k in ("notation", "@id")
        if isinstance(value.get(k), str) and value[k]
    }


def water_checks(study, issues):
    """Cross-check the measurement IDs and show nominal offsets separately from retrieval."""
    site = study["site"]
    stations = {}
    for entry in study["evidence"]:
        if entry["tool"] != "hydrology_stations" or entry["status"] == "error":
            continue
        for station in entry["result"]["data"]:
            series = station.get("measures", [])
            for item in series if isinstance(series, list) else [series]:
                for key in series_ids(item):
                    stations.setdefault(key, []).append(station)
    output = []
    for row in study["groundwater"]:
        if row["status"] == "error":
            continue
        key = row["measure_id"]
        refs = [row["measure"], *(r.get("measure") for r in row["readings"])]
        if any(series_ids(ref) != {key} for ref in refs):
            issues.append(f"{row['evidence_id']} has missing or different groundwater series IDs")
        matches = stations.get(key, [])
        offset = None
        if len(matches) == 1:
            station = matches[0]
            station_ids = series_ids(station)
            if len(station_ids) != 1 or station_ids != series_ids(row["measure"].get("station")):
                issues.append(f"{row['evidence_id']} lacks a consistent station ID")
            lon, lat = station.get("long"), station.get("lat")
            if (
                type(lon) in (int, float)
                and type(lat) in (int, float)
                and -180 <= lon <= 180
                and -90 <= lat <= 90
            ):
                offset = GEOD.inv(site["longitude"], site["latitude"], lon, lat)[2]
        if offset is None:
            issues.append(f"{row['evidence_id']} lacks one unambiguous station position")
        output.append(
            {
                "evidence": row["evidence_id"],
                "offset_m": None if offset is None else round(offset, 1),
                "within_radius": None if offset is None else offset <= site["radius_km"] * 1000,
            }
        )
    return output


def inspect_study(raw):
    study = prepare_report(raw)
    site = study["site"]
    request = {key: site[key] for key in ("latitude", "longitude", "radius_km", "nation")}
    request.update(
        {k: study["project"][k] for k in ("project_name", "development_type", "works_description")}
    )
    request.update(
        {
            k: study["request_limits"][k]
            for k in ("limit_per_source", "max_borehole_pages", "max_groundwater_measures")
        }
    )
    rebuilt = assemble_report(
        study["evidence"], request, study["omitted_queries"], study["generated_at_utc"]
    )
    issues = []
    if site.get("bgs_bbox_crs84") != rebuilt["site"]["bgs_bbox_crs84"]:
        issues.append("Site and stored BGS search box disagree")
    for entry in study["evidence"]:
        args, result = entry["arguments"], entry["result"]
        if (
            entry["tool"]
            in {
                "ea_floods",
                "ea_stations",
                "hydrology_stations",
                "hydrology_readings",
                "planning_entities",
            }
            and site["nation"] != "England"
        ):
            issues.append(f"{entry['id']} is an England-specific query outside declared coverage")
        if (
            entry["tool"] == "bgs_features"
            and site["nation"] == "Northern Ireland"
            and (
                args.get("collection")
                in {"onshoreboreholeindex", "agsboreholeindex", "landslideindex"}
            )
        ):
            issues.append(f"{entry['id']} uses a GB index for Northern Ireland")
        if ("bbox" in args and args["bbox"] != rebuilt["site"]["bgs_bbox_crs84"]) or any(
            k in args and args[k] != site[k] for k in ("latitude", "longitude", "radius_km")
        ):
            issues.append(f"{entry['id']} location differs from the site")
        if entry["status"] != "error":
            if not (
                result["source"].get("licence")
                and result.get("retrieved_at_utc")
                and result.get("provenance")
            ):
                issues.append(f"{entry['id']} lacks provenance, licence or retrieval time")
            if any(result.get("query", {}).get(k) != v for k, v in args.items()):
                issues.append(f"{entry['id']} query differs from the saved request")
    for key, edits in (
        ("investigations", {"review"}),
        ("groundwater", set()),
        ("gaps", {"status", "notes"}),
    ):
        if without_edits(study[key], edits) != without_edits(rebuilt[key], edits):
            issues.append(f"{key} differ from the register rebuilt from evidence")
    if study["warnings"] != rebuilt["warnings"]:
        issues.append("Study warnings differ from the current rules")
    for gap in study["gaps"]:
        if gap.get("status") == "closed" and not gap.get("notes", "").strip():
            issues.append("A closed GI task needs a review note")
    offsets = water_checks(study, issues)
    markers = [r.get("within_radius") for r in rebuilt["investigations"]]
    return {
        "consistency": "review_required" if issues else "no_discrepancy_detected",
        "retrieval": study["status"],
        "failed_queries": study["summary"]["failed_query_count"],
        "incomplete_queries": study["summary"]["incomplete_query_count"],
        "omission_notes": len(study["omitted_queries"]),
        "candidate_positions": {
            "inside": sum(v is True for v in markers),
            "outside": sum(v is False for v in markers),
            "unknown": markers.count(None),
        },
        "groundwater_series": offsets,
        "issues": issues,
        "scope": "Local consistency only. Check sources, positional uncertainty and omissions. "
        "No authentication, site assessment or engineering approval.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Saved Groundwork study JSON")
    args = parser.parse_args()
    try:
        with args.input.open("rb") as stream:
            raw = stream.read(10_000_001)
        if len(raw) > 10_000_000:
            raise ValueError("Oversize study")
        result = inspect_study(loads_json(raw))
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        print(
            "Cannot check this file. Use a readable Groundwork 1.0 JSON file up to 10 MB "
            "and a matching software revision.",
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(bool(result["issues"]))


if __name__ == "__main__":
    sys.exit(main())
