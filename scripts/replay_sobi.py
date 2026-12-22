"""Recalculate published SOBI screening metrics, offline, with only the Python stdlib."""

import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

RECEIPT = Path(__file__).resolve().parents[1] / "docs" / "validation" / "sobi-2026-12-22"
FIELDS = ("place", "offset_m", "precision_m", "outer_page", "inner_page")
PLANS = {
    "index": (None, False),
    "outer3": (3, False),
    "focus3": (2, True),
    "outer4": (4, False),
    "focus4": (3, True),
}


def selected(row, plan):
    if plan == "matched":
        return 0 < row["outer_page"] <= row["wide_budget"]
    if plan == "p1":
        return row["p1"] == 1
    pages, inner = PLANS[plan]
    if pages is None:
        return True
    return (0 < row["outer_page"] <= pages) or (inner and row["inner_page"] == 1)


def metrics(rows, plan):
    """One row per ID in a box. Tied minima count once per site. Never score an empty circle."""
    visible = [r for r in rows if selected(r, plan)]
    nearest = min((r["offset_m"] for r in rows if r["offset_m"] <= 1000), default=None)
    found = min((r["offset_m"] for r in visible if r["offset_m"] <= 1000), default=None)
    result = {
        "rows": len(visible),
        "nearest_m": found,
        "nearest_hit": None if nearest is None else found == nearest,
    }
    for radius in (100, 1000):
        result[f"inside_{radius}"] = sum(r["offset_m"] <= radius for r in visible)
        result[f"edge_{radius}"] = sum(abs(r["offset_m"] - radius) <= 10 for r in visible)
        result[f"clear_{radius}"] = sum(
            r["precision_m"] is not None and r["offset_m"] + r["precision_m"] <= radius
            for r in visible
        )
    return result


def load_receipt(folder=RECEIPT):
    """Validate the two published files before calculating any rates."""
    manifest = json.loads((folder / "receipt.json").read_text(encoding="utf-8"))
    raw = (folder / "offsets.csv").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != manifest["offsets_sha256_lf"]:
        raise ValueError("The offset table does not match the recorded SHA-256")
    groups = {k: [] for k in manifest["cases"]}
    if not groups:
        raise ValueError("No scored sites")
    with (folder / "offsets.csv").open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        improved = manifest.get("study_schema") == "1.1"
        if tuple(reader.fieldnames or []) != ((*FIELDS, "p1") if improved else FIELDS):
            raise ValueError("Unexpected offset columns")
        for row in reader:
            site = row["place"]
            if site not in groups or None in row or None in row.values():
                raise ValueError(f"Unexpected case or incomplete row at line {reader.line_num}")
            offset = float(row["offset_m"])
            precision = int(row["precision_m"]) if row["precision_m"] else None
            outer, inner = int(row["outer_page"] or 0), int(row["inner_page"] or 0)
            if not math.isfinite(offset) or not 0 <= offset <= 1600:
                raise ValueError(f"Invalid offset at line {reader.line_num}")
            if (
                precision not in {None, 1, 10, 100, 1000}
                or outer not in range(7 if improved else 5)
                or inner not in (0, 1)
            ):
                raise ValueError(f"Invalid precision or page at line {reader.line_num}")
            record = dict(
                offset_m=offset, precision_m=precision, outer_page=outer, inner_page=inner
            )
            if improved:
                if row["p1"] not in {"0", "1"} or (row["p1"] == "0" and (inner or 0 < outer <= 3)):
                    raise ValueError(f"Invalid P1 membership at line {reader.line_num}")
                record["p1"] = int(row["p1"])
                record["wide_budget"] = 3 + len(manifest["cases"][site]["nearby_pages"])
            groups[site].append(record)
    for place, rows in groups.items():
        meta = manifest["cases"][place]
        if (
            len(rows) != meta["box_count"]
            or sum(r["inner_page"] for r in rows) != meta["inner_count"]
        ):
            raise ValueError(f"Unexpected number of records for {place}")
        if improved and (
            sum(r["p1"] for r in rows) != meta["p1_rows"]
            or not meta["validated"]
            or len(meta["nearby_pages"]) > 3
            or meta["radius_disagreements_m"]
        ):
            raise ValueError(f"Invalid P1 receipt for {place}")
        budget = max(4, 3 + len(meta.get("nearby_pages", [])))
        if any(r["outer_page"] > budget for r in rows):
            raise ValueError(f"Unexpected outer page for {place}")
        for page in range(1, budget + 1):
            expected = max(0, min(10, len(rows) - (page - 1) * 10))
            if sum(r["outer_page"] == page for r in rows) != expected:
                raise ValueError(f"Unexpected number of rows on {place} page {page}")
    return groups, manifest


def summarise(groups, manifest):
    phases = defaultdict(list)
    for place, rows in groups.items():
        phases[manifest["cases"][place]["phase"]].append(rows)
    phases["all"] = list(groups.values())
    for phase, cases in phases.items():
        plans = list(PLANS)
        if manifest.get("study_schema") == "1.1":
            plans.extend(["matched", "p1"])
        for plan in plans:
            scores = [metrics(rows, plan) for rows in cases]
            distances = [s["nearest_m"] for s in scores if s["nearest_m"] is not None]
            yield {
                "phase": phase,
                "plan": plan,
                "sites": len(cases),
                "scorable": sum(s["nearest_hit"] is not None for s in scores),
                "hits": sum(s["nearest_hit"] is True for s in scores),
                "sites_with_match": len(distances),
                "median_m": round(median(distances), 1) if distances else None,
                **{
                    k: sum(s[k] for s in scores)
                    for k in scores[0]
                    if k not in ("nearest_hit", "nearest_m")
                },
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=RECEIPT)
    parser.add_argument("--json", action="store_true", help="Include all sensitivity counts")
    args = parser.parse_args()
    groups, manifest = load_receipt(args.folder)
    results = list(summarise(groups, manifest))
    if args.json:
        print(json.dumps(results, indent=2, allow_nan=False))
        return
    print("SOBI | nominal positions | nearest ID present, records by radius and median nearest")
    print("phase       plan      hits / sites   <=100m   <=1km  median (m)")
    for s in results:
        d = s["median_m"] if s["median_m"] is not None else "n/a"
        print(
            f"{s['phase']:11} {s['plan']:8} {s['hits']:4} / {s['scorable']:<6}"
            f" {s['inside_100']:7} {s['inside_1000']:7} {d:10}"
        )
    print("Outer pages use the 1 km box. Focus swaps one page for a 100 m box.")
    if manifest.get("study_schema") == "1.1":
        print("Matched spends the same page budget on wide pages until exhausted.")
        print("P1 is the actual study list, including up to three additional nearby pages.")
    print("Medians exclude sites with no retained point inside 1 km.")
    print("These are index records. The results cannot establish site conditions.")
    print(manifest["attribution"])


if __name__ == "__main__":
    main()
