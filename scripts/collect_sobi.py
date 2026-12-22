"""Repeat or reduce the fixed public SOBI comparison. Offline unless --live is requested."""

import argparse
import asyncio
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters
from pyproj import Geod

from uk_data_mcp.geo import bbox_around
from uk_data_mcp.transport import HttpClient

if __package__:
    from .replay_sobi import FIELDS, RECEIPT, load_receipt
else:
    from replay_sobi import FIELDS, RECEIPT, load_receipt

INDEX = "onshoreboreholeindex"
ENDPOINT = "https://ogcapi.bgs.ac.uk/collections/onshoreboreholeindex/items"
GEOD = Geod(ellps="WGS84")
PRECISION = {"± METRE": 1, "± 10 METRES": 10, "± 100 METRES": 100, "± 1 KM / 1000 METRES": 1000}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    with path.open("x", encoding="utf-8", newline="") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def index_pages(report):
    return [
        e["result"]
        for e in report["evidence"]
        if e["tool"] == "bgs_features"
        and e["arguments"].get("collection") == INDEX
        and e.get("search_area") != "nearby"
    ]


def nearby_pages(report):
    return [
        e
        for e in report["evidence"]
        if e["arguments"].get("collection") == INDEX and e.get("search_area") == "nearby"
    ]


async def capture(directory, cases):
    """Only these public example points and fixed source paths are used."""
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=240) as client, HttpClient() as http:

        async def call(name, **args):
            reply = await client.call_tool(name, args)
            require(reply.structured_content, f"No structured result from {name}")
            return reply.structured_content

        for place, (lat, lon, nation) in cases.items():
            print(f"Requesting {place}", flush=True)
            report = await call(
                "desk_study",
                latitude=lat,
                longitude=lon,
                nation=nation,
                project_name="Benchmark " + place,
            )
            write(directory / f"default-{place}.json", report)
            if nation == "Northern Ireland":
                continue
            outer = bbox_around(lat, lon, 1)
            # Reuse the actual 100 m page. A complete wide search needs no close
            # pass, but the original comparator still needs its own 100 m sample.
            close = nearby_pages(report)
            inner = (
                close[0]["result"]
                if close
                else await call(
                    "bgs_features",
                    collection=INDEX,
                    bbox=bbox_around(lat, lon, 0.1),
                    limit=10,
                    include_geometry=True,
                )
            )
            write(directory / f"inner-{place}.json", inner)
            pages = []
            for offset in range(0, 4000, 1000):
                resp = await http.get_json(
                    ENDPOINT,
                    params={
                        "f": "json",
                        "bbox": ",".join(map(str, outer)),
                        "limit": 1000,
                        "offset": offset,
                        "skipGeometry": "false",
                    },
                )
                pages.append({"data": resp.data, "provenance": resp.provenance()})
                if resp.data["numberMatched"] <= offset + len(resp.data["features"]):
                    break
            write(directory / f"reference-{place}.json", pages)
            if pages[0]["data"]["numberMatched"] > 30:
                fourth = await call(
                    "bgs_features",
                    collection=INDEX,
                    bbox=outer,
                    offset=30,
                    limit=10,
                    include_geometry=True,
                )
                write(directory / f"fourth-{place}.json", fourth)
            # Match the actual number of nearby calls with wide pages under
            # the same cap. Stop if the wider box has already been exhausted.
            for offset in range(
                40, min(30 + 10 * len(close), pages[0]["data"]["numberMatched"]), 10
            ):
                extra = await call(
                    "bgs_features",
                    collection=INDEX,
                    bbox=outer,
                    offset=offset,
                    limit=10,
                    include_geometry=True,
                )
                write(directory / f"outer{offset // 10 + 1}-{place}.json", extra)


def key_and_position(feature):
    key = feature["id"]
    require(
        isinstance(key, (int, float)) and not isinstance(key, bool) and key > 0 and key == int(key),
        "Unexpected SOBI ID",
    )
    geom = feature["geometry"]
    require(geom["type"] == "Point", "SOBI geometry is not a point")
    lon, lat = geom["coordinates"][:2]
    require(-9.5 <= lon <= 2.5 and 49 <= lat <= 61.5, "Point outside UK coordinate range")
    return str(int(key)), (lon, lat)


def inside(point, box):
    lon, lat = point
    return box[0] <= lon <= box[2] and box[1] <= lat <= box[3]


def reference(pages, outer):
    """Require every reported row exactly once, with a usable position."""
    total = pages[0]["data"]["numberMatched"]
    require(type(total) is int and 0 <= total <= 4000, "Reference missing or above cap")
    require(len(pages) == max(1, math.ceil(total / 1000)), "Wrong reference page count")
    points = {}
    for offset, page in enumerate(pages):
        doc = page["data"]
        require(doc["numberMatched"] == total, "Reference count changed")
        require(
            doc["numberReturned"] == len(doc["features"]) == min(1000, total - offset * 1000),
            "Missing rows on reference page",
        )
        for feature in doc["features"]:
            key, xy = key_and_position(feature)
            require(key not in points and inside(xy, outer), "Duplicate or outside reference")
            points[key] = (xy, PRECISION.get(feature["properties"].get("precision")))
    require(len(points) == total, "Incomplete reference")
    return points


def members(result, points, bbox, offset, total):
    """Compare page totals, IDs and coordinates against the separate large-page fetch."""
    q = result["query"]
    require(
        q["collection"] == INDEX
        and q["bbox"] == bbox
        and q["offset"] == offset
        and q["limit"] == 10
        and q["include_geometry"] is True,
        "Different small-page request",
    )
    require(
        result["status"] in ("ok", "partial", "empty")
        and result["pagination"]["total_reported_by_provider"] == total,
        "Failed or changed page",
    )
    ids = set()
    for feature in result["data"]:
        key, xy = key_and_position(feature)
        require(
            key in points and xy == points[key][0] and inside(xy, bbox),
            "Page ID or position differs from reference",
        )
        ids.add(key)
    require(len(ids) == len(result["data"]) == min(10, total - offset), "Duplicate or missing row")
    return ids


def provenance(page):
    src = page["provenance"]
    if isinstance(src, list):
        src = src[0]
    return [src["retrieved_at_utc"], src["response_sha256"]]


def distance(site, point):
    return GEOD.inv(site["longitude"], site["latitude"], *point)[2]


def context(report):
    """Only counts, source states and anonymous station offsets leave private inputs."""
    site = report["site"]
    station_by_measure = {}
    for e in report["evidence"]:
        if e["tool"] != "hydrology_stations":
            continue
        for station in e["result"]["data"]:
            series = station.get("measures", [])
            for measure in series if isinstance(series, list) else [series]:
                key = measure["@id"].rsplit("/", 1)[-1]
                station_by_measure[key] = station.get("long"), station.get("lat")
    offsets = []
    for g in report["groundwater"]:
        xy = station_by_measure.get(g["measure_id"])
        offsets.append(round(distance(site, xy), 1) if xy and None not in xy else None)
    return {
        "generated_utc": report["generated_at_utc"],
        "study_status": report["status"],
        "queries": len(report["evidence"]),
        "errors": [
            [e["topic"], e["result"]["error"]["code"]]
            for e in report["evidence"]
            if e["status"] == "error"
        ],
        "incomplete_queries": report["summary"]["incomplete_query_count"],
        "omission_notes": len(report["omitted_queries"]),
        "unknown_design_fields": sum(
            d["value"] is None for d in report["design_parameters"].values()
        ),
        "groundwater_series_offsets_m": offsets,
        **(
            {
                "station_scopes": [s["scope"] for s in report["groundwater_stations"]],
                "history_rows": [
                    g["history"]["returned"] if g["history"] else None
                    for g in report["groundwater"]
                ],
                "history_good": [
                    g["history"]["bands"]["Good"]["count"] if g["history"] else None
                    for g in report["groundwater"]
                ],
                "history_unchecked": [
                    g["history"]["bands"]["Unchecked"]["count"] if g["history"] else None
                    for g in report["groundwater"]
                ],
                "validated": True,
            }
            if report["schema_version"] == "1.1"
            else {}
        ),
    }


def compare(place, lat, lon, folder, report):
    proof = read(folder / f"reference-{place}.json")
    inner = read(folder / f"inner-{place}.json")
    big = bbox_around(lat, lon, 1)
    small = bbox_around(lat, lon, 0.1)
    points = reference(proof, big)
    size = len(points)
    inner_total = sum(inside(xy, small) for xy, _ in points.values())
    focus = members(inner, points, small, 0, inner_total)
    outer = index_pages(report)
    require(len(outer) == max(1, min(3, math.ceil(size / 10))), "Unexpected default page count")
    if size > 30:
        outer.append(read(folder / f"fourth-{place}.json"))
    for offset in range(40, min(30 + 10 * len(nearby_pages(report)), size), 10):
        outer.append(read(folder / f"outer{offset // 10 + 1}-{place}.json"))
    pages = {}
    for page, result in enumerate(outer, 1):
        ids = members(result, points, big, (page - 1) * 10, size)
        require(not ids.intersection(pages), "Repeated ID on next page")
        pages.update(dict.fromkeys(ids, page))
    expected = {k for k in pages if pages[k] <= 3}
    close = nearby_pages(report)
    extra = []
    for e in close:
        r = e["search_radius_km"]
        query = e["arguments"]
        box = bbox_around(lat, lon, r)
        count = sum(inside(xy, box) for xy, _ in points.values())
        found = members(e["result"], points, box, query["offset"], count)
        expected.update(found)
        extra.append(
            {
                "radius_m": r * 1000,
                "offset": query["offset"],
                "rows": len(found),
                "box_count": count,
                "response": provenance(e["result"]),
            }
        )
    defaults = [r for r in report["investigations"] if r["collection"] == INDEX]
    actual = {r["provider_id"]: r for r in defaults}
    require(
        len(actual) == len(defaults) and set(actual) == expected,
        "Displayed list does not match fetched SOBI pages",
    )
    improved = report["schema_version"] == "1.1"
    if improved:
        distances = [distance(report["site"], points[k][0]) for k in actual]
        require(distances == sorted(distances), "Records not ordered by unrounded distance")
        require(
            size <= 30 or (extra and extra[0]["radius_m"] == 100 and extra[0]["offset"] == 0),
            "Missing first nearby page",
        )
    rows, differences = [], []
    for key, (point, precision) in points.items():
        d = distance(report["site"], point)
        if key in actual:
            row = actual[key]
            require(point == (row["longitude"], row["latitude"]), "Displayed position changed")
            if row["within_radius"] != (d <= 1000):
                differences.append([row["distance_m"], round(d, 3), precision])
            if improved:
                require(
                    row["distance_m"] == round(d, 1)
                    and row["within_100m"] == (d <= 100)
                    and row["precision_m"] == precision,
                    "Incorrect distance or precision",
                )
        row = [place, d, precision, pages.get(key, ""), int(key in focus) or ""]
        if improved:
            row.append(int(key in actual))
        rows.append(row)
    require(not improved or not differences, "Incorrect radius flag")
    return {
        "box_count": size,
        **({"nearby_pages": extra, "p1_rows": len(actual)} if improved else {}),
        "inner_count": len(focus),
        "inner_box_count": inner_total,
        "radius_disagreements_m": differences,
        "responses": {
            "reference": [provenance(p) for p in proof],
            "outer": [provenance(p) for p in outer],
            "inner": provenance(inner),
        },
    }, rows


def reduce_capture(folder, destination, plan, cases):
    receipt = {
        "index": ENDPOINT,
        "attribution": "",
        "licence": "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
        "distance": "Metres from centre to supplied point, WGS84 ellipsoid. No ground verification.",
        "responses": "Each pair gives UTC retrieval time and SHA-256 of provider response bytes.",
        "disagreements": "Each triple gives app distance, reference distance and reported precision in metres.",
        "cases": {},
    }
    all_rows = []
    version = None
    years = set()
    for name, (lat, lon, nation) in cases.items():
        try:
            report = read(folder / f"default-{name}.json")
            version = version or report["schema_version"]
            require(report["schema_version"] == version, "Mixed study versions")
            if version == "1.1":
                from uk_data_mcp.reporting import prepare_report

                require(prepare_report(report) == report, "Saved report did not validate unchanged")
                require(
                    report["request_limits"]["max_nearby_pages"] == 3
                    and report["request_limits"]["groundwater_history_days"] == 365,
                    "P1 defaults changed",
                )
                require(
                    all(g["reliability"]["within_radius"] is True for g in report["groundwater"]),
                    "Out-of-radius series followed",
                )
                receipt["study_schema"] = "1.1"
            site = report["site"]
            require(
                (site["latitude"], site["longitude"], site["nation"], site["radius_km"])
                == (lat, lon, nation, 1),
                "Site or radius differs",
            )
            limits = report["request_limits"]
            require(
                limits["limit_per_source"] == 10
                and limits["max_borehole_pages"] == 3
                and limits["max_groundwater_measures"] == 3,
                "Defaults changed",
            )
            base = context(report)
            if nation == "Northern Ireland":
                require(
                    not index_pages(report) and any("GSNI" in s for s in report["omitted_queries"]),
                    "Missing Northern Ireland omission",
                )
                receipt["control"] = {"place": name, **base, "sobi_omitted": True}
                continue
            info, rows = compare(name, lat, lon, folder, report)
            years.update(p[0][:4] for p in info["responses"]["reference"])
            receipt["cases"][name] = {
                "phase": "exploratory" if name in plan["exploratory"] else "repeat",
                **base,
                **info,
            }
            all_rows.extend(rows)
        except Exception as error:
            raise ValueError(f"Cannot score {name}. No comparison issued. {error}") from error
    with (destination / "offsets.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow((*FIELDS, "p1") if version == "1.1" else FIELDS)
        writer.writerows(all_rows)
    receipt["attribution"] = (
        "Contains British Geological Survey materials © UKRI " + ", ".join(sorted(years)) + ". "
        "Contains Environment Agency information licensed under the Open Government Licence v3.0."
    )
    receipt["offsets_sha256_lf"] = hashlib.sha256(
        (destination / "offsets.csv").read_bytes()
    ).hexdigest()
    write(destination / "receipt.json", receipt)
    load_receipt(destination)
    print(f"Verified {len(receipt['cases'])} comparisons plus the Belfast control.")
    print(receipt["attribution"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--live", action="store_true", help="Send the 17 fixed public examples to providers"
    )
    mode.add_argument("--from-dir", type=Path, help="Reuse a previous run's local inputs folder")
    parser.add_argument("--out", required=True, type=Path, help="New output directory only")
    options = parser.parse_args()
    plan = read(RECEIPT / "method.json")
    cases = {**plan["exploratory"], **plan["repeat"]}
    options.out.mkdir(exist_ok=False, parents=True)
    folder = options.from_dir
    if options.live:
        folder = options.out / "inputs"
        folder.mkdir()
        asyncio.run(capture(folder, cases))
    reduce_capture(folder, options.out, plan, cases)


if __name__ == "__main__":
    main()
