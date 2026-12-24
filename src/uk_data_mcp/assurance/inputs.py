"""The work order defines the comparison and belongs to the owner, not the contractor."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import date

from ..json_safety import validate_json_tree
from .drawing import MEASURES, drawing_identifier, identifier, iso_date, measurement, mm, safe_line

EVIDENCE = ("inspection", "survey", "test_certificate", "photo_record")
MAX_REGISTER = 300_000
REGISTER_COLUMNS = {"record_ref", "record_date", "asset_id", "basis"}
SCHEMA = "1.0"
REQUIRED = {
    "work_order",
    "asset_id",
    "drawing_id",
    "issued_revision",
    "issued_date",
    "return_date",
    "basis",
    "measurements",
    "required_evidence",
}


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(
            data, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def _object(value, required, optional, label):
    if not isinstance(value, dict) or set(value) - required - optional or required - value.keys():
        raise ValueError(f"Check {label} keys. Required fields are {', '.join(sorted(required))}.")


def _items(value, choices, label, minimum):
    if (
        not isinstance(value, list)
        or not minimum <= len(value) <= len(choices)
        or not all(isinstance(x, str) and x in choices for x in value)
        or len(set(value)) != len(value)
    ):
        raise ValueError(f"Use {minimum} or more distinct {label} from {', '.join(choices)}.")
    return value


def check_order(order):
    validate_json_tree(order, max_depth=5, max_nodes=100)
    _object(order, REQUIRED, {"approved_change"}, "owner work order")
    for key in ("work_order", "asset_id", "drawing_id", "issued_revision"):
        valid = drawing_identifier if key == "drawing_id" else identifier
        if not valid(order[key]):
            raise ValueError(f"Use a short unambiguous identifier for {key}.")
    if (
        not isinstance(order["basis"], str)
        or not safe_line(order["basis"])
        or order["basis"] != " ".join(order["basis"].split())
    ):
        raise ValueError("Supply one explicit basis for the dimensions, with single spaces.")
    start = iso_date(order["issued_date"])
    end = iso_date(order["return_date"])
    if end < start:
        raise ValueError("The return predates the work order issue.")
    measures = _items(order["measurements"], MEASURES, "measurements", 1)
    if ("chainage_start" in measures) != ("chainage_end" in measures):
        raise ValueError("Compare both start and end chainage.")
    _items(order["required_evidence"], EVIDENCE, "evidence types", 1)
    if "approved_change" in order:
        change = order["approved_change"]
        _object(change, {"reference", "approved_date", "values"}, set(), "approved change")
        if (
            not identifier(change["reference"])
            or not start <= iso_date(change["approved_date"]) <= end
        ):
            raise ValueError("Check the owner change reference and approval date.")
        approved = change["values"]
        if not isinstance(approved, dict) or not approved or set(approved) - set(measures):
            raise ValueError("An approved change must identify specific compared dimensions.")
        for key, value in approved.items():
            measurement(value, key)
        if (
            "chainage_start" in approved
            and "chainage_end" in approved
            and measurement(approved["chainage_start"], "chainage_start")
            >= measurement(approved["chainage_end"], "chainage_end")
        ):
            raise ValueError("Approved end chainage must exceed the start.")


def parse_register(text, order):
    """A row is selected by exact ID only. Do not quietly pick one of two matching rows."""
    if (
        not isinstance(text, str)
        or not 0 < len(text) <= MAX_REGISTER
        or len(text.encode("utf-8")) > MAX_REGISTER
    ):
        raise ValueError("Supply an asset register CSV up to 300,000 UTF-8 bytes.")
    reader = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        header = next(reader, [])
        if (
            not REGISTER_COLUMNS.issubset(header)
            or len(set(header)) != len(header)
            or not set(header) <= REGISTER_COLUMNS | MEASURES.keys()
        ):
            raise ValueError(
                "Use unique register columns asset_id, record_ref, record_date, basis and "
                "supported measurement names. Use the example CSV as a template."
            )
        matches = []
        for n, cells in enumerate(reader, 2):
            if n > 2001 or len(cells) != len(header) or any(len(v) > 200 for v in cells):
                raise ValueError("Invalid CSV row. Use up to 2,000 rows of short fields.")
            row = dict(zip(header, cells, strict=True))
            if not identifier(row["asset_id"]):
                raise ValueError(f"Check asset_id in register record {n}.")
            if row["asset_id"] == order["asset_id"]:
                matches.append((n, row))
    except csv.Error:
        raise ValueError("Invalid CSV. Check separators and quoting.") from None
    result = {
        "matching_rows": len(matches),
        "row": None,
        "record_ref": None,
        "record_date": None,
        "basis": None,
        "values": {},
        "problems": [],
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
    }
    if len(matches) != 1:
        result["problems"].append("duplicate_asset" if matches else "asset_not_found")
        return result
    index, record = matches[0]
    result["row"] = index
    for key in ("record_ref", "record_date", "basis"):
        val = record[key]
        if not safe_line(val) or (key == "record_ref" and not identifier(val)):
            result["problems"].append("invalid_" + key)
            continue
        result[key] = val
    if result["record_date"]:
        try:
            stamp = iso_date(record["record_date"])
            if stamp > date.fromisoformat(order["return_date"]):
                result["problems"].append("register_after_return")
            elif stamp > date.fromisoformat(order["issued_date"]):
                result["problems"].append("register_postdates_issue")
        except ValueError:
            result["problems"].append("invalid_record_date")
    if (result["basis"] or "").casefold() != order["basis"].casefold():
        result["problems"].append("basis_mismatch")
    for field in order["measurements"]:
        value = record.get(field, "")
        try:
            result["values"][field] = {"raw": value, "mm": mm(measurement(value, field))}
        except ValueError:
            result["values"][field] = {"raw": value[:80] if value.isprintable() else "", "mm": None}
    return result
