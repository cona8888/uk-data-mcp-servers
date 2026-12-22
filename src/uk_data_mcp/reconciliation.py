"""Offline reconciliation of a saved study with the evidence it carries."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timedelta
from math import isclose

from .deskstudy import INDEXES, _source_id, assemble_report
from .geo import bbox_around
from .groundwater import ea_id, station_scope, valid_series
from .proximity import NEARBY_KM, offset_m
from .study_snapshot import canonical, evidence_checksum

_TOPICS = {
    "ea_floods": "current_flood_warnings",
    "ea_stations": "surface_water_stations",
    "hydrology_stations": "groundwater_stations",
    "planning_entities": "planning_authority",
    "onshoreboreholeindex": "historic_investigations",
    "agsboreholeindex": "historic_investigations",
    "bgsgeology625kbedrock": "regional_geology",
    "bgsgeology625ksuperficial": "regional_geology",
    "landslideindex": "recorded_landslides",
}


def _timestamp(value):
    try:
        return isinstance(value, str) and datetime.fromisoformat(value).utcoffset() is not None
    except ValueError:
        return False


def _same(left, right):
    return canonical(left) == canonical(right)


def _same_box(actual, expected):
    # The last bit of a cosine can differ between operating systems.
    return (
        isinstance(actual, list)
        and len(actual) == 4
        and all(
            type(a) in (int, float) and isclose(a, b, rel_tol=0, abs_tol=1e-12)
            for a, b in zip(actual, expected)
        )
    )


def _check_request(entry, site, limits, modern, issues):
    key, args, result = entry["id"], entry["arguments"], entry["result"]
    tool = entry["tool"]
    if tool == "bgs_features":
        collection = args["collection"]
        topic = _TOPICS[collection]
        if site["nation"] == "Northern Ireland" and collection in (*INDEXES, "landslideindex"):
            issues.append(f"{key} uses a GB index for Northern Ireland")
        radius = site["radius_km"]
        if entry.get("search_area") == "nearby":
            local = entry.get("search_radius_km")
            if (
                not modern
                or collection not in INDEXES
                or local not in [NEARBY_KM * 2**i for i in range(limits["max_nearby_pages"])]
                or local >= radius
            ):
                issues.append(f"{key} has an invalid nearby search radius")
            else:
                radius = local
        elif (
            modern
            and collection in INDEXES
            and (entry.get("search_area") != "wide" or entry.get("search_radius_km") != radius)
        ):
            issues.append(f"{key} has an inconsistent wide search")
        if not _same_box(
            args.get("bbox"), bbox_around(site["latitude"], site["longitude"], radius)
        ):
            issues.append(f"{key} location differs from the site search box")
    else:
        if site["nation"] != "England":
            issues.append(f"{key} is an England-specific query outside declared coverage")
        if tool == "hydrology_readings":
            topic = (
                "groundwater_measure_metadata"
                if args.get("metadata_only") is True
                else "groundwater_history"
                if args.get("history_days")
                else "groundwater_readings"
            )
            if topic == "groundwater_history" and (
                not modern or args["history_days"] != limits["groundwater_history_days"]
            ):
                issues.append(f"{key} history window differs from the request")
        else:
            topic = _TOPICS[tool]
            fields = (
                ("latitude", "longitude")
                if tool == "planning_entities"
                else ("latitude", "longitude", "radius_km")
            )
            if any(not _same(args.get(k), site[k]) for k in fields):
                issues.append(f"{key} location differs from the site")
            if tool == "hydrology_stations" and args.get("observed_property") != "groundwaterLevel":
                issues.append(f"{key} lacks the groundwater station filter")
            if tool == "planning_entities" and args.get("dataset") != "local-planning-authority":
                issues.append(f"{key} has an unexpected planning dataset")
    if topic != entry["topic"]:
        issues.append(f"{key} query topic differs from the tool")
    limit = {"groundwater_history": 400, "groundwater_measure_metadata": 1}.get(
        topic, limits["limit_per_source"]
    )
    if type(args.get("limit")) is not int or not 1 <= args["limit"] <= limit:
        issues.append(f"{key} exceeds the recorded query limit")
    source = result["source"]
    if result["source_id"] != _source_id(tool, args) or source["id"] != result["source_id"]:
        issues.append(f"{key} source ID differs from the tool")
    if any(k not in result["query"] or not _same(result["query"][k], v) for k, v in args.items()):
        issues.append(f"{key} query differs from the saved request")
    records, page = result["data"], result["pagination"]
    if (
        not isinstance(records, list)
        or page["returned"] != len(records)
        or len(records) > args["limit"]
        or (entry["status"] in ("empty", "error") and records)
        or (entry["status"] == "ok" and not records)
    ):
        issues.append(f"{key} status or count disagrees with the provider records")
    if not source.get("licence", {}).get("name") or not source.get("attribution"):
        issues.append(f"{key} lacks source licence or attribution")
    if entry["status"] == "error":
        if not result.get("error"):
            issues.append(f"{key} failed without a recorded error")
        return
    provenance = result["provenance"]
    if not (
        provenance
        and _timestamp(result["retrieved_at_utc"])
        and provenance[-1]["retrieved_at_utc"] == result["retrieved_at_utc"]
        and all(
            isinstance(p.get("url"), str)
            and p["url"].startswith("https://")
            and _timestamp(p["retrieved_at_utc"])
            and re.fullmatch("[a-fA-F0-9]{64}", p["response_sha256"])
            for p in provenance
        )
    ):
        issues.append(f"{key} lacks valid provenance, licence or retrieval time")


def _check_pages(study, limits, issues):
    counts, previous = Counter(), {}
    for e in study["evidence"]:
        args = e["arguments"]
        collection = args.get("collection")
        if collection not in INDEXES:
            continue
        area = e.get("search_area", "wide")
        counts[collection, area] += 1
        budget = limits["max_nearby_pages" if area == "nearby" else "max_borehole_pages"]
        if counts[collection, area] > budget:
            issues.append(f"{e['id']} exceeds the page budget")
        group = collection, tuple(args["bbox"])
        last = previous.get(group)
        expected = 0
        if last:
            expected = last["arguments"].get("offset", 0) + len(last["result"]["data"])
            continuation = last["result"]["pagination"].get("next_page") or {}
            if (
                not last.get("pagination_followed")
                or continuation.get("offset") != expected
                or args["limit"] != last["arguments"]["limit"]
            ):
                issues.append(f"{e['id']} lacks a matching continuation")
        if args.get("offset", 0) != expected:
            issues.append(f"{e['id']} has a non-contiguous offset")
        previous[group] = e
    for last in previous.values():
        if last.get("pagination_followed"):
            issues.append(f"{last['id']} marked as followed without the next page")


def _check_water(study, limits, modern, issues):
    stations = [
        s
        for entry in study["evidence"]
        if entry["tool"] == "hydrology_stations"
        for s in entry["result"]["data"]
    ]
    if modern:
        _, allowed = station_scope(stations, study["site"])
        lookup = {key: station for key, station, _ in allowed}
    else:
        lookup = {}
        for station in stations:
            series = station.get("measures", [])
            for ref in series if isinstance(series, list) else [series]:
                key = ea_id(ref)
                if key in lookup and lookup[key] != station:
                    issues.append("Ambiguous groundwater station IDs")
                lookup[key] = station
    offsets, latest, seen = [], {}, set()
    for entry in study["evidence"]:
        if entry["tool"] != "hydrology_readings":
            continue
        args = entry["arguments"]
        key, topic = args["measure_id"], entry["topic"]
        result = entry["result"]
        if key not in lookup or (key, topic) in seen:
            issues.append(f"{entry['id']} has unlinked or duplicate groundwater series IDs")
            continue
        seen.add((key, topic))
        if entry["status"] == "error":
            continue
        station = lookup[key]
        previous = latest.get(key)
        if topic == "groundwater_history" and previous is None:
            issues.append(f"{entry['id']} history has no confirmed latest series")
        valid = valid_series(
            result,
            key,
            station,
            metadata_only=topic == "groundwater_measure_metadata",
            previous=previous,
        )
        state = entry.get("groundwater_validation", {}).get("status")
        if topic == "groundwater_measure_metadata":
            if (state == "confirmed") != valid:
                issues.append(f"{entry['id']} unverified groundwater metadata")
            continue
        if not valid:
            if state != "rejected":
                issues.append(
                    f"{entry['id']} has missing or different groundwater series IDs or units"
                )
            continue
        if state == "rejected" or (modern and state != "confirmed"):
            issues.append(f"{entry['id']} groundwater validation differs from evidence")
        if topic == "groundwater_history":
            query = result["query"]
            end = date.fromisoformat(result["provenance"][0]["retrieved_at_utc"][:10])
            start = end - timedelta(days=args["history_days"] - 1)
            logged = (
                str(result["metadata"]["measure"].get("qualifier", "")).strip().lower()
                == "groundwater logged"
            )
            if (
                query.get("end_date") != end.isoformat()
                or query.get("start_date") != start.isoformat()
                or query.get("time") != ("09:00:00" if logged else None)
                or "latest" in query
            ):
                issues.append(
                    f"{entry['id']} history dates or sampling differ from the requested window"
                )
            continue
        latest[key] = result["metadata"]["measure"]
        d = offset_m(study["site"], station.get("lat"), station.get("long"))
        if d is None:
            issues.append(f"{entry['id']} lacks one unambiguous station position")
        offsets.append(
            {
                "evidence": entry["id"],
                "offset_m": None if d is None else round(d, 1),
                "within_radius": None if d is None else d <= study["site"]["radius_km"] * 1000,
            }
        )
    counts = Counter(topic for _, topic in seen)
    if (
        counts["groundwater_readings"] > limits["max_groundwater_measures"]
        or counts["groundwater_measure_metadata"] > limits["max_groundwater_metadata_queries"]
        or counts["groundwater_history"] > counts["groundwater_readings"]
    ):
        issues.append("Groundwater series exceed the request budget")
    return offsets


def reconcile(study):
    """Rebuild from the retained evidence. Never contact providers or mutate a workspace."""
    try:
        return _compare(study)
    except (
        AttributeError,
        IndexError,
        KeyError,
        TypeError,
        OverflowError,
        RecursionError,
        ValueError,
    ) as exc:
        raise ValueError(
            "Incomplete or inconsistent Groundwork evidence. Use the original study JSON."
        ) from exc


def _compare(study):
    site = study["site"]
    request = {key: site[key] for key in ("latitude", "longitude", "radius_km", "nation")}
    request.update(study["project"])
    modern = study["schema_version"] == "1.1"
    limits = study["request_limits"]
    fields = ["limit_per_source", "max_borehole_pages", "max_groundwater_measures"]
    if modern:
        fields.extend(["max_nearby_pages", "groundwater_history_days"])
    request.update({key: limits[key] for key in fields})
    rebuilt = assemble_report(
        study["evidence"],
        request,
        study["omitted_queries"],
        study["generated_at_utc"],
        schema_version=study["schema_version"],
    )
    issues = []
    if not _same_box(site.get("bgs_bbox_crs84"), rebuilt["site"]["bgs_bbox_crs84"]) or not _same(
        {**site, "bgs_bbox_crs84": rebuilt["site"]["bgs_bbox_crs84"]}, rebuilt["site"]
    ):
        issues.append("Site and stored BGS search box disagree")
    if not _same(study["project"], rebuilt["project"]):
        issues.append("Project differs from the request")
    expected = rebuilt["request_limits"]
    if not modern and "max_groundwater_metadata_queries" not in limits:
        expected = {k: v for k, v in expected.items() if k != "max_groundwater_metadata_queries"}
    if not _same(limits, expected):
        issues.append("Request limits differ from the study settings")
    if modern and study.get("evidence_sha256") != evidence_checksum(study):
        issues.append("Saved source evidence or study settings changed since collection")
    if not modern and any(
        k in study for k in ("evidence_sha256", "index_coverage", "groundwater_stations")
    ):
        issues.append("Study contains mixed schema versions")
    for entry in study["evidence"]:
        _check_request(entry, site, limits, modern, issues)
    _check_pages(study, limits, issues)
    offsets = _check_water(study, rebuilt["request_limits"], modern, issues)
    for key, edits in (
        ("investigations", {"review"}),
        ("groundwater", set()),
        ("gaps", {"status", "notes"}),
    ):

        def immutable(rows, edits=edits):
            return [{k: v for k, v in row.items() if k not in edits} for row in rows]

        if not _same(immutable(study[key]), immutable(rebuilt[key])):
            issues.append(f"{key} differ from the register rebuilt from evidence")
    for key in (
        "warnings",
        "omitted_queries",
        "design_parameters",
        "index_coverage",
        "groundwater_stations",
    ):
        if not _same(study.get(key), rebuilt.get(key)):
            issues.append(f"Study {key} differ from the evidence or current rules")
    for gap in study["gaps"]:
        if gap.get("status") == "closed" and not gap.get("notes", "").strip():
            issues.append("A closed GI task needs a review note")
    return issues, offsets, rebuilt
