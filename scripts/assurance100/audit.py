"""Rebuild a pilot report from captured labels and paired source fingerprints."""

import hashlib
import json
from statistics import median

from .score import report


def view_hash(view):
    return hashlib.sha256(
        json.dumps(view, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def summarise(ledger, rows):
    if set(ledger) != set(rows):
        raise ValueError("Case IDs differ.")
    results = {}
    for method in ("direct", "mcp"):
        grouped = {}
        for k, r in rows.items():
            if ledger[k]["sha256"] != r["sha256"]:
                raise ValueError("Changed input " + k)
            grouped[k] = r[method]
        times = [r[method + "_s"] for r in rows.values()]
        results[method] = {
            **report(ledger, grouped),
            "tool_seconds": round(sum(times), 6),
            "median_tool_seconds": round(median(times), 7),
            "end_to_end_seconds": None,
            "cost_gbp": None,
        }
    return results


def capture(folder):
    def read(name):
        return json.loads((folder / (name + ".json")).read_bytes())

    key = read("key")
    ledger = key["cases"]
    rows = {k: {"sha256": v["sha256"]} for k, v in ledger.items()}
    for method, name in [("direct", "codex"), ("mcp", "assisted")]:
        answers = read(name)
        raw = read(method)
        if (
            raw["method"] != method
            or answers.keys() != ledger.keys()
            or raw["cases"].keys() != ledger.keys()
        ):
            raise ValueError("Mismatched inputs.")
        for k, v in raw["cases"].items():
            if v["sha256"] != ledger[k]["sha256"]:
                raise ValueError("Changed input " + k)
            rows[k].update(
                {
                    method: answers[k],
                    method + "_s": v["seconds"],
                    method + "_view": view_hash(v["view"]),
                }
            )
    return {
        "design": "One open-book Codex session, direct first, fictional data",
        "seed": key["seed"],
        "manual": None,
        "mcp_startup_seconds": raw["startup"],
        "results": summarise(ledger, rows),
        "cases": rows,
    }


def verify(key, pilot, views):
    if key["seed"] != pilot["seed"] or summarise(key["cases"], pilot["cases"]) != pilot["results"]:
        raise ValueError("Source pack or scores differ from the pilot.")
    for raw in views:
        method = raw["method"]
        if method not in ("direct", "mcp") or raw["cases"].keys() != key["cases"].keys():
            raise ValueError("Unknown or incomplete replay.")
        for k, v in raw["cases"].items():
            check = pilot["cases"][k]
            if v["sha256"] != check["sha256"] or view_hash(v["view"]) != check[method + "_view"]:
                raise ValueError("Replay differs for " + k)
    print("Verified pilot scores and", len(views), "replayed input views.")
