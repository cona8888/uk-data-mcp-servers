"""Synthetic, fully linked Groundwork fixtures. No requests leave the test process."""

from uk_data_mcp.deskstudy import _source_id, assemble_report, validate_request
from uk_data_mcp.results import envelope
from uk_data_mcp.transport import FetchResult

SITE = {"latitude": 52.45, "longitude": -1.93, "nation": "England"}
STAMP = "2026-10-28T11:59:00Z"


def observation(key="TEST-mAOD", value=115.2, day="2020-01-01", quality="Unchecked"):
    return {
        "measure": {"notation": key},
        "dateTime": day + "T09:00:00Z",
        "value": value,
        "quality": quality,
    }


def evidence(tool, topic, args, data, *, seq=1, metadata=None, total=None, next_page=None):
    result = envelope(
        _source_id(tool, args),
        data,
        query=args,
        total=total,
        metadata=metadata,
        next_page=next_page,
        truncated=bool(next_page),
        requests=[
            FetchResult(
                data={},
                url="https://example.test/query?limit=1&offset=0",
                retrieved_at=STAMP,
                sha256="abc123" + "d" * 58,
            )
        ],
    )
    result["source"].update(
        name="Synthetic source",
        provider="Test provider",
        attribution="Synthetic attribution",
        licence={"name": "Test terms", "url": "https://example.test/terms", "scope": "Test scope"},
    )
    return {
        "id": f"query-{seq:03d}",
        "topic": topic,
        "tool": tool,
        "arguments": args.copy(),
        "status": result["status"],
        "result": result,
    }


def index_page(records=None, *, seq=1, offset=0, total=None, next_page=None):
    args = {
        "collection": "onshoreboreholeindex",
        "bbox": validate_request(**SITE)["bgs_bbox_crs84"],
        "limit": 1,
        "offset": offset,
        "include_geometry": True,
    }
    return dict(
        evidence(
            "bgs_features",
            "historic_investigations",
            args,
            records or [],
            seq=seq,
            total=total,
            next_page=next_page,
        ),
        search_area="wide",
        search_radius_km=1,
        page_number=seq,
    )


def rebuild(entries, **kwargs):
    return assemble_report(
        entries, {**SITE, "limit_per_source": 1, **kwargs}, generated_at="2026-10-28T12:00:00Z"
    )


def sample_report():
    return rebuild([index_page()])


def linked_report(
    *,
    reference="TEST-1",
    project="Synthetic test project",
    unsafe=False,
    historic=False,
    failed=False,
    raw_note="",
):
    properties = {
        "reference": reference,
        "name": "Synthetic index candidate",
        "date_updated": "2001-01-01",
        "easting": 400000,
        "northing": 280000,
        "precision": "± 10 METRES",
        "scan_url": "https://example.test/log/1",
    }
    if unsafe:
        properties.update(
            scan_url="javascript:alert(1)",
            ags_url="data:text/html,<script>bad</script>",
            url="https://user:secret@example.test/private",
        )
    row = {"id": 1, "note": raw_note, "properties": properties}
    index = index_page([row], total=4, next_page={"offset": 1})
    if unsafe:
        index["result"]["source"]["licence"]["url"] = "javascript:alert(1)"
    series = {"notation": "TEST-mAOD", "parameterName": "GroundwaterLevel"}
    station = {
        "notation": "S1",
        "label": "Synthetic monitoring station",
        "lat": 52.451,
        "long": -1.93,
        "measures": [series],
        "status": [{"label": "Active"}],
    }
    measure = {
        **series,
        "station": {"notation": "S1"},
        "unitName": "mAOD",
        "qualifier": "Groundwater Dipped",
    }
    stations = evidence(
        "hydrology_stations",
        "groundwater_stations",
        {
            "latitude": SITE["latitude"],
            "longitude": SITE["longitude"],
            "observed_property": "groundwaterLevel",
            "radius_km": 1,
            "limit": 1,
        },
        [station],
        seq=2,
    )
    readings = evidence(
        "hydrology_readings",
        "groundwater_readings",
        {"measure_id": "TEST-mAOD", "limit": 1},
        [observation()],
        metadata={"measure": measure},
        seq=3,
    )
    readings["groundwater_validation"] = {"status": "confirmed"}
    entries = [index, stations, readings]
    if historic:
        history = evidence(
            "hydrology_readings",
            "groundwater_history",
            {"measure_id": "TEST-mAOD", "limit": 400, "history_days": 365},
            [
                observation(day="2026-01-02", quality="Good"),
                observation(day="2026-03-02", value=116.5),
            ],
            metadata={"measure": measure},
            seq=4,
        )
        history["result"]["query"].update(start_date="2025-10-29", end_date="2026-10-28")
        history["groundwater_validation"] = {"status": "confirmed"}
        entries.append(history)
    if failed:
        fault = evidence(
            "bgs_features",
            "regional_geology",
            {"collection": "bgsgeology625kbedrock", "bbox": index["arguments"]["bbox"], "limit": 1},
            [],
            seq=len(entries) + 1,
        )
        fault["status"] = fault["result"]["status"] = "error"
        fault["result"]["error"] = {"code": "network_error", "message": "Connection failed"}
        entries.append(fault)
    report = rebuild(
        entries,
        project_name=project,
        development_type="basement",
        groundwater_history_days=365 if historic else 0,
    )
    report["investigations"][0]["review"].update(status="needs_review", notes="Obtain original log")
    report["gaps"][0].update(status="in_progress", notes="Requested from archive")
    return report
