"""Recount the serial bridge checks without changing the first-run totals.

Every change starts from the first run of that same reader on the same bytes.
Read local files by default. A fresh comparison needs all runs and visual reviews.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

if __package__:
    from . import compare_bridge_microfilm as film
else:
    import compare_bridge_microfilm as film

u, full, prior = film.u, film.full, film.prior
c, read, require = u.c, u.read, u.require
OUTPUT = "bridge-serial-2026-12-28.json"
CASES = (*u.SERIAL, *prior.PLAN.fresh, *film.PLAN.fresh)
BEFORE = {
    "reader_commit": c.bridge.READERS[c.READERS["before"]],
    "reader_sha256": c.READERS["before"],
    "transport": "stdio",
}


def runs(case):
    return ("before", "historical", "microfilm") if case == "trial27" else ("before", "microfilm")


def extra_cases():
    """The existing receipts already include some of the serial runs."""
    return {
        f"{case}-{side}"
        for case in CASES
        for side in runs(case)
        if case not in u.SERIAL or (side == "before" and case != "lines")
    }


def fresh_records(directory, audit, panels, historical):
    reviews = read(audit)
    require(reviews.keys() == extra_cases(), "Missing or extra visual reviews")
    result = {}
    for name, version, pairs in (
        ("before", BEFORE, panels),
        ("historical", prior.HISTORICAL, historical),
        ("microfilm", film.MICROFILM, panels),
    ):
        for case in CASES:
            key = f"{case}-{name}"
            if key not in reviews:
                continue
            folder = directory / name
            after = u.load_panel(
                folder, case, "before" if name == "before" else None, version=version
            )
            if case in ("structures", "highways"):
                require(
                    read(folder / f"{case}.json")["crosscheck_sha256"] is None,
                    "An extra check cannot replace the ordinary calls",
                )
            first = pairs[case][0 if name == "before" else 1]
            result[key] = {"delta": c.edits(first, after), "review": reviews[key]}
    return result


def comparison(case, first, again, reviews):
    require(
        first.keys() == again.keys() == reviews.keys() == set(runs(case)), "Wrong serial readers"
    )
    result = {"readers": {}}
    for name in runs(case):
        a, b = first[name], again[name]
        u.verify_rows(case, b)
        result["readers"][name] = {
            "load": u.stats(case, a, b),
            "stops": full.changes(a, b),
            "visual": u.audit_rows(b, reviews[name]),
            "changed_rows": sum(a[k] != b[k] for k in a),
        }
    a, b = again["before"], again["microfilm"]
    result["serial"] = u.stats(case, a, b)
    result["targets"] = full.breakdown(a, b)
    result["stops"] = full.changes(a, b)
    if "historical" in again:
        result["previous"] = u.stats(case, again["historical"], b)
    return result


def compute(source=c.EVIDENCE, *, directory=None, audit=None, output=None, include_rows=False):
    (base, _), _, (previous, _) = film.stages(source)
    _, panels, review = full.evaluate(
        film.PLAN, source, base | previous, None, None, None, None, None, True
    )
    result = evaluate(source, panels, review, previous, directory, audit, output)
    return result[:2] if include_rows else result[0]


def evaluate(source, panels, review, previous, directory=None, audit=None, output=None):
    """Use an already validated first run for both the viewer and the offline report."""
    lines = read(source / u.q.OUTPUT)
    require(
        lines["sha256"] == c.fingerprint(lines["panels"])
        and lines["support_sha256"] == c.fingerprint([lines["review"], lines["labels"]]),
        "Changed serial line results",
    )
    context = {
        "readers": {"before": BEFORE, "historical": prior.HISTORICAL, "microfilm": film.MICROFILM},
        "first": read(source / film.PLAN.output)["sha256"],
        "lines": [lines["sha256"], lines["support_sha256"]],
    }
    if directory:
        require(audit is not None, "Supply the figure reviews")
        data = fresh_records(directory, audit, panels, previous)
    else:
        require(audit is None and output is None, "Use --runs for new comparisons")
        stored = read(source / OUTPUT)
        data = stored["records"]
        require(stored["context"] == context, "Different serial trial")
    require(data.keys() == extra_cases(), "Unexpected serial inputs")
    report = {}
    groups = {}
    audits = {}
    for case in CASES:
        a, b = panels[case]
        first = {"before": a, "microfilm": b}
        if "historical" in runs(case):
            first["historical"] = previous[case][1]
        again = {}
        reviews = {}
        for side in runs(case):
            key = f"{case}-{side}"
            if key in data:
                require(set(data[key]) == {"delta", "review"}, "Unexpected diagnostic fields")
                again[side] = c.restore(first[side], data[key]["delta"])
                reviews[side] = data[key]["review"]
            elif side == "microfilm":
                again[side] = c.restore(b, read(source / film.PLAN.details[case])["serial"])
                reviews[side] = review[f"{case}:serial"]
            else:
                _, pair = u.q.standard_pair(lines["panels"]["solo"], case)
                again[side] = pair[0]
                reviews[side] = lines["review"]["solo-before"]
        report[case] = comparison(case, first, again, reviews)
        groups[case] = again
        audits[case] = reviews
    fingerprint = c.fingerprint([context, data, report])
    if directory:
        if output:
            c.save(output / OUTPUT, {"context": context, "records": data, "sha256": fingerprint})
    else:
        require(stored["sha256"] == fingerprint, "Changed serial comparisons")
    return report, groups, audits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=c.EVIDENCE)
    parser.add_argument(
        "--runs", type=Path, help="Separate before, historical and microfilm directories"
    )
    parser.add_argument("--audit", type=Path, help="Review of the additional serial panels")
    parser.add_argument("--save", type=Path, help="Directory for one new diagnostic receipt")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = compute(args.source, directory=args.runs, audit=args.audit, output=args.save)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
        return
    for case, result in report.items():
        for name, reader in result["readers"].items():
            info = reader["load"]
            sample = info["groups"]["all"]
            print(
                case,
                name,
                "first then serial",
                "stops",
                *(c["affected_inputs"] for c in info["calls"]),
                "limits",
                *(c["time_limited"] for c in info["calls"]),
                "exact",
                *(v["dimensions"].get("correct", 0) for v in sample["observations"]),
                "of",
                sample["targets"],
            )


if __name__ == "__main__":
    main()
