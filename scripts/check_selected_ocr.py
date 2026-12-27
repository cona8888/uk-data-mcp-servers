"""Count literal transcriptions in reviewer-selected areas. No automatic field scoring.

Positions and orientations are supplied by a reviewer who has seen the originals.
Every box is tried once. The reader receives a page, a rectangle and a rotation,
never the expected number, units or wording. No OCR strings or images are saved.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

from mcp import Client, StdioServerParameters

if __package__:
    from .retry_scan_stops import compare, inputs, require, scan
else:
    from retry_scan_stops import compare, inputs, require, scan

PASSES = ("Contrast", "Table lines reduced", "Basic contrast")
GROUPS = ("structures", "highways", "supplement", "stamps")
# Manually noted orientation of upright lettering, by zero-based figure index.
VERTICAL = {
    "str-913@58": (0, 1, 2, 3),
    "str-942@42": (0,),
    "str-942@53": (0,),
    "eng-nh-0@14": (1,),
    "proj-nh-3@18": (7, 9),
    "proj-nh-3@19": (1, 9),
    "proj-nh-3@21": (3,),
}
DOWN = {"study-j-5@12": (2, 3), "study-j-5@14": (2, 3)}
# No edit distance, fuzzy replacements or conversion between O and zero.
NUMBER = re.compile(
    r"(?<![\w.,+−-])([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)"
    r"(?![0-9]|[.,][0-9]|\s*(?:cm|km|in|ft)\b)\s*(mm|m)?(?![a-z0-9])",
    re.IGNORECASE,
)


def literal(text, expected):
    """One printed value, or complete record wording. Context is deliberately unscored."""
    if expected in {"constructed", "built"}:
        return bool(re.search(r"\bas[\s-]*" + expected + r"\b", text, re.IGNORECASE))
    numbers = NUMBER.findall(text)
    if len(numbers) != 1:
        return False
    number, unit = numbers[0]
    mm = Decimal(number.replace(",", "")) * (1000 if unit.lower() == "m" else 1)
    return mm == Decimal(expected)


def tasks(group, key, ref):
    """Targets supplied from the manual overlays. Box sizes are in page thousandths."""
    for index, item in enumerate(ref["dimensions"]):
        x, y = item["centre"]
        angle = 90 if index in VERTICAL.get(key, ()) else 270 if index in DOWN.get(key, ()) else 0
        # Photos and plotted text use different lettering sizes on these sheets.
        a, b = (11, 5) if group == "highways" else (10, 5)
        if group == "structures":
            a, b = (7, 4)
        if key.startswith("s-1-4@"):
            a, b = (7, 4)
        if key.startswith("study-j-5@"):
            a, b = (14, 6)
        if angle:
            a, b = (3, 9) if group == "structures" else (4, 16)
        yield f"figure-{index}", item["value_mm"], (x, y, a, b, angle)
    for index, item in enumerate(ref["marks"]):
        mark = item["kind"]
        x, y = item["centre"]
        if group == "structures" and mark == "revision":
            yield f"history-{index}", "constructed", (x, y, 22, 5, 0)
        if mark in {"stamp", "watermark"}:
            a, b = (48, 15)
            if group == "highways":
                a, b = (29, 9) if key == "a303" else (21, 7)
            elif group == "supplement":
                a, b = (28, 7)
            elif key.startswith(("more-", "r3-", "zah-", "aux-202")):
                a, b = (24, 7)
            elif key.startswith("s5-a0"):
                a, b = (62, 65)
            elif key.startswith("ink-273"):
                a, b = (59, 10)
            elif key.startswith("aux-245"):
                a, b = (29, 9)
            yield (
                f"stamp-{index}",
                ("constructed" if key.startswith("ink-273") else "built"),
                (x, y, a, b, 0),
            )


def selection(rect):
    x, y, a, b, angle = rect
    return {
        "page": 1,
        "bbox": [max(0, x - a), max(0, y - b), min(1000, x + a), min(1000, y + b)],
        "rotate": angle,
    }


def plan():
    for group in GROUPS:
        manifest = compare.GROUPS["scan-" + group][0]
        refs = compare.read(manifest)["targets"]
        sizes = compare.raster_sizes(manifest)
        for treatment in ("native", *scan.RENDERS):
            case = group if treatment == "native" else group + "_" + treatment
            prefix = "scan-" + group + ("" if treatment == "native" else "-copies")
            old = compare.receipt(prefix, "before")["sets"][case]["rows"]
            work = {}
            for key, ref in refs.items():
                if treatment == "degraded":
                    ref = scan.rotated_targets(ref, sizes[key])
                crops = list(tasks(group, key, ref))
                if crops:
                    work[key] = crops
            yield case, {key: old[key] for key in work}, work


def score(result, sha, box, expected):
    if not result or result.get("status") == "error":
        return {"stopped": True}
    require(
        result.get("kind") == "drawing_region_review"
        and result["status"] == "partial"
        and result["review_required"] is True
        and result["sha256"] == sha
        and all(result[k] == v for k, v in box.items())
        and "fields" not in result
        and "dimensions" not in result
        and "preview_png" not in result,
        "Changed crop contract",
    )
    require("ocr_unavailable" not in result["issues"], "Install the OCR extra first.")
    seen, correct = set(), set()
    for reading in result["readings"]:
        for method in reading["passes"]:
            require(method in PASSES and method not in seen, "Changed OCR pass")
            seen.add(method)
            if literal(reading["text"], expected):
                correct.add(method)
    return {"returned": len(seen), "matched": len(correct), "alternatives": len(result["readings"])}


def summarise(data):
    require(data["transport"] == "stdio" and data["reviewer_selected"] is True, "Missing scope")
    panels = data["sets"]
    counts = {}
    cases = set()
    for case, old, work in plan():
        cases.add(case)
        rows = panels[case]
        require(rows.keys() == old.keys(), "Incomplete assisted cases")
        summary = {}
        for key, crops in work.items():
            row = rows[key]
            require(row["sha256"] == old[key]["sha256"], "Different page")
            require(row["checks"].keys() == {task[0] for task in crops}, "Missing crops")
            for task, _, rect in crops:
                rec = row["checks"][task]
                require(rec["selection"] == selection(rect), "Different box")
                counts_for_kind = summary.setdefault(task.partition("-")[0], Counter())
                counts_for_kind["total"] += 1
                if rec.get("stopped") is True:
                    require(set(rec) == {"selection", "stopped"}, "Unexpected stopped crop")
                    counts_for_kind["stopped"] += 1
                    continue
                require(
                    set(rec) == {"selection", "returned", "matched", "alternatives"},
                    "Unexpected result fields",
                )
                n, m, a = rec["returned"], rec["matched"], rec["alternatives"]
                require(
                    all(type(i) is int for i in (n, m, a))
                    and 0 <= m <= n <= 3
                    and 0 <= a <= n
                    and bool(n) == bool(a)
                    and not (a == 1 and m and m != n),
                    "Invalid counts",
                )
                counts_for_kind.update(
                    any=int(m > 0),
                    all_three=int(m == 3),
                    different=int(a > 1),
                    empty=int(n == 0),
                    all_three_missed=int(n == 3 and m == 0),
                    unanimous_miss=int(n == 3 and m == 0 and a == 1),
                )
        counts[case] = summary
    require(panels.keys() == cases, "Unknown crop group")
    return counts


async def measure(cache, fetch):
    data = {"transport": "stdio", "reviewer_selected": True, "sets": {}}
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=95) as client:
        for case, old, work in plan():
            rows = data["sets"][case] = {}
            for key, raw, _ in inputs(case, old, cache, fetch):
                require(key not in rows, "Repeated input")
                sha = old[key]["sha256"]
                row = rows[key] = {"sha256": sha, "checks": {}}
                encoded = base64.b64encode(raw).decode("ascii")
                for task, expected, rect in work[key]:
                    box = selection(rect)
                    reply = await client.call_tool(
                        "extract_asset_drawing", {"pdf_base64": encoded, "selection": box}
                    )
                    result = score(reply.structured_content, sha, box, expected)
                    row["checks"][task] = {"selection": box, **result}
            print(case, len(rows), sum(len(row["checks"]) for row in rows.values()), flush=True)
    summarise(data)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--out", type=Path, help="Write a new OCR review receipt")
    options.add_argument("--verify", type=Path, help="Check a saved receipt without OCR")
    parser.add_argument("--cache", type=Path, default=scan.nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true", help="Fetch missing public files")
    args = parser.parse_args()
    if args.verify:
        data = compare.read(args.verify)
    else:
        if args.out.exists():
            parser.error("Choose a new path for this run.")
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        data = asyncio.run(measure(args.cache, args.fetch))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf8", newline="\n") as f:
            json.dump(data, f, sort_keys=True, indent=2)
            f.write("\n")
    print(json.dumps(summarise(data), indent=2))


if __name__ == "__main__":
    main()
