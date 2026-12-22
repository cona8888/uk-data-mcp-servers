"""Classify series from explicit EA measurement metadata, never from ID substrings.

Provider field definitions: https://environment.data.gov.uk/hydrology/doc/reference
A station-level groundwater filter does not classify every series at that station.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from .proximity import offset_m

_OTHER_PROPERTIES = {
    "rainfall",
    "waterflow",
    "flow",
    "waterlevel",
    "level",
    "temperature",
    "dissolvedoxygen",
    "fdom",
    "bga",
    "turbidity",
    "chlorophyll",
    "conductivity",
    "ammonium",
    "nitrate",
    "ph",
}


def _tokens(value: Any) -> list[str]:
    if isinstance(value, dict):
        values = [value.get(key) for key in ("@id", "notation", "label")]
    else:
        values = [value]
    tokens = []
    for item in values:
        if not isinstance(item, str) or not item.strip():
            continue
        if item.startswith(("http://", "https://")):
            try:
                parsed = urlsplit(item)
                item = parsed.fragment or parsed.path.rstrip("/").rsplit("/", 1)[-1]
            except ValueError:
                continue
        tokens.append(re.sub(r"[^a-z0-9]", "", item.lower()))
    return tokens


def groundwater_kind(measure: Any) -> str:
    """Return confirmed, other, conflicting or unknown without changing metadata."""
    if not isinstance(measure, dict):
        return "unknown"
    tokens = _tokens(measure.get("observedProperty")) + _tokens(measure.get("parameterName"))
    groundwater = "groundwaterlevel" in tokens
    other = any(token in _OTHER_PROPERTIES for token in tokens)
    if groundwater and other:
        return "conflicting"
    if groundwater:
        return "confirmed"
    return "other" if other else "unknown"


def ea_id(ref, kind="measures"):
    """An EA reference must resolve to a single ID across all supplied forms."""
    if isinstance(ref, str):
        ref = {"@id": ref}
    if not isinstance(ref, dict):
        return None
    found = set()
    for field in ("@id", "notation", "stationGuid") if kind == "stations" else ("@id", "notation"):
        if field not in ref:
            continue
        value = ref[field]
        if not isinstance(value, str):
            return None
        if value.startswith(("http://", "https://")):
            try:
                url = urlsplit(value)
                prefix = f"/hydrology/id/{kind}/"
                if (
                    url.hostname != "environment.data.gov.uk"
                    or url.username is not None
                    or url.password is not None
                    or url.port not in (None, 80, 443)
                    or url.query
                    or url.fragment
                    or not url.path.startswith(prefix)
                ):
                    return None
                value = url.path[len(prefix) :]
            except ValueError:
                return None
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}", value) or ".." in value:
            return None
        found.add(value)
    return found.pop() if len(found) == 1 else None


def station_scope(stations, site):
    """Rank only in-radius stations and exclude ambiguous series before spending quota."""
    rows, selectable = [], []
    owners = {}
    for station in stations:
        if not isinstance(station, dict):
            continue
        distance = offset_m(site, station.get("lat"), station.get("long"))
        sid = ea_id(station, "stations")
        within = None if distance is None else distance <= site["radius_km"] * 1000
        state = (
            "position unknown"
            if within is None
            else "outside radius"
            if not within
            else "station ID missing or conflicting"
            if not sid
            else "in radius"
        )
        series = station.get("measures", [])
        if not isinstance(series, list):
            series = [series]
        usable = {}
        bad_ids = 0
        for ref in series:
            key = ea_id(ref)
            if not key:
                bad_ids += 1
                continue
            owners.setdefault(key, set()).add(len(rows))
            kind = groundwater_kind(ref)
            kinds = usable.setdefault(key, set())
            kinds.add(kind)
        row = {
            "station_id": sid,
            "name": label(station.get("label")),
            "distance_m": round(distance, 1) if distance is not None else None,
            "within_radius": within,
            "scope": state,
            "invalid_references": bad_ids,
            "measure_ids": list(usable),
            "ambiguous_ids": [],
        }
        rows.append(row)
        if state == "in radius":
            selectable.append((distance, row, station, usable))
    eligible = []
    for _, row, station, usable in sorted(selectable, key=lambda item: item[0]):
        for key, kinds in usable.items():
            if len(owners[key]) != 1 or "conflicting" in kinds or {"confirmed", "other"} <= kinds:
                row["ambiguous_ids"].append(key)
            elif "other" not in kinds:
                eligible.append((key, station, "confirmed" if "confirmed" in kinds else "unknown"))
    return rows, eligible


def label(value):
    if isinstance(value, list):
        return ", ".join(filter(None, (label(v) for v in value))) or None
    if isinstance(value, dict):
        value = value.get("label") or value.get("notation")
    return (value.strip() or None) if isinstance(value, str) else None


def valid_series(result, identifier, station, *, metadata_only=False, previous=None):
    """Keep unmatched and cross-series records solely in their original source envelope."""
    measure = (result.get("metadata") or {}).get("measure")
    if groundwater_kind(measure) != "confirmed" or ea_id(measure) != identifier:
        return False
    linked = measure.get("station")
    sid = ea_id(station, "stations")
    if not sid or sid != ea_id(linked, "stations"):
        return False
    if isinstance(linked, dict) and any(
        k in linked and linked[k] != station.get(k) for k in ("lat", "long")
    ):
        return False
    if previous is not None and any(
        measure.get(k) != previous.get(k) for k in ("unitName", "qualifier")
    ):
        return False
    if metadata_only:
        return result.get("data") == [measure]
    return all(
        isinstance(item, dict)
        and ea_id(item.get("measure")) == identifier
        and ("unitName" not in item or item["unitName"] == measure.get("unitName"))
        for item in result.get("data", [])
    )


def _day(value):
    try:
        if not isinstance(value, str):
            return None
        return datetime.fromisoformat(value).date()
    except ValueError:
        return None


def _season(day):
    return ("Winter", "Spring", "Summer", "Autumn")[day.month % 12 // 3]


def _range(rows):
    values = [r[1] for r in rows]
    return {"count": len(rows), "min": min(values, default=None), "max": max(values, default=None)}


def history_summary(entry):
    """Summarise Good and Unchecked separately. Never interpolate or combine series."""
    result = entry["result"]
    query = result.get("query") or {}
    measure = (result.get("metadata") or {}).get("measure") or {}
    start, end = _day(query.get("start_date")), _day(query.get("end_date"))
    retrieved = _day(result.get("retrieved_at_utc"))
    valid_window = (
        start
        and end
        and retrieved
        and end <= retrieved
        and (end - start).days + 1 == entry["arguments"]["history_days"]
    )
    rows, seen = [], set()
    raw = result.get("data", [])
    times = Counter(
        r.get("dateTime") or r.get("date")
        for r in raw
        if isinstance(r.get("dateTime") or r.get("date"), str)
    )
    for item in raw:
        stamp = item.get("dateTime") or item.get("date")
        day = _day(stamp)
        value = item.get("value")
        quality = label(item.get("quality"))
        if (
            not valid_window
            or not day
            or not start <= day <= end
            or times[stamp] != 1
            or ("date" in item and _day(item["date"]) != day)
            or (query.get("time") and stamp[11:19] != query["time"])
            or type(value) not in (int, float)
            or not math.isfinite(value)
            or measure.get("unitName") != "mAOD"
            or quality not in ("Good", "Unchecked")
        ):
            continue
        rows.append((day, value, quality))
        seen.add(day.strftime("%Y-%m"))
    rows.sort()
    bands = {}
    for quality in ("Good", "Unchecked"):
        selected = [r for r in rows if r[2] == quality]
        bands[quality] = {
            **_range(selected),
            "months": sorted({r[0].strftime("%Y-%m") for r in selected}),
            "seasons": {
                season: _range([r for r in selected if _season(r[0]) == season])
                for season in ("Winter", "Spring", "Summer", "Autumn")
            },
        }
    return {
        "evidence_id": entry["id"],
        "status": entry["status"],
        "start_date": query.get("start_date"),
        "end_date": query.get("end_date"),
        "sample_time": query.get("time"),
        "returned": len(raw),
        "excluded": len(raw) - len(rows),
        "months_observed": sorted(seen),
        "first_observed": rows[0][0].isoformat() if rows else None,
        "last_observed": rows[-1][0].isoformat() if rows else None,
        "bands": bands,
    }


def reliability(station, result, site, history):
    measure = (result.get("metadata") or {}).get("measure") or {}
    linked = measure.get("station")
    linked = linked if isinstance(linked, dict) else {}
    distance = offset_m(site, station.get("lat"), station.get("long"))
    retrieved = _day(result.get("retrieved_at_utc"))
    rows = result.get("data", [])
    ages, flags = [], []
    for item in rows:
        observed = _day(item.get("dateTime") or item.get("date"))
        age = (retrieved - observed).days if retrieved and observed else None
        ages.append(age)
        if age is None or age < 0:
            flags.append("Missing, invalid or future observation date")
        elif age > 90:
            flags.append("Latest observation over 90 days old at retrieval")
        quality = label(item.get("quality")) or "unknown"
        if quality != "Good":
            flags.append(f"Latest quality {quality}")
        if type(item.get("value")) not in (int, float):
            flags.append("Missing numeric observation")
    if not rows:
        flags.append("No latest observation returned")
    if measure.get("unitName") != "mAOD":
        flags.append("Elevation datum not confirmed as mAOD")
    aquifer = next(
        (label(s.get("aquifer")) for s in (station, linked, measure) if label(s.get("aquifer"))),
        None,
    )
    screen = next(
        (
            label(s.get("screenInterval"))
            for s in (station, linked, measure)
            if label(s.get("screenInterval"))
        ),
        None,
    )
    if not aquifer:
        flags.append("Aquifer unconfirmed")
    if not screen:
        flags.append("Screen interval unconfirmed")
    status = label(station.get("status")) or label(linked.get("status"))
    if status != "Active":
        flags.append(f"Station status {status or 'unknown'}")
    if not history:
        flags.append("No verified history available")
    else:
        if history["status"] != "ok":
            flags.append("History incomplete or unavailable")
        if history["excluded"]:
            flags.append("Some observations excluded from ranges")
        if not history["bands"]["Good"]["count"]:
            flags.append("No Good-quality mAOD history in returned window")
        elif len(history["bands"]["Good"]["months"]) < 12:
            flags.append("Fewer than twelve months with Good observations")
    return {
        "station_id": ea_id(station, "stations"),
        "station_status": status,
        "distance_m": round(distance, 1) if distance is not None else None,
        "within_radius": distance <= site["radius_km"] * 1000 if distance is not None else None,
        "age_days_at_retrieval": ages,
        "aquifer": aquifer,
        "screen_interval": screen,
        "flags": list(dict.fromkeys(flags)),
    }
