"""Reconstruct the further bridge test, keeping automatic fields and OCR leads separate.

The first six panels are repeat runs. The 37 additional sheets were labelled
before either cross-check was run on them. The single dispute is a targeted
replay of a known failure, deliberately outside both accuracy denominators.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from . import compare_bridge_lines as q
else:
    import compare_bridge_lines as q

c, lines, require, read = q.c, q.lines, q.require, q.read
EXTENSION_SHA = "517da15f0251d18a1dfe491ab67e881a0e2d4a50690ae95965265a2e9a487b6d"
RELEASE = "d44a0991fe430fddead0096cad1b93a4dd1a3b1fd31503c4007b8497ad914651"
READERS = {
    q.FINAL: q.CHECKS[q.FINAL],
    RELEASE: "de7538764b1a6bff3b943cc73c7e213e91f57ab9",
}
FIELD = ("extension", "extension_mono")
OUTPUT = c.label_file("further-results")
REPEATS = c.label_file("further-repeats")


def manifest():
    spec = read(lines.EXTENSION)
    require(
        c.digest(lines.EXTENSION.read_bytes().replace(b"\r\n", b"\n")) == EXTENSION_SHA,
        "Changed extension references",
    )
    seen = set()
    for m in {
        *(file for file, _ in c.previous.GROUPS.values()),
        *(file for file, _ in c.scan.check.CASES.values()),
        *c.bridge.REFERENCES.values(),
        lines.SAMPLE,
    }:
        for f in read(m)["files"].values():
            for n in f.get("pages", []):
                seen.add((f["sha256"], n))
    hashes = {sha for sha, _ in seen}
    chosen = set()
    for key, f in spec["files"].items():
        u = urlsplit(f["url"])
        require(
            u.scheme == "https"
            and u.netloc in lines.HOSTS
            and not u.fragment
            and f["country"] in ("UK", "US", "AU")
            and (f["sha256"] in hashes) == bool(f.get("continuation")),
            f"Unexpected source or earlier exposure for {key}",
        )
        for n in f["pages"]:
            member = (f["sha256"], n)
            require(
                member not in seen and 1 <= n <= f["total"],
                f"Invalid extension page {key}@{n}",
            )
            seen.add(member)
            chosen.add(f"{key}@{n}")
    require(spec["targets"].keys() == chosen, "Missing or additional extension page")
    require(
        len({t["sheet_sha256"] for t in spec["targets"].values()}) == len(chosen),
        "Repeated extension drawing",
    )
    return spec


def groups(spec):
    """Treat the UK drawings, inspection sketches and international checks separately."""
    out = {}
    for k in spec["targets"]:
        source = spec["files"][k.partition("@")[0]]
        labels = [source["group"]]
        if source["country"] == "UK":
            labels.append("uk")
            if source["group"] != "forth_inspection":
                labels += ["design", "earlier_files" if source.get("continuation") else "new_files"]
        for label in labels:
            out.setdefault(label, []).append(k)
    return out


def matched(points, readings):
    """Count a value once only if the one-to-one correspondence is unambiguous."""
    hits = [
        [i for i, r in enumerate(readings) if c.scan.contains(r["bbox"], p["centre"])]
        for p in points
    ]
    uses = Counter(i for near in hits for i in near)
    return [
        len(near) == 1 and uses[near[0]] == 1 and readings[near[0]]["value_mm"] == point["value_mm"]
        for near, point in zip(hits, points, strict=True)
    ]


def comparison(rows, other, refs):
    """Compare like for like. Also report how many figures a person could inspect.

    A clash is never resolved by choosing the value that suits the reference.
    A point with any conflicting value remains in the denominator.
    """
    # The frozen pre-study reader can replay ordinary calls without this optional check.
    from uk_data_mcp.drawing_checks import paired_figures

    counts = Counter()
    conflicts = {}
    require(rows.keys() == other.keys() and rows.keys() <= refs.keys(), "Mismatched review set")
    for k, row in rows.items():
        cross = other[k]
        readings = row["readings"]
        extra = cross["dimensions"]
        linked = paired_figures(
            {"sha256": row["sha256"], "dimensions": readings},
            cross,
        )
        for pair in linked:
            counts["overlaps"] += 1
            if pair["disagree"]:
                counts["conflicts"] += 1
                conflicts.setdefault(k, []).append(pair)
        points = refs[k]["dimensions"]
        primary = matched(points, readings)
        second = matched(points, extra)
        manual = cross.get("manual_checks", [])
        for p, a, b in zip(points, primary, second, strict=True):
            reached = any(c.scan.contains(m["bbox"], p["centre"]) for m in manual)
            counts["points"] += 1
            counts["manual_area"] += reached
            counts["primary_value"] += a
            counts["bridge_value"] += b
            counts["both"] += a and b
            counts["bridge_alone"] += b and not a
            counts["primary_alone"] += a and not b
            # We cannot merge two incompatible readings. Withhold even
            # when the two boxes were too different to trigger a UI warning.
            different = any(
                c.scan.contains(m["bbox"], p["centre"]) and m["value_mm"] != p["value_mm"]
                for m in readings + extra
            )
            counts["potential_review"] += (a or b) and not different
            counts["possible_conflict"] += (a or b) and different
    return {"counts": dict(counts), "disputes": conflicts}


def example_results(case, main, pair):
    """Verify the baseline and new tool on exactly the same working bytes."""
    refs = read(lines.ALL[case])["targets"]
    stats = []
    traces = []
    for code, record in zip(READERS, pair, strict=True):
        panel = q.unpack(record, case, "after", code)
        rows = panel["rows"]
        result, items = q.extra_results(case, rows, main)
        result["review"] = comparison({k: main[k] for k in rows}, rows, refs)
        stats.append(result)
        traces.append(items)
    require(
        {k: r["sha256"] for k, r in traces[0].items()}
        == {k: r["sha256"] for k, r in traces[1].items()},
        "Different working images",
    )
    return stats, traces


def verify_audits(traces, review):
    require(review.keys() == traces.keys(), "Missing or extra audit set")
    result = {}
    for key, rows in traces.items():
        record = review[key]
        require(
            record["inputs"] == c.fingerprint({k: v["sha256"] for k, v in rows.items()}),
            "Different sheets in visual review",
        )
        result[key] = c.previous.verify_figure_review(rows, record)
    return result


def filter_rows(rows, keys):
    return {k: rows[k] for k in keys}


def cross_subset(rows, selected, refs):
    outcomes = {}
    for k in selected:
        title = rows[k]["title"] or {}
        outcomes[k] = [q.label(q.reference(refs[k], f), title.get(f + "_sha256")) for f in q.FIELDS]
    selected_rows = filter_rows(rows, selected)
    traces = {k: q.figures(row, refs[k]) for k, row in selected_rows.items()}
    return {
        "titles": q.title_counts(outcomes),
        "points": c.location_checks(traces, refs),
        "observations": sum(len(row["readings"]) for row in traces.values()),
        "status": dict(Counter(x["status"] for x in selected_rows.values())),
    }


def field_results(data):
    spec = manifest()
    refs = spec["targets"]
    report = {}
    traces = {}
    require(data.keys() == set(FIELD), "Missing extension set")
    for case, part in data.items():
        require(part.keys() == {"standard", "cross"}, "Expected two separate tests")
        standard, pair = q.standard_pair(part["standard"], case)
        checks, observations = example_results(case, pair[1], part["cross"])
        for stage, rows in zip(c.SIDES, pair, strict=True):
            traces[f"{case}-{stage}"] = rows
        for stage, rows in zip(("earlier", "current"), observations, strict=True):
            traces[f"{case}-{stage}"] = rows
        item = report[case] = {"standard": standard, "cross": checks, "groups": {}}
        panels = [v["sets"][case]["rows"] for v in part["cross"]]
        for group, keys in groups(spec).items():
            main = [filter_rows(r, keys) for r in pair]
            item["groups"][group] = {
                "standard": c.metrics(*main, refs, checked_points=True),
                "cross": [cross_subset(rows, keys, refs) for rows in panels],
                "review": comparison(main[1], filter_rows(panels[1], keys), refs),
            }
    return report, traces


def run_cases(main, supplement, data, checks, review):
    """The earlier six cases are drawn from the preceding supplemental receipt."""
    require(
        data.keys() == {"field", "digit"} and checks.keys() == lines.PANELS.keys(),
        "Missing or additional cross-check panel",
    )
    report, traces = field_results(data["field"])
    cases = {}
    report["earlier_panels"] = cases
    for case, record in checks.items():
        if case in q.FIELD:
            _, sides = q.standard_pair(supplement[case], case)
            rows = sides[1]
        else:
            rows = main["confirmation" if case == "images" else case][1]
        records = (supplement["extra"][case], record)
        result, observations = example_results(case, rows, records)
        cases[case] = result
        traces["current-" + case] = observations[1]
    digit, observations = example_results("digit", main["confirmation_mono"][1], data["digit"])
    report["disputed_digit"] = digit
    for stage, rows in zip(("earlier", "current"), observations, strict=True):
        traces["digit-" + stage] = rows
    if review is not None:
        report["visual"] = verify_audits(traces, review)
    return report


def load(earlier, current):
    def extra(path, key):
        return read(path / f"{key}-extra.json")

    def pair(key):
        return [extra(path, key) for path in (earlier, current)]

    data = {
        "field": {
            key: {
                "standard": {side: read(current / f"{key}-{side}.json") for side in c.SIDES},
                "cross": pair(key),
            }
            for key in FIELD
        },
        "digit": pair("digit"),
    }
    return data, {k: extra(current, k) for k in lines.PANELS}


def compute(source=c.EVIDENCE, *, earlier=None, current=None, audit=None, output=None):
    _, main = c.compute(source=source, include_rows=True)
    supplement = read(source / q.OUTPUT)
    require(
        supplement["reader_commits"] == q.CHECKS
        and c.fingerprint(supplement["panels"]) == supplement["sha256"],
        "Previous bridge records changed",
    )
    require(bool(earlier) == bool(current), "Supply the two cross-check directories")
    if current:
        data, checks = load(earlier, current)
        review = read(audit) if audit else None
    else:
        saved = read(source / OUTPUT)
        checks = read(source / REPEATS)
        data = saved["records"]
        review = saved["review"]
        require(
            saved["readers"] == READERS
            and saved["supplement"] == supplement["sha256"]
            and saved["sha256"] == c.fingerprint([data, checks, review]),
            "Changed panel or review",
        )
    report = run_cases(main, supplement["panels"], data, checks, review)
    if not current:
        require(saved["summary"] == c.fingerprint(report), "Changed further results")
    if output:
        require(review is not None, "A published receipt requires a visual review")
        c.save(
            output / OUTPUT,
            {
                "readers": READERS,
                "records": data,
                "review": review,
                "sha256": c.fingerprint([data, checks, review]),
                "supplement": supplement["sha256"],
                "summary": c.fingerprint(report),
            },
        )
        c.save(output / REPEATS, checks)
    return report


def display(report):
    for case in FIELD:
        for group in ("design", "forth_inspection", "australia", "us_records", "us_controls"):
            entry = report[case]["groups"][group]
            print(
                case,
                group,
                "standard",
                *[r["unique_nearby"] for r in entry["standard"]["observations"]],
            )
            print(case, group, "bridge", *[r["points"]["unique_nearby"] for r in entry["cross"]])
    for name, results in report["earlier_panels"].items():
        print(name, "repeat", *[r["review"]["counts"].get("bridge_value", 0) for r in results])
    print("Disputed digit", report["disputed_digit"][-1]["review"]["disputes"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=c.EVIDENCE, help="Main and supplemental receipts"
    )
    parser.add_argument("--earlier", type=Path, help="Earlier cross-check outputs")
    parser.add_argument("--current", type=Path, help="Current cross-check and standard outputs")
    parser.add_argument("--audit", type=Path, help="Visual review of figures in this run")
    parser.add_argument("--save", type=Path, help="New receipt directory")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if bool(args.earlier) != bool(args.current) or (not args.current and (args.audit or args.save)):
        parser.error("For new runs supply --earlier and --current together.")
    result = compute(
        args.source, earlier=args.earlier, current=args.current, output=args.save, audit=args.audit
    )
    if args.json:
        print(json.dumps(result, sort_keys=True, indent=2))
    else:
        display(result)


if __name__ == "__main__":
    main()
