"""Check the saved, optional archive results offline. No originals or OCR needed."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from functools import lru_cache

if __package__:
    from . import check_archive_marks as marks
    from . import compare_bridge_update as study
else:
    import check_archive_marks as marks
    import compare_bridge_update as study

require, insets = marks.require, marks.insets
RECORD = study.c.EVIDENCE / "bridge-small-drawings-2026-12-28.json"
LOCK = "d71bc75c3de7bf72ffe5914761606cb250b6092192c8fee283bb093c875a41af"
GROUPS = {"insets": (False, False), "rail": (True, False), "diagrams": (False, True)}
CASES = {
    "first": 168,
    "dense": 168,
    "insets": 176,
    "short": 250,
    "wording": 250,
    "rail": 19,
    "rail_development": 19,
    "rail_retest": 19,
    "further": 22,
    "retest": 250,
}


@lru_cache(maxsize=8)
def targets(panel):
    if panel in GROUPS:
        return insets.manifest(*GROUPS[panel])["targets"]
    spec = study.references(panel)["targets"]
    if panel in {"stamps", "structures", "highways"}:
        # These older labels only have hashes of the complete source PDFs.
        group = study.p.receipt("scan-" + panel, study.p.FINAL)["sets"][panel]["rows"]
        return {k: {**t, "sheet_sha256": group[k]["sha256"]} for k, t in spec.items()}
    return spec


def standard(record):
    """Retain every stop, ungraded field and missed target, including duplicates by value."""
    versions = {"before": study.reserve.BASELINE, "microfilm": study.u.MICROFILM_READER}
    output = {}
    for panel, flags in GROUPS.items():
        path, lock = insets.source(*flags)
        refs = targets(panel)
        output[panel] = {}
        for side, code in versions.items():
            result = record[panel][side]
            require(result["sources_sha256"] == {path.name: lock}, "Changed label fingerprint")
            require(
                result["transport"] == "stdio" and result["reader_sha256"] == code, "Wrong reader"
            )
            rows = result["rows"]
            require(rows.keys() == refs.keys(), "Changed standard sample")
            for key, row in rows.items():
                ref = refs[key]
                require(row["sha256"] == ref["sheet_sha256"], "Sheet mismatch")
                require(len(row["targets"]) == len(ref["dimensions"]), "Missing positions")
                require(not (set(ref.get("ungraded", ())) & row["score"].keys()), "Ungraded field")
            # These rows have already had ungradable fields removed.
            graded = {"targets": {k: {**v, "ungraded": []} for k, v in refs.items()}}
            outcome = insets.grade(rows, graded)
            require(outcome == result["summary"], "Wrong standard totals")
            output[panel][side] = outcome
    return output


def located(row, ref, kind):
    left, top, right, bottom = row["bbox"]
    return sorted(
        {
            m["kind"]
            for m in ref["marks"]
            if (not kind or m["kind"] == kind)
            and left <= m["centre"][0] <= right
            and top <= m["centre"][1] <= bottom
        }
    )


def dimensions(row, ref, field, kind):
    """Check each value against a point only once. Preserve out-of-sample readings."""
    points = ref["dimensions"]
    free = set(range(len(points)))
    matches = 0
    for hit in row.get(field, []):
        if field == "figures":
            require(row["note"]["rotate_ccw"] in (90, 270), "Missing unit reference")
            x, y, r, b = hit["bbox"]
            a, t, u, z = hit["line_bbox"]
            require(
                0 <= a <= x < r <= u <= 1000 and 0 <= t <= y < b <= z <= 1000,
                "Invalid line location",
            )
        ids = [
            i
            for i in free
            if points[i]["kind"] == kind
            and points[i]["value_mm"] == hit["value_mm"]
            and study.scan.contains(hit["bbox"], points[i]["centre"])
        ]
        index = ids[0] if len(ids) == 1 else None
        require(index == hit["matched_index"], "Wrong dimension match")
        if index is not None:
            matches += 1
            free.remove(index)
    return matches


def panel_score(panel, group):
    rows, refs = group["rows"], targets(panel)
    require(rows.keys() == refs.keys(), "Missing archive input")
    totals = Counter()
    issues = Counter()
    for key, row in rows.items():
        ref = refs[key]
        require(row["sha256"] == ref["sheet_sha256"], "Wrong working copy")
        issues.update(row.get("issues", []))
        if "footer" in row or "repeated" in row:
            expected = ref.get("drawing_id_sha256")
            if ref.get("drawing_id"):
                expected = hashlib.sha256(ref["drawing_id"].encode("ascii")).hexdigest()
            require(
                row.get("footer", row.get("repeated")) == (expected == row["number_sha256"]),
                "Wrong identifier grade",
            )
        if "stamp" in row:
            require(
                row["stamp"] == (bool(located(row, ref, "stamp")) and ref["as_built"] is True),
                "Wrong stamp location",
            )
        if "wording" in row:
            require(row["locations"] == located(row, ref, None), "Wrong wording location")
        totals["positions"] += len(ref["dimensions"])
        totals["notes"] += int("note" in row)
        totals["marked_locations"] += sum(m["kind"] == "stamp" for m in ref["marks"])
        totals["sheets_with_figures"] += int(bool(row.get("figures") or row.get("widths")))
        for field, kind in (("figures", "unassigned"), ("widths", "width")):
            totals["matched"] += dimensions(row, ref, field, kind)
            totals["returned"] += len(row.get(field, []))
    outcome = marks.summary(rows)
    require(group["summary"] == outcome, "Wrong archive totals")
    return {"sheets": len(rows), "grades": outcome, "issues": dict(issues), **totals}


def compare(record):
    require(record["archive"].keys() == CASES.keys(), "Archive run missing")
    report = {"standard": standard(record["standard"]), "archive": {}}
    for stage, n in CASES.items():
        value = record["archive"][stage]
        require(value["transport"] == "stdio", "Unexpected transport")
        scored = {panel: panel_score(panel, group) for panel, group in value["sets"].items()}
        require(sum(z["sheets"] for z in scored.values()) == n, "Changed archive sample")
        report["archive"][stage] = scored
    report["excluded_interruption"] = dict(Counter(record["interrupted"]["printed"].values()))
    return report


def load(path=RECORD):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == LOCK, "Archive receipt changed")
    return json.loads(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = compare(load())
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
        return
    print("Standard reader        pages  exact before    exact after    stops before / after")
    for panel, group in report["standard"].items():
        a, b = group["before"], group["microfilm"]
        print(
            f"{panel:20} {a['pages']:>6}  {a['matched']:>6}/{a['positions']:<7} {b['matched']:>6}/{b['positions']:<7} {a['stopped']:>6} / {b['stopped']}"
        )
    print("Separate archive check. Do not add these hits to the standard reader.")
    for stage, panels in report["archive"].items():
        print(stage, sum(v["sheets"] for v in panels.values()), "sheets")
        for case, v in panels.items():
            print(" ", case, v["grades"])
            if v["returned"] or case in GROUPS:
                print(
                    f"  {v['matched']}/{v['positions']} selected points, {v['returned']} readings"
                )
    print("Excluded interrupted attempt", report["excluded_interruption"])


if __name__ == "__main__":
    main()
