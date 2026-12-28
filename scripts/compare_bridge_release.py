"""Verify the first full paired bridge replay against the pre-study reader.

Rebuild from local receipts by default. Fresh runs, visual reviews and low-load
diagnostics must be provided together. Each panel uses identical bytes on each
side. Report the final holdout separately from every set used during development.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

if __package__:
    from . import compare_bridge_update as u
else:
    import compare_bridge_update as u

c, p, read, require = u.c, u.p, u.read, u.require
RELEASE = {
    "reader_commit": u.u.RELEASE,
    "reader_sha256": u.u.RELEASE_READER,
    "support_sha256": u.u.SUPPORT,
    "transport": "stdio",
}
HOLDOUT = u.reserve.FINAL
DIRECT = (*u.CASES, *HOLDOUT)
AUDITED = (*DIRECT, *u.REVIEW_HISTORY)
HISTORY = tuple(k for _, _, _, keys in c.old_groups() for k in keys)
OLD = tuple(k for k in HISTORY if k not in DIRECT)
OUTPUT = c.label_file("release")
DETAILS = {case: c.label_file("final-" + case.replace("_", "-")) for case in DIRECT}
REPEATS = c.label_file("final-repeat")
REVIEW = c.label_file("final-review")


@dataclass(frozen=True)
class Replay:
    """Each replay has a distinct reader, evidence chain and first-use sample."""

    side: str
    reader: dict
    fresh: tuple
    direct: tuple
    output: str
    details: dict
    repeats: str
    review: str
    previous: str
    lock: str
    all_inputs: bool = True


FULL = Replay(
    "release",
    RELEASE,
    HOLDOUT,
    DIRECT,
    OUTPUT,
    DETAILS,
    REPEATS,
    REVIEW,
    u.OUTPUT,
    u.reserve.HOLDOUT_LOCK,
)


def changes(a, b):
    """Count complete stops on either call and keep incomplete reads visible separately."""
    p.paired(a, b)
    result = Counter()

    def failed(row):
        return row["status"] == "stopped" or not row["queries"]

    for key, left in a.items():
        right = b[key]
        if failed(left):
            result["both" if failed(right) else "recovered"] += 1
        else:
            result["new_stop" if failed(right) else "neither"] += 1
        if failed(left) and not failed(right):
            result["recovered_with_limit"] += c.totals({key: right})["time_limited"]
    return dict(result)


def history_stats(panels):
    """Do not include the four copier controls, title suite, or serial repeats."""
    totals = {}
    for variant in ("all", "original", "copies", *u.scan.RENDERS):
        combined = ({}, {})
        for case in HISTORY:
            if case == "copier":
                continue
            mode = case.split("_")[-1]
            actual = mode if mode in u.scan.RENDERS else "original"
            if variant not in ("all", actual) and not (
                variant == "copies" and actual != "original"
            ):
                continue
            for dst, rows in zip(combined, panels[case], strict=True):
                dst.update({case + "/" + key: row for key, row in rows.items()})
        totals[variant] = {
            "calls": [dict(c.totals(rows)) for rows in combined],
            "stops": changes(*combined),
        }
    return totals


def breakdown(a, b):
    """Count targeted occurrences by type. Keep location, type and value together."""
    p.paired(a, b)
    rows = defaultdict(Counter)
    sources = defaultdict(Counter)
    for k in p.included(a):
        filename = k.partition("@")[0]
        old, current = a[k].get("targets", []), b[k].get("targets", [])
        for x, y in zip(old, current, strict=True):
            require(x["kind"] == y["kind"], "Changed target property")
            for counts in (rows[x["kind"]], sources[filename]):
                counts["targets"] += 1
                counts["before"] += x["located"] == "correct"
                counts["after"] += y["located"] == "correct"
    return {
        "properties": {k: dict(v) for k, v in rows.items()},
        "source_files": {k: dict(v) for k, v in sources.items()},
    }


def inspected(rows, keys, review):
    """Count returned readings on this subset, including those outside the target list."""
    subset = {k: rows[k] for k in keys}
    return p.verify_figure_review(
        subset, {"pages": {k: v for k, v in review["pages"].items() if k in subset}}
    )


def compare_direct(case, pairs, record, audit, plan=FULL):
    expected = {"delta"}
    checks = {}
    if case in plan.fresh:
        expected.add("baseline")
        first = previous = record["baseline"]
        u.verify_rows(case, first)
        key = case + ":old"
        checks[key] = u.audit_rows(first, audit[key])
    else:
        first, previous = pairs[case]
    latest = c.restore(previous, record["delta"])
    u.verify_rows(case, latest)
    checks[case] = u.audit_rows(latest, audit[case])
    report = u.stats(case, first, latest)
    report["targets"] = breakdown(first, latest)
    if case in plan.fresh:
        # A control must never inflate the reported UK bridge accuracy.
        for name, keys in u.groupings(u.references(case), case).items():
            report["groups"][name]["visual"] = [
                inspected(rows, keys, audit[key])
                for rows, key in ((first, case + ":old"), (latest, case))
            ]
            report["groups"][name]["breakdown"] = breakdown(
                {k: first[k] for k in keys}, {k: latest[k] for k in keys}
            )
    if case in u.SERIAL:
        expected.add("serial")
        repeated = c.restore(latest, record["serial"])
        u.verify_rows(case, repeated)
        key = case + ":serial"
        checks[key] = u.audit_rows(repeated, audit[key])
        report["serial"] = u.stats(case, first, repeated)
        report["serial_changes"] = u.stats(case, latest, repeated)
    require(record.keys() == expected, "Unexpected release fields")
    return report, (first, latest), checks


def new_record(case, pairs, runs, before, solo, plan=FULL):
    record = {}
    if case in plan.fresh:
        previous = u.load_panel(before, case, "before")
        record["baseline"] = previous
    else:
        previous = pairs[case][1]
    latest = u.load_panel(runs, case, version=plan.reader)
    record["delta"] = c.edits(previous, latest)
    if case in u.SERIAL:
        record["serial"] = c.edits(latest, u.load_panel(solo, case, version=plan.reader))
    return record


def additional(pairs, runs, history, panels, audit, plan=FULL):
    """Revalidate all earlier screens, including the complete groups of transformed inputs."""
    records = {}
    checks = {}
    result = {}
    for group, manifest, copies, keys in c.old_groups():
        if keys[0] in plan.direct:
            continue
        if runs:
            current = c.read_group(runs, plan.side, keys)
            c.check_group(current, manifest, copies)
        restored = {}
        for case in keys:
            first, previous = pairs[case]
            if runs:
                records[case] = c.edits(previous, current["sets"][case]["rows"])
            else:
                records[case] = history[case]
            last = c.restore(previous, records[case])
            panels[case] = first, last
            restored[case] = c.panel(last)
            if case in AUDITED:
                checks[case] = u.audit_rows(last, audit[case])
                result[case] = u.stats(case, first, last)
            else:
                result[case] = c.metrics(first, last, read(manifest)["targets"] if manifest else {})
        published = p.receipt(group, p.FINAL)
        c.check_group({**published, "sets": restored}, manifest, copies)
    require(records.keys() == set(OLD), "Missing earlier screens")
    return records, result, checks


def compute(
    source=c.EVIDENCE,
    *,
    runs=None,
    old=None,
    solo=None,
    audit=None,
    output=None,
    include_rows=False,
):
    """Check the entire study before presenting any comparison as a release result."""
    u.check_reserve("holdout21")
    _, pairs, _ = u.compute(source=source, include_rows=True, include_repeats=True)
    return evaluate(FULL, source, pairs, runs, old, solo, audit, output, include_rows)


def evaluate(plan, source, pairs, runs, old, solo, audit, output, include_rows):
    """Keep identical denominators, pair checks and stop rules across releases."""
    earlier = read(source / plan.previous)["sha256"]
    if runs:
        require(all((old, solo, audit)), "Provide baseline, serial and visual checks")
        review = read(audit)
        control = {
            "reader": plan.reader,
            "holdout": plan.lock,
            "previous": earlier,
            "owners": {"first": u.load_owner(runs), "serial": u.load_owner(solo)},
            "stops": read(
                (runs if plan.all_inputs and plan.side != "microfilm" else solo) / "stops.json"
            ),
            "replays": {"original": read(runs / "labels.json")},
        }
        if plan.all_inputs:
            control["replays"]["copies"] = read(runs / "labels_copies.json")
        records = {case: new_record(case, pairs, runs, old, solo, plan) for case in plan.direct}
        history = None
    else:
        stored = read(source / plan.output)
        control = stored["control"]
        review = read(source / plan.review)
        records = {k: read(source / path) for k, path in plan.details.items()}
        history = read(source / plan.repeats) if plan.all_inputs else {}
        require(
            history.keys() == (set(OLD) | {"legacy"} if plan.all_inputs else set())
            and c.fingerprint([control, records, history, review]) == stored["sha256"],
            "Changed release receipts",
        )
    require(
        control["reader"] == plan.reader
        and control["holdout"] == plan.lock
        and control["previous"] == earlier
        and control["owners"].keys() == {"first", "serial"},
        "Unexpected release or missing owner checks",
    )
    results = {}
    panels = {}
    checks = {}
    for case, data in records.items():
        results[case], panels[case], verified = compare_direct(case, pairs, data, review, plan)
        checks.update(verified)
    repeats = {}
    if plan.all_inputs:
        repeats, other, verified = additional(pairs, runs, history, panels, review, plan)
        checks.update(verified)
        legacy = {"before": read(source / c.label_file("legacy"))["before"]}
        if not runs:
            legacy[plan.side] = history["legacy"]
        original, delta = c.legacy(runs, legacy, sides=("before", plan.side))
        repeats["legacy"] = delta[plan.side]
    require(checks.keys() == review.keys(), "Changed review scope")
    totals = [Counter(), Counter()]
    for group in results.values():
        for accumulator, counts in zip(totals, group["calls"], strict=True):
            accumulator.update(counts)
    report = {
        "panels": results,
        "owners": {k: u.owner(v) for k, v in control["owners"].items()},
        "stops": u.repeat_diagnostic(control["stops"], plan.reader),
        "visual": checks,
        "title_review": u.sensitivity(
            control["replays"], panels, plan.reader, copies=plan.all_inputs
        ),
        "calls": [dict(t) for t in totals],
    }
    if plan.all_inputs:
        report.update(
            repeat=other,
            historical=history_stats(panels),
            legacy=original,
        )
    else:
        # No transformed inputs or legacy tests are borrowed from a different reader.
        report["changes_since_previous"] = {
            k: u.stats(k, pairs[k][1], last)
            for k, (_, last) in panels.items()
            if k not in plan.fresh
        }
    if output:
        for case, entry in records.items():
            c.save(output / plan.details[case], entry)
        c.save(output / plan.review, review)
        if plan.all_inputs:
            c.save(output / plan.repeats, repeats)
        c.save(
            output / plan.output,
            {
                "control": control,
                "summary": c.fingerprint(report),
                "sha256": c.fingerprint([control, records, repeats, review]),
            },
        )
    if not runs:
        require(stored["summary"] == c.fingerprint(report), "Changed release totals")
    return (report, panels, review) if include_rows else report


def main(comparison=compute, plan=FULL, description=__doc__):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--source", type=Path, default=c.EVIDENCE)
    parser.add_argument("--runs", type=Path, help="Final release replay directory")
    parser.add_argument("--old", type=Path, help="Pre-study runs on the new holdout")
    parser.add_argument("--solo", type=Path, help="Serial diagnostics")
    parser.add_argument("--audit", type=Path, help="Figure reviews for these runs")
    parser.add_argument("--save", type=Path, help="New directory for checked results")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if not args.runs and any((args.old, args.solo, args.audit, args.save)):
        parser.error("Use --runs with fresh results")
    result = comparison(
        source=args.source,
        runs=args.runs,
        old=args.old,
        solo=args.solo,
        audit=args.audit,
        output=args.save,
    )
    if args.json:
        print(json.dumps(result, sort_keys=True, indent=2))
        return
    u.display(result)
    if plan.all_inputs:
        print("Historical first passes, all input types", result["historical"]["all"])
    for case in plan.fresh:
        groups = (
            ("archive_scans", "inspection", "digital", "negative_control")
            if case in u.reserve.FIGURES
            else ("uk_bridges", "new_bridges", "bridge_image", "bridge_scans")
        )
        for group in groups:
            item = result["panels"][case]["groups"][group]
            found = [m["dimensions"].get("correct", 0) for m in item["observations"]]
            print(case, group, "strict dimensions", *found, "of", item["targets"])


if __name__ == "__main__":
    main()
