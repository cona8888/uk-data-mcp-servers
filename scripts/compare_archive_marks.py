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
CONTROLS = {
    "records": (False, False, True),
    "addendum": (False, False, False, True),
    "plots": (False, False, False, False, True),
}
CONTROL_FILE = study.c.EVIDENCE / "bridge-record-check-2026-12-28.json"
CONTROL_LOCK = "259d27aefd79cb9e13917f7a8f15fefeab3969e07d1997d2c5759e5c23ccc3e6"
REPEAT_FILE = study.c.EVIDENCE / "bridge-archive-repeat-2026-12-28.json"
REPEAT_LOCK = "8b1c45baf24410465152f2937fbde88ca42e30d02b114e04aeadfd60272b97a5"
ADDENDUM_FILE = study.c.EVIDENCE / "bridge-addendum-check-2026-12-28.json"
ADDENDUM_LOCK = "4cd8d939170182f5a93ab4e91c79377028107c62811e74c52fc4eed8724c1387"
RECOVERY_FILE = study.c.EVIDENCE / "bridge-plot-recovery-2026-12-28.json"
RECOVERY_LOCK = "d3b3e0083a56a76ef64c25f3de7ca511b1f51bd0e28d3e162d23837d2bb13e73"
PLOTS_FILE = study.c.EVIDENCE / "bridge-plot-check-2026-12-28.json"
PLOTS_LOCK = "5e0713c71024e8d2603ca4cac6b76d907779535c20403e232e60a626bb413d7d"
PLOT_RETEST_FILE = study.c.EVIDENCE / "bridge-plot-retest-2026-12-28.json"
PLOT_RETEST_LOCK = "8be748c4fa01f6bd76f14e7541c6c9617e2e32a7c47e390ac80d881f161b7055"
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


@lru_cache(maxsize=12)
def targets(panel):
    if panel in CONTROLS:
        return insets.manifest(*CONTROLS[panel])["targets"]
    if panel in GROUPS:
        return insets.manifest(*GROUPS[panel])["targets"]
    spec = study.references(panel)["targets"]
    if panel in {"stamps", "structures", "highways"}:
        # These older labels only have hashes of the complete source PDFs.
        group = study.p.receipt("scan-" + panel, study.p.FINAL)["sets"][panel]["rows"]
        return {k: {**t, "sheet_sha256": group[k]["sha256"]} for k, t in spec.items()}
    return spec


def standard(record, groups=GROUPS):
    """Retain every stop, ungraded field and missed target, including duplicates by value."""
    versions = {"before": study.reserve.BASELINE, "microfilm": study.u.MICROFILM_READER}
    output = {}
    for panel, flags in groups.items():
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
                study.p.verify_locations(row, ref)
                if not ref.get("ungraded"):
                    study.p.verify_title(key, row, ref)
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
        if field in ("figures", "spans"):
            if field == "figures":
                require(row["note"]["rotate_ccw"] in (90, 270), "Missing unit reference")
            x, y, r, b = hit["bbox"]
            a, t, u, z = hit["line_bbox"]
            require(
                0 <= a <= x < r <= u <= 1000 and 0 <= t <= y < b <= z <= 1000,
                "Invalid line location",
            )
            if field == "spans":
                require(
                    len(row[field]) == 1
                    and "repeated" in row
                    and hit["value_mm"].isascii()
                    and hit["value_mm"].isdecimal()
                    and hit["value_mm"].endswith("000")
                    and 10_000 <= int(hit["value_mm"]) <= 9_999_000
                    and (
                        (hit["context"] == "title" and 830 <= a < u <= 993 and 803 <= t < z <= 900)
                        or (hit["context"] == "note" and 833 <= a < u <= 992 and 30 <= t < z <= 154)
                    ),
                    "Invalid span context",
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
        if "cell_revision" in row:
            x, y, right, low = row["revision_bbox"]
            a, top, b, end = row["repeat_bbox"]
            left, t, r, z = row["bbox"]
            require(
                "repeated" in row
                and 0 <= left < r <= 200
                and 0 <= t < z <= 75
                and 815 <= a < b < x < right <= 1000
                and 899 <= top < end <= 961
                and 899 <= y < low <= 961
                and abs(y + low - top - end) <= 6,
                "Unexpected plot cells",
            )
            correct = (
                bool(ref.get("revision"))
                and hashlib.sha256(ref["revision"].encode("ascii")).hexdigest()
                == row["revision_sha256"]
            )
            require(row["cell_revision"] == correct, "Wrong revision grade")
            totals["correct_revisions" if correct else "other_revisions"] += 1
            totals["correct_pairs" if correct and row["repeated"] else "other_pairs"] += 1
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
        totals["sheets_with_figures"] += int(
            any(row.get(k) for k in ("figures", "widths", "spans"))
        )
        for field, kind in (("figures", "unassigned"), ("widths", "width"), ("spans", "span")):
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


def compare_records(record, panel="records"):
    """Keep the second copy and annotated exposures apart from different drawings."""
    require(panel in CONTROLS and list(record["standard"]) == [panel], "Wrong control")
    sheet = record["standard"][panel]
    standard(record["standard"], {panel: CONTROLS[panel]})
    run = record["archive"]
    require(run["transport"] == "stdio" and list(run["sets"]) == [panel], "Wrong run")
    require(run["reader"]["reader_sha256"] == study.u.MICROFILM_READER, "Wrong reader")
    group = run["sets"][panel]
    panel_score(panel, group)
    refs = targets(panel)
    output = {}
    for name in sorted({v["group"] for v in refs.values()}):
        selected = {k: {**v, "ungraded": []} for k, v in refs.items() if v["group"] == name}
        result = {}
        for side in ("before", "microfilm"):
            rows = {k: sheet[side]["rows"][k] for k in selected}
            result[side] = insets.grade(rows, {"targets": selected})
            result[side]["limits"] = dict(Counter(i for r in rows.values() for i in r["issues"]))
            result[side]["stamp_targets"] = sum(
                any(m["kind"] == "stamp" for m in v["marks"]) for v in selected.values()
            )
            result[side]["located_stamps"] = sum(
                "stamp" in v["mark_matches"] for v in rows.values()
            )
            result[side]["title_marks"] = sum(
                any(m["kind"] == "title" for m in v["marks"]) for v in selected.values()
            )
            result[side]["located_title_marks"] = sum(
                "title" in v["mark_matches"] for v in rows.values()
            )
        rows = {k: group["rows"][k] for k in selected}
        result["archive"] = {
            "grades": marks.summary(rows),
            "issues": dict(Counter(i for row in rows.values() for i in row.get("issues", []))),
            "returned": sum(
                len(row.get(f, [])) for row in rows.values() for f in ("widths", "figures", "spans")
            ),
        }
        output[name] = result
    return output


def matched_points(rows):
    return {
        (sheet, point["matched_index"])
        for sheet, row in rows.items()
        for field in ("figures", "widths", "spans")
        for point in row.get(field, [])
        if point["matched_index"] is not None
    }


def compare_repeat(replay):
    """Compare like for like on sheets seen before the closer scan pass."""
    runs = load()["archive"]
    prior = {
        "default": runs["retest"],
        "rail": runs["rail_retest"],
        "diagrams": runs["further"],
        "records": load(CONTROL_FILE, CONTROL_LOCK)["archive"],
    }
    return compare_passes(prior, replay)


def compare_recovery(replay):
    """Keep new designs separate from the 355-page archive retest."""
    prior = load(REPEAT_FILE, REPEAT_LOCK)
    prior["addendum"] = load(ADDENDUM_FILE, ADDENDUM_LOCK)["archive"]
    return compare_passes(prior, replay)


def compare_plots(record):
    """Both versions of the optional tool saw the same new plots before development."""
    require(record["prior"]["sets"] == record["archive"]["sets"], "Different first reads")
    require(
        record["prior"]["archive_modules"]
        == load(REPEAT_FILE, REPEAT_LOCK)["default"]["archive_modules"]
        and record["archive"]["archive_modules"]
        == load(RECOVERY_FILE, RECOVERY_LOCK)["default"]["archive_modules"],
        "Unexpected plot reader",
    )
    return compare_records(record, "plots")


def compare_plot_retest(replay):
    """Leave the first grade untouched. Show the effect of a manual erratum separately."""
    prior = load(RECOVERY_FILE, RECOVERY_LOCK)
    trial = load(PLOTS_FILE, PLOTS_LOCK)
    compare_plots(trial)
    prior["plots"] = trial["archive"]
    result = compare_passes(prior, replay)
    key = "b57_481@1"
    ref = targets("plots")[key]
    require(
        ref["drawing_id"] == "FRC/C/076/D/481"
        and ref["sheet_sha256"]
        == "cf9539179b144fb06c85a7f26a599d0e37932e7ea70db8bd2332b2b776e6db9b"
        and all(
            trial["standard"]["plots"][side]["rows"][key]["score"]["pair"] == "unresolved"
            for side in ("before", "microfilm")
        ),
        "Changed plot reference",
    )
    row = replay["plots"]["sets"]["plots"]["rows"][key]
    # Both printed cells show S. The locked reference transcribed D.
    amended = hashlib.sha256(b"FRC/C/076/S/481").hexdigest()
    delta = int(row.get("cell_revision") is True) * (
        int(row.get("number_sha256") == amended) - int(row.get("repeated") is True)
    )
    result["plots"]["erratum"] = {
        "key": key,
        "original": ref["drawing_id"],
        "checked": "FRC/C/076/S/481",
        "correct_pairs_after_review": result["plots"]["after"].get("correct_pairs", 0) + delta,
    }
    return result


def compare_passes(prior, replay):
    require(replay.keys() == prior.keys(), "Missing repeat")
    modules = replay["default"]["archive_modules"]
    require(len(modules) == 6, "Incomplete archive reader")
    results = {}
    for key, previous in prior.items():
        now = replay[key]
        require(now["archive_modules"] == modules, "Mixed archive readers")
        require(now["reader"] == previous["reader"] and now["transport"] == "stdio", "Wrong run")
        require(now["sets"].keys() == previous["sets"].keys(), "Different sets")
        for name, group in now["sets"].items():
            before = previous["sets"][name]
            old = panel_score(name, before)
            new = panel_score(name, group)
            a = matched_points(before["rows"])
            b = matched_points(group["rows"])
            results[name] = {
                "before": old,
                "after": new,
                "gains": sorted(b - a),
                "losses": sorted(a - b),
                "changed_sheets": sorted(
                    k for k, row in group["rows"].items() if row != before["rows"][k]
                ),
            }
    return results


def load(path=RECORD, lock=LOCK):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == lock, "Archive receipt changed")
    return json.loads(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--records", action="store_true", help="Separate UK and NZ controls")
    choice.add_argument("--repeat", action="store_true", help="Compare archive reader versions")
    choice.add_argument("--addendum", action="store_true", help="28 additional pages")
    choice.add_argument("--recovery", action="store_true", help="Check the 355-page replay")
    choice.add_argument(
        "--plots", action="store_true", help="27 further scheme assessment drawings"
    )
    choice.add_argument("--plot-retest", action="store_true", help="Check the 382-page replay")
    args = parser.parse_args()
    if args.recovery or args.plot_retest:
        if args.plot_retest:
            report = compare_plot_retest(load(PLOT_RETEST_FILE, PLOT_RETEST_LOCK))
        else:
            report = compare_recovery(load(RECOVERY_FILE, RECOVERY_LOCK))
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            print(
                "Archive retest     sheets   changes   stops before / after    title pairs    dimensions before / after"
            )
            for k, v in report.items():
                a, b = v["before"], v["after"]
                print(
                    f"{k:16} {b['sheets']:>7} {len(v['changed_sheets']):>9}"
                    f"       {a['grades'].get('stopped', 0):>5} / {b['grades'].get('stopped', 0):<5}"
                    f"          {b.get('correct_pairs', 0)}"
                    f"              {a['matched']:>3} / {b['matched']:<3} of {b['positions']}"
                )
            if args.plot_retest:
                err = report["plots"]["erratum"]
                print(
                    f"Sheet 481, S in both cells. With this correction the plots have {err['correct_pairs_after_review']}/27 correct pairs."
                )
        return
    if args.repeat:
        report = compare_repeat(load(REPEAT_FILE, REPEAT_LOCK))
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
            return
        print(
            "Archive replay   sheets  changed  exact before / after   gained   lost   stamp hits before / after"
        )
        for name, diff in report.items():
            a, b = diff["before"], diff["after"]
            print(
                f"{name:15} {b['sheets']:>6}  {len(diff['changed_sheets']):>7}"
                f"  {a['matched']:>5} / {b['matched']:<5} of {b['positions']:<4}"
                f" {len(diff['gains']):>5} {len(diff['losses']):>6}"
                f"   {a['grades'].get('stamp_hit', 0):>7} / {b['grades'].get('stamp_hit', 0)}"
            )
        return
    if args.records or args.addendum or args.plots:
        if args.plots:
            report = compare_plots(load(PLOTS_FILE, PLOTS_LOCK))
        elif args.addendum:
            report = compare_records(load(ADDENDUM_FILE, ADDENDUM_LOCK), "addendum")
        else:
            report = compare_records(load(CONTROL_FILE, CONTROL_LOCK))
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
            return
        print(
            "Selection       pages  exact before / after    title pairs     located stamps    archive responses"
        )
        for name, group in report.items():
            a, b, extra = (group[k] for k in ("before", "microfilm", "archive"))

            def show(n, d):
                return f"{n}/{d}" if d else "-"

            dim = [show(x["matched"], x["positions"]) for x in (a, b)]
            stamps = [show(x["located_stamps"], x["stamp_targets"]) for x in (a, b)]
            pairs = [x["titles"].get("pair", {}) for x in (a, b)]
            labels = [show(p.get("correct", 0), sum(p.values())) for p in pairs]
            print(
                f"{name:15} {a['pages']:>5}    {dim[0]:>5} / {dim[1]:<5}"
                f"     {labels[0]:>5} / {labels[1]:<5}"
                f"    {stamps[0]:>5} / {stamps[1]:<5}     {extra['grades']}"
            )
        return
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
