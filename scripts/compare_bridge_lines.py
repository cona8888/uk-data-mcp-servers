"""Verify the single-sheet cross-check, last field sample and title errata.

Reconstruct the ordinary benchmark first. Its input hashes and recorded
verdicts link the optional reader and the re-read to the same images.
Keep the original (locked) results unchanged throughout.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

if __package__:
    from . import check_bridge_lines as lines
    from . import review_bridge_labels as labels
else:
    import check_bridge_lines as lines
    import review_bridge_labels as labels

c = labels.comparison
read, require = c.read, c.require
EVIDENCE = c.EVIDENCE
OUTPUT = c.label_file("lines")
SAMPLE_SHA = "bea2259cfad73f9488184f8600480dbd836c04c09d47c9b1fe5fbdf30847b715"
FIRST = "3ab3716a7797cdeace77d1bdede202f40057d64c48d03cc3377141c3b0ad7e5c"
FINAL = "26b42c7371accab922e8ef8c473112fd2b24549c1d47ac3e117a73c437e894e3"
CHECKS = {
    FIRST: "1f712149297de1504a73bd41f423763fe9f5fd7c",
    FINAL: "a4139ff39e7d40cd633ad736545c4da6fe71ef9e",
}
FIELD = ("lines", "lines_mono")
DEV = ("structures", "highways", "images", "archive")
FIELDS = ("drawing_id", "revision")


def label(expected, candidate):
    if expected is None:
        return "blank" if candidate is None else "spurious"
    if candidate is None:
        return "unresolved"
    return "correct" if expected == candidate else "wrong"


def pair(scores):
    if not {"spurious", "blank"}.isdisjoint(scores):
        return None
    return next(s for s in ("wrong", "unresolved", "correct") if s in scores)


def title_counts(results):
    counts = {key: Counter() for key in (*FIELDS, "pair")}
    for scores in results.values():
        for key, score in zip(FIELDS, scores, strict=True):
            counts[key][score] += 1
        outcome = pair(scores)
        if outcome:
            counts["pair"][outcome] += 1
    return {k: dict(v) for k, v in counts.items()}


def reference(ref, field, correction=None):
    if correction and correction["field"] == field:
        return correction["revised"]
    if field + "_sha256" in ref:
        return ref[field + "_sha256"]
    return c.digest(ref[field].encode()) if ref[field] is not None else None


def changed_titles(case, side, changes, reviewed, originals):
    """Report separate sensitivity to re-transcription. Never replace a missing result."""
    source = case.partition("_")[0]
    spec = read(c.bridge.REFERENCES[source])
    require(changes.keys() == reviewed.keys(), "Incomplete re-read")
    original = {}
    revised = {}
    differences = {}
    for key, row in originals.items():
        ref = spec["targets"][key]
        if (
            ref.get("known_identifier")
            or spec["files"][key.partition("@")[0]]["group"] not in c.NEW_UK
        ):
            continue
        scores = {k: row["score"][k] for k in FIELDS}
        original[key] = tuple(scores.values())
        if key in changes:
            edit = changes[key]
            value = reviewed[key]
            field = edit["field"]
            require(
                value["sha256"] == row["sha256"]
                and value["status"] in {"partial", "ok", "stopped"}
                and (value["candidate"] is None or re.fullmatch("[0-9a-f]{64}", value["candidate"]))
                and (value["status"] != "stopped" or value["candidate"] is None),
                f"Invalid re-read {side} {case} {key}",
            )
            if (
                value["status"] == "stopped"
                or row["status"] == "stopped"
                or label(edit["locked"], value["candidate"]) != scores[field]
            ):
                differences[key] = "unconfirmed"
            else:
                scores[field] = label(edit["revised"], value["candidate"])
                if scores[field] != row["score"][field]:
                    differences[key] = scores[field]
        revised[key] = tuple(scores.values())
    require(changes.keys() <= original.keys(), "Change outside new UK sample")
    return {
        "locked": title_counts(original),
        "sensitivity": title_counts(revised),
        "changes": differences,
    }


def check_labels(replays, all_rows):
    changes = labels.changes()
    results = {}
    for side, sources in labels.STAGES.items():
        for suffix, ends in (("", ("",)), ("_copies", tuple("_" + x for x in c.scan.RENDERS))):
            key = f"labels{suffix}-{side}"
            record = replays[key]
            c.verify_reader(record, side)
            blocks = record["sets"]
            require(
                record["review_sha256"] == labels.PIN
                and blocks.keys() == {k + end for k in sources for end in ends},
                "Invalid correction panels",
            )
            results[key] = {}
            for case, rows in blocks.items():
                panel = "trial_" + case if side == "trial" else case
                orig = all_rows[panel][0 if side == "before" else 1]
                results[key][case] = changed_titles(
                    case, side, changes[case.partition("_")[0]], rows, orig
                )
    require(results.keys() == replays.keys(), "Unexpected correction replay")
    return results


def box(b):
    return (
        isinstance(b, list)
        and len(b) == 4
        and all(type(i) is int for i in b)
        and 0 <= b[0] < b[2] <= 1000
        and 0 <= b[1] < b[3] <= 1000
    )


def figures(row, ref):
    from uk_data_mcp.bridge_check.linework import mm

    dims = row["dimensions"]
    free = []
    for index, value in enumerate(dims):
        suffix = value["printed"].endswith("m")
        note = None if suffix else {"unit": "mm"}
        require(
            value["method"] == "ocr"
            and value["kind"] == "unassigned"
            and value["rotate_ccw"] in (0, 90, 180, 270)
            and (
                "unit_rotate_ccw" not in value
                or (
                    not suffix
                    and "check_orientation" in row["issues"]
                    and value["unit_rotate_ccw"] in (90, 270)
                )
            )
            and value["line_type"] in ("leader", "opposing_arrows")
            and value["unit_basis"] == ("printed_suffix" if suffix else "general_note")
            and value["value_mm"] is not None
            and mm(value["printed"], note) == value["value_mm"]
            and box(value["bbox"])
            and box(value["line_bbox"])
            and box(value["unit_bbox"])
            and (value["unit_bbox"] == value["bbox"]) == suffix,
            "Invalid cross-check number, unit or position",
        )
        if not any(c.scan.contains(value["bbox"], t["centre"]) for t in ref["dimensions"]):
            free.append(index)
    for check in row.get("manual_checks", []):
        require(
            check.keys() == {"bbox", "reason", "rotate_ccw"}
            and check["reason"] == "read_original"
            and box(check["bbox"])
            and check["rotate_ccw"] in (0, 90, 180, 270),
            "Manual checks must not supply values",
        )
    return {"sha256": row["sha256"], "readings": dims, "off_panel": free}


def verify_extra(row, raw, *, final):
    require(row["sha256"] == raw["sha256"], "Different page supplied to cross-check")
    title = row["title"]
    if row["status"] != "review":
        require(
            row["status"] in {"unreadable", "render_limit", "stopped"}
            and title is None
            and not row["issues"]
            and not row["dimensions"]
            and not row.get("manual_checks"),
            "Invalid failed cross-check",
        )
        return
    if final:
        require(isinstance(row.get("manual_checks"), list), "Omitted manual checks")
    require(
        ("check_dimensions_manually" in row["issues"]) == (not row["dimensions"])
        and ("check_title_manually" in row["issues"])
        == (not title or title["revision_sha256"] is None),
        "Missing cross-check warning",
    )
    if title:
        require(
            re.fullmatch("[0-9a-f]{64}", title["drawing_id_sha256"])
            and box(title["bbox"])
            and box(title["revision_bbox"])
            and (
                title["revision_sha256"] is None
                or re.fullmatch("[0-9a-f]{64}", title["revision_sha256"])
            ),
            "Invalid cross-check title",
        )


def extra_results(case, rows, standard, *, final=True):
    spec = read(lines.ALL[case])
    refs = {
        k: r
        for k, r in spec["targets"].items()
        if not r.get("non_drawing")
        and (case != "images" or (r.get("scan") and not r["text_layer"]))
        and (case != "digit" or k == lines.DIGIT)
    }
    require(rows.keys() == refs.keys(), "Incomplete cross-check")
    edits = labels.changes()["confirmation"] if case == "images" else {}
    traces = {}
    scores = {}
    revised = {}
    for k, row in rows.items():
        verify_extra(row, standard[k], final=final)
        traces[k] = figures(row, refs[k])
        title = row["title"] or {}
        for target, change in ((scores, None), (revised, edits.get(k))):
            target[k] = [
                label(reference(refs[k], field, change), title.get(field + "_sha256"))
                for field in FIELDS
            ]
    report = {
        "pages": len(rows),
        "status": dict(Counter(r["status"] for r in rows.values())),
        "issues": dict(Counter(i for r in rows.values() for i in r["issues"])),
        "titles": title_counts(scores),
        "manual_checks": sum(len(r.get("manual_checks", [])) for r in rows.values()),
        "observations": sum(len(r["dimensions"]) for r in rows.values()),
        "points": c.location_checks(traces, refs),
    }
    if edits:
        report["revised_reference"] = title_counts(revised)
    return report, traces


def unpack(record, case, side, code=None):
    c.verify_reader(record, side)
    path = lines.ALL[case]
    lock = c.digest(path.read_bytes().replace(b"\r\n", b"\n"))
    require(
        (case not in FIELD or lock == SAMPLE_SHA)
        and record["sources_sha256"] == {path.name: lock}
        and record["crosscheck_sha256"] == code
        and record["sets"].keys() == {case},
        "Different source, reader or panel",
    )
    return record["sets"][case]


def standard_pair(record, case):
    spec = read(lines.ALL[case])
    pair = []
    for side in c.SIDES:
        block = unpack(record[side], case, side)
        c.verify_new(spec, case, block)
        pair.append(block["rows"])
    a, b = pair
    c.previous.paired(a, b)
    refs = spec["targets"]
    by_group = {}
    for key in a:
        group = spec["files"][key.partition("@")[0]]["group"]
        old, new = by_group.setdefault(group, ({}, {}))
        old[key] = a[key]
        new[key] = b[key]
    stats = c.metrics(a, b, refs, checked_points=True)
    stats["subsets"] = {
        group: c.metrics(*values, refs, checked_points=True) for group, values in by_group.items()
    }
    return stats, pair


def check_panels(main, data, review=None):
    """Keep the first attempt, the frozen reader, and serial repeats in distinct columns."""
    report = {}
    traces = {}
    standard = {k: main["confirmation" if k == "images" else k][1] for k in DEV}
    for case in FIELD:
        stats, rows = standard_pair(data[case], case)
        standard[case] = rows[1]
        report[case] = stats
        for side, items in zip(c.SIDES, rows, strict=True):
            traces[f"{case}-{side}"] = items
    if "solo" in data:
        stats, rows = standard_pair(data["solo"], "lines")
        report["solo"] = stats
        for side, items in zip(c.SIDES, rows, strict=True):
            traces[f"solo-{side}"] = items
    for name, code, cases in (("first", FIRST, DEV), ("extra", FINAL, tuple(lines.PANELS))):
        if name == "first" and name not in data:
            continue
        require(data[name].keys() == set(cases), "Wrong set of optional checks")
        report[name] = {}
        for case in cases:
            panel = unpack(data[name][case], case, "after", code)
            stats, items = extra_results(case, panel["rows"], standard[case], final=code == FINAL)
            report[name][case] = stats
            traces[f"{name}-{case}"] = items
    if review is not None:
        require(review.keys() == traces.keys(), "Missing or extra visual reviews")
        report["visual"] = {}
        for case, items in traces.items():
            audit = review[case]
            require(
                audit["inputs"] == c.fingerprint({k: r["sha256"] for k, r in items.items()}),
                "Different inputs for visual review",
            )
            report["visual"][case] = c.previous.verify_figure_review(items, audit)
    return report


def load(runs, cross, solo, initial):
    def ordinary(folder, case):
        return {side: read(folder / f"{case}-{side}.json") for side in c.SIDES}

    def checks(folder, cases):
        return {case: read(folder / f"{case}-extra.json") for case in cases}

    data = {k: ordinary(runs, k) for k in FIELD}
    data["extra"] = checks(cross, lines.PANELS)
    if initial:
        data["first"] = checks(initial, DEV)
    if solo:
        data["solo"] = ordinary(solo, "lines")
    return data


def compute(
    source=EVIDENCE, *, runs=None, cross=None, solo=None, initial=None, audit=None, output=None
):
    _, main = c.compute(source=source, include_rows=True)
    if runs is None:
        saved = read(source / OUTPUT)
        require(
            saved["reader_commits"] == CHECKS and saved["sha256"] == c.fingerprint(saved["panels"]),
            "Changed records or versions",
        )
        data = saved["panels"]
        require(
            data.keys() == {*FIELD, "extra", "first", "solo"} and saved["review"] is not None,
            "Missing published trial or audit",
        )
        review = saved["review"]
        replays = saved["labels"]
    else:
        data = load(runs, cross, solo, initial)
        replays = {
            f"labels{suffix}-{side}": read(runs / f"labels{suffix}-{side}.json")
            for side in labels.STAGES
            for suffix in ("", "_copies")
        }
        review = read(audit) if audit else None
    result = check_panels(main, data, review)
    result["title_review"] = check_labels(replays, main)
    if runs is None:
        require(
            saved["summary_sha256"] == c.fingerprint(result)
            and saved["support_sha256"] == c.fingerprint([review, replays]),
            "Different supplementary results",
        )
    if output:
        c.save(
            output / OUTPUT,
            {
                "reader_commits": CHECKS,
                "panels": data,
                "sha256": c.fingerprint(data),
                "labels": replays,
                "review": review,
                "summary_sha256": c.fingerprint(result),
                "support_sha256": c.fingerprint([review, replays]),
            },
        )
    return result


def display(report):
    for key in (*FIELD, "solo"):
        if key not in report:
            continue
        info = report[key]
        print(key, *(o["unique_nearby"] for o in info["observations"]))
    for name in ("first", "extra"):
        for key, record in report.get(name, {}).items():
            print(
                name,
                key,
                record["status"],
                record["titles"]["pair"],
                record["observations"],
                "figures",
                record["points"]["unique_nearby"],
            )
            if "revised_reference" in record:
                print("   revised references", record["revised_reference"]["pair"])
    for stage, record in report["title_review"].items():
        for key, item in record.items():
            if item["changes"]:
                print(
                    stage,
                    key,
                    item["locked"]["pair"],
                    "->",
                    item["sensitivity"]["pair"],
                    item["changes"],
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=EVIDENCE, help="Paired main benchmark receipts"
    )
    parser.add_argument("--runs", type=Path, help="Ordinary stdio and title re-read results")
    parser.add_argument("--cross", type=Path, help="Six optional panels")
    parser.add_argument("--initial", type=Path, help="Original cross-check development outputs")
    parser.add_argument("--solo", type=Path, help="Serial repeat of the 24 originals")
    parser.add_argument("--audit", type=Path, help="Visual review of the returned numbers")
    parser.add_argument("--save", type=Path, help="New receipt directory")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if bool(args.runs) != bool(args.cross) or (
        not args.runs and any((args.initial, args.solo, args.audit, args.save))
    ):
        parser.error("Use --runs and --cross together for a new comparison.")
    result = compute(
        source=args.source,
        runs=args.runs,
        cross=args.cross,
        solo=args.solo,
        initial=args.initial,
        audit=args.audit,
        output=args.save,
    )
    if args.json:
        print(json.dumps(result, sort_keys=True, indent=2))
    else:
        display(result)


if __name__ == "__main__":
    main()
