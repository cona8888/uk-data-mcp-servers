"""Offline consistency check for a Groundwork 1.0 or 1.1 JSON file. Never edits a study."""

import argparse
import json
import sys
from pathlib import Path

from uk_data_mcp.json_safety import loads_json
from uk_data_mcp.reconciliation import reconcile
from uk_data_mcp.report_contract import derived_fields
from uk_data_mcp.reporting import validate_structure


def inspect_study(raw):
    validate_structure(raw)
    issues, offsets, rebuilt = reconcile(raw)
    summary, status = derived_fields(raw)
    study = {**raw, "summary": summary, "status": status}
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
            "Cannot check this file. Use a readable Groundwork 1.0 or 1.1 JSON file up to 10 MB "
            "and a matching software revision.",
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(bool(result["issues"]))


if __name__ == "__main__":
    sys.exit(main())
