"""Nominal point positions, provider precision and sampled index coverage."""

from __future__ import annotations

import math

from pyproj import Geod

GEOD = Geod(ellps="WGS84")
NEARBY_KM = 0.1
PRECISION = {"± METRE": 1, "± 10 METRES": 10, "± 100 METRES": 100, "± 1 KM / 1000 METRES": 1000}


def offset_m(site: dict, latitude, longitude) -> float | None:
    """Test the unrounded WGS84 geodesic. Only round for display."""
    if not all(
        type(value) in (int, float) and math.isfinite(value) and abs(value) <= bound
        for value, bound in ((latitude, 90), (longitude, 180))
    ):
        return None
    return GEOD.inv(site["longitude"], site["latitude"], longitude, latitude)[2]


def locate(row: dict, site: dict) -> float:
    """Preserve reported precision. It is not a statistical error distribution."""
    d = offset_m(site, row["latitude"], row["longitude"])
    precision = PRECISION.get((row.get("position_precision") or "").upper())
    radius = site["radius_km"] * 1000
    row.update(
        distance_m=round(d, 1) if d is not None else None,
        within_radius=d <= radius if d is not None else None,
        precision_m=precision,
        boundary_sensitive=(
            abs(d - radius) <= precision if d is not None and precision is not None else None
        ),
        within_100m=d <= 100 if d is not None else None,
    )
    return d if d is not None else math.inf


def index_coverage(evidence: list[dict], investigations: list[dict], indexes: tuple) -> list[dict]:
    """Count unique index IDs over the full box, never over an unknown circle total."""
    output = []
    for name in indexes:
        pages = [e for e in evidence if e["arguments"].get("collection") == name]
        if not pages:
            continue
        rows = [r for r in investigations if r["collection"] == name]
        wide = [e for e in pages if e.get("search_area") != "nearby"]
        close = [e for e in pages if e.get("search_area") == "nearby"]
        wide_ids = {e["id"] for e in wide}
        totals = [
            e["result"].get("pagination", {}).get("total_reported_by_provider")
            for e in wide
            if e["status"] != "error"
        ]
        total = (
            totals[0]
            if totals and all(type(n) is int and n == totals[0] and n >= len(rows) for n in totals)
            else None
        )
        # Unknown provider IDs and inconsistent counts do not support a percentage.
        known = all(r["has_provider_id"] for r in rows)
        percent = round(100 * len(rows) / total, 2) if total and known else None
        output.append(
            {
                "collection": name,
                "wide_evidence_ids": [e["id"] for e in wide],
                "nearby_evidence_ids": [e["id"] for e in close],
                "nearby_added": sum(not wide_ids.intersection(r["evidence_ids"]) for r in rows),
                "box_total": total,
                "box_percent_retrieved": percent,
                "retrieved": len(rows),
                "within_radius": sum(r["within_radius"] is True for r in rows),
                "outside_radius": sum(r["within_radius"] is False for r in rows),
                "position_unknown": sum(r["within_radius"] is None for r in rows),
                "precision_unknown": sum(r["precision_m"] is None for r in rows),
                "boundary_sensitive": sum(r["boundary_sensitive"] is True for r in rows),
                "within_100m": sum(r["within_100m"] is True for r in rows),
                "nearest_retrieved_m": next(
                    (r["distance_m"] for r in rows if r["distance_m"] is not None), None
                ),
            }
        )
    return output
