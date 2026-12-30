"""Compare the first automatic bridge reader with the pre-study version.

Reconstruct the intermediate study separately. Each change record starts
from a checked run on the same bytes. Never fill gaps with a later attempt,
an optional cross-check, a manual crop or a transcription correction.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from . import check_bridge_reserve as reserve
    from . import compare_bridge_extension as extension
else:
    import check_bridge_reserve as reserve
    import compare_bridge_extension as extension

u = reserve.update
q = extension.q
c, lines, read, require = q.c, q.lines, q.read, q.require
p, scan = c.previous, c.scan
AUTOMATIC = {
    "transport": "stdio",
    "reader_sha256": u.READER,
    "reader_commit": u.REVISION,
    "support_sha256": u.SUPPORT,
}
CASES = (*u.HISTORY, *u.bridge.CASES, *u.STANDARD, *reserve.CASES)
REVIEW_HISTORY = tuple(
    name + "_" + variant
    for name in ("supplement", "transfer", "stamps")
    for variant in scan.RENDERS
)
SERIAL = ("structures", "highways", "lines")
OUTPUT = c.label_file("automatic")
PER_CASE = {key: c.label_file("auto-" + key.replace("_", "-")) for key in CASES}
US = {"california", "calcasieu", "illinois", "louisiana_history"}


def check_reserve(case="reserve"):
    """Distinct sheets, including different sheets from one previously sampled source."""
    spec = reserve.manifest(case)
    final = case in reserve.FINAL
    proof = case in reserve.PROOF
    figure = case in reserve.FIGURES
    film = case in reserve.FILM
    trial = case in reserve.TRIAL or film
    late = case in reserve.LATE or trial
    hosts = reserve.hosts_for(case)
    previous = set()
    past_numbers = set()
    for path in {
        *(m for m, _ in p.GROUPS.values()),
        *(m for m, _ in scan.check.CASES.values()),
        *u.bridge.REFERENCES.values(),
        lines.SAMPLE,
        lines.EXTENSION,
        *([reserve.RESERVE] if final or proof or figure or late else []),
        *([reserve.HOLDOUT] if proof or figure or late else []),
        *([reserve.PROOF_PATH] if figure or late else []),
        *([reserve.FIGURE_PATH] if late else []),
        *([reserve.LATE_PATH] if trial else []),
        *([reserve.TRIAL_PATH] if film else []),
    }:
        prior = read(path)
        previous.update(
            (f["sha256"], n) for f in prior["files"].values() for n in f.get("pages", [])
        )
        for t in prior["targets"].values():
            if t.get("drawing_id_sha256"):
                past_numbers.add(t["drawing_id_sha256"])
            if t.get("drawing_id"):
                past_numbers.add(c.digest(t["drawing_id"].encode()))
    hashes = {sha for sha, _ in previous}
    sheets = set()
    ids = set()
    for k, f in spec["files"].items():
        url = urlsplit(f["url"])
        require(
            url.scheme == "https"
            and url.netloc in hosts
            and not url.fragment
            and (f["sha256"] in hashes) == bool(f.get("continuation")),
            f"Invalid source for {k}",
        )
        for n in f["pages"]:
            name = f"{k}@{n}"
            token = (f["sha256"], n)
            require(1 <= n <= f["total"] and token not in previous, "Previously used reserve sheet")
            previous.add(token)
            sheets.add(name)
            if figure:
                target = spec["targets"][name]
                require(
                    f["kind"] == "figure"
                    and not target["drawing_id_sha256"]
                    and not target["revision_sha256"]
                    and not target["marks"],
                    "Figure outside the dimension-only test",
                )
                continue
            if f["group"] not in US:
                code = spec["targets"][name]["drawing_id_sha256"]
                if (final and name in {"s21m0@28", "sc21f670@1"}) or (
                    proof and k in {"fn24f103", "fn24f903", "fn24f905"}
                ):
                    require(code is None, "Unexpected survey or archive identifier")
                    continue
                require(
                    # The two Otley sheets have local numbers 003 and 004.
                    # A different contract has those numbers on unrelated sheets.
                    code
                    and (code not in past_numbers or (proof and k == "f24ab1"))
                    and code not in ids,
                    f"Repeated UK number on {name}",
                )
                ids.add(code)
    require(
        sheets == spec["targets"].keys()
        and len(sheets) == len({t["sheet_sha256"] for t in spec["targets"].values()}),
        "Missing or repeated reserve sheets",
    )
    return spec


def source_path(case):
    base = case.partition("_")[0]
    if case in reserve.ALL:
        return reserve.reference(case)[0]
    if case in u.STANDARD:
        return lines.ALL[case]
    if case in (*u.HISTORY, *REVIEW_HISTORY):
        return p.GROUPS["scan-" + base][0]
    return u.bridge.REFERENCES[base]


def references(case):
    spec = read(source_path(case))
    if case in reserve.ALL:
        spec["targets"] = reserve.targets(case)
    if case.endswith("_degraded"):
        sizes = p.raster_sizes(source_path(case)) if case in (*u.HISTORY, *REVIEW_HISTORY) else {}
        spec["targets"] = {
            k: scan.rotated_targets(t, sizes[k] if sizes else t["size"])
            for k, t in spec["targets"].items()
            if not t.get("non_drawing") and not t.get("duplicate_of")
        }
    return spec


def verify_version(data, version=AUTOMATIC):
    require(all(data.get(k) == v for k, v in version.items()), "Unexpected automatic reader")


def load_panel(folder, case, stage=None, *, version=AUTOMATIC):
    record = read(folder / (case + ".json"))
    if stage:
        c.verify_reader(record, stage)
    else:
        verify_version(record, version)
    path = source_path(case)
    lock = c.digest(path.read_bytes().replace(b"\r\n", b"\n"))
    require(
        record["sets"].keys() == {case} and record["sources_sha256"] == {path.name: lock},
        "Changed sheets or source",
    )
    rows = record["sets"][case]["rows"]
    require(scan.summary(rows) == record["sets"][case]["summary"], "Stale automatic totals")
    return rows


def verify_rows(case, rows):
    """New sheets have a reference hash. Repeated sheets inherit the checked base hash."""
    if case in (*u.HISTORY, *REVIEW_HISTORY):
        manifest = source_path(case)
        copies = case.endswith(tuple("_" + x for x in scan.RENDERS))
        for k, row in rows.items():
            ref = p.reference_for(case, k, manifest, copies)
            p.verify_title(k, row, ref)
            p.verify_locations(row, ref)
            c.check_history(row, ref)
    else:
        spec = read(source_path(case))
        if case in reserve.ALL:
            spec["targets"] = reserve.targets(case)
            field = "mono_sha256" if case.endswith("_mono") else "sheet_sha256"
            require(
                all(row["sha256"] == spec["targets"][k][field] for k, row in rows.items()),
                "Unexpected reserve sheet or conversion",
            )
        c.verify_new(spec, case, c.panel(rows))


def is_bridge_scan(group, ref):
    return bool(
        ref.get("embedded_scan")
        or (not ref["text_layer"] and not ref.get("outlined") and group != "grantham")
    )


def groupings(spec, case):
    groups = {}
    for k, ref in spec["targets"].items():
        if ref.get("duplicate_of") or ref.get("non_drawing"):
            continue
        file = spec["files"][k.partition("@")[0]]
        name = file.get("group")
        tags = ["all"]
        if name:
            tags.append(name)
        if case in reserve.FIGURES:
            # Engineering illustrations and inspection sketches have no drawing title panel.
            tags.append("inspection" if file.get("known_project") else "paper")
            if name == "tame":
                tags.append("digital")
            elif not file.get("known_project"):
                tags.append("archive_scans")
            tags.append("image_only" if not ref["text_layer"] else "some_text")
            if not ref["dimensions"]:
                tags.append("negative_control")
        elif case in reserve.ALL:
            if name in US:
                tags.append("us")
            else:
                tags.extend(["uk", "known_project" if file.get("known_project") else "new_project"])
                tags.append("image_only" if not ref["text_layer"] else "some_text")
                family = ref.get("asset_family", "drainage" if name == "omr_culvert" else "bridge")
                if case in (*reserve.LATE, *reserve.TRIAL, *reserve.FILM):
                    tags.append(family)
                    if ref.get("imperial"):
                        tags.append("imperial")
                    if ref.get("revision_history"):
                        tags.append("repairs")
                    if ref.get("broken_encoding"):
                        tags.append("broken_encoding")
                    if not ref.get("dimensions"):
                        tags.append("no_selected_dimensions")
                    if ref.get("review_input"):
                        tags.append("converted")
                if name not in {"kishorn", "tfl"} and family == "bridge":
                    tags.append("uk_bridges")
                    if case in (
                        *reserve.FINAL,
                        *reserve.PROOF,
                        *reserve.LATE,
                        *reserve.TRIAL,
                        *reserve.FILM,
                    ):
                        tags.append("bridge_text" if ref["text_layer"] else "bridge_image")
                        # Some CAD exports draw the text as paths. Keep the original
                        # labels unchanged and separate those pages from paper scans.
                        if is_bridge_scan(name, ref):
                            tags.append("bridge_scans")
                        elif not ref["text_layer"]:
                            tags.append("no_text_cad")
                        if ref.get("companion_units"):
                            tags.append("companion_units")
                        if not file.get("known_project"):
                            tags.append("new_bridges")
                elif name == "tfl":
                    tags.append("status_control")
                if not ref.get("review_input"):
                    tags.append("uk_pdf")
        elif case in extension.FIELD:
            if file["country"] == "UK":
                tags.append("uk")
                if name != "forth_inspection":
                    tags.append("design")
        elif case in u.bridge.CASES and name in c.NEW_UK and not ref.get("known_identifier"):
            tags.extend(["uk", "image_only" if not ref["text_layer"] else "some_text"])
            if name in c.HIGHWAYS or k.startswith("TR010031-000941@"):
                tags.append("highway_schemes")
        for tag in set(tags):
            groups.setdefault(tag, []).append(k)
    return groups


def stats(case, a, b):
    p.paired(a, b)
    spec = references(case)
    refs = spec["targets"]
    groups = groupings(spec, case)
    require(set(groups["all"]) == p.included(a).keys(), "Changed drawing eligibility")

    # Include context pages in the calls. The score on each group uses drawings only.
    def compare(keys):
        return c.metrics(
            {k: a[k] for k in keys}, {k: b[k] for k in keys}, refs, checked_points=True
        )

    return {
        "calls": [dict(c.totals(rows)) for rows in (a, b)],
        "groups": {name: compare(keys) for name, keys in groups.items()},
    }


def audit_rows(rows, review):
    require(
        review["inputs"] == c.fingerprint({k: v["sha256"] for k, v in rows.items()}),
        "Different review inputs",
    )
    return p.verify_figure_review(rows, review)


def width_warnings(actual, expected, *, record_link_failure=False):
    """Require the same decisions and challenges. Report extra warnings on the scanned input."""
    baseline = expected["tests"]["original_as_issued"]
    measured = actual["tests"]["original_as_issued"]
    before = Counter(baseline["queries"])
    after = Counter(measured["queries"])
    # An attachment can fail its own check and break the return's survey
    # link. Only the paired diagnostic may report this specific regression.
    # Preserve both warnings in the receipt. No decision or edit may change.
    link = record_link_failure and after == before + Counter(["evidence_mismatch", "survey_link"])
    full = dict(expected["tests"], original_as_issued={**baseline, "queries": measured["queries"]})
    require(
        actual == {**expected, "tests": full}
        and before <= after
        and (
            link
            or set(after)
            <= {
                "document_mismatch",
                "measurement_unresolved",
                "evidence_mismatch",
                "revision_mismatch",
            }
        ),
        "Changed width decision, challenge or transcribed control",
    )
    return dict(after - before)


def owner(control, *, record_link_failure=False):
    """Preserve all 43 decisions, check all 64 substitutions and count changed warnings."""
    previous = p.receipt("public-highways-scan", p.FINAL)
    expected = p.receipt("width-scan", p.FINAL)
    spec = read(scan.nh.SAMPLE)
    report = control["national"]
    data = report["rows"]
    require(set(control) == {"national", "width", "large"}, "Missing owner check")
    width_extra = width_warnings(
        control["width"], expected, record_link_failure=record_link_failure
    )
    require(
        report == {**previous, "rows": data}
        and data.keys() == previous["rows"].keys()
        and report["summary"] == scan.nh.summarize(spec, data),
        "Changed owner totals",
    )
    changed_queries = []
    failed = []
    challenges = 0
    for key, r in data.items():
        old = previous["rows"][key]
        require(
            all(r[k] == old[k] for k in ("bytes", "sha256", "score", "source", "status"))
            and r["queries"].keys() == old["queries"].keys(),
            "Changed owner control",
        )
        if r["queries"] != old["queries"]:
            changed_queries.append(key)
        for role, codes in r["queries"].items():
            challenges += 1
            expected_code = (
                "document_mismatch" if role in ("issued", "returned") else "evidence_mismatch"
            )
            if expected_code not in codes:
                failed.append([key, role])
    require(challenges == 64 and not failed, "Missing substitution warning")
    large = control["large"]
    expected_large = {
        k
        for k, r in data.items()
        if r["source"] == "page" and data[k.partition("@")[0]]["issues"] == ["size_limit"]
    }
    require(
        large["transport"] == "loopback-asgi" and large["rows"].keys() == expected_large,
        "Changed isolated-page set",
    )
    for k, row in large["rows"].items():
        file, _, n = k.partition("@")
        doc = row["source_document"]
        require(
            doc["sha256"] == spec["files"][file]["sha256"]
            and doc["page"] == int(n) <= doc["pages"] <= 500
            and all(row[field] == data[k][field] for field in ("sha256", "status", "score")),
            f"Changed page evidence for {k}",
        )

    def warnings(rows):
        return dict(Counter(issue for r in rows.values() for issue in r["issues"]))

    return {
        "scores": report["summary"],
        "substitutions": challenges,
        "changed_queries": sorted(changed_queries),
        "width_controls": len(expected["tests"]),
        "width_extra_warnings": width_extra,
        "warnings": [warnings(previous["rows"]), warnings(data)],
        "isolated_pages": len(expected_large),
        "isolated_warnings": warnings(large["rows"]),
    }


def load_owner(folder):
    return {
        n: read(folder / (n + (".json" if n == "large" else "-after.json")))
        for n in ("national", "width", "large")
    }


def repeat_diagnostic(retry, version=AUTOMATIC):
    """These were selected by the previous release. Count both calls on every selected input."""
    verify_version(retry, version)
    require(retry["selection"] == p.FINAL, "Different stop selection")
    data = retry["sets"]
    p.verify_retries({"reader": p.FINAL, "transport": "stdio", "sets": data})
    flat = {case + "/" + k: r for case, rows in data.items() for k, r in rows.items()}
    return {
        **dict(c.totals(flat)),
        "stopped": sorted(
            k for k, r in flat.items() if r["status"] == "stopped" or not r["queries"]
        ),
        "limits": dict(
            Counter(issue for r in flat.values() for issue in r["issues"] if "limit" in issue)
        ),
    }


def sensitivity(replays, final, version=AUTOMATIC, *, copies=True):
    """Score a title correction only when the specific reading can be reconfirmed."""
    result = {}
    changes = q.labels.changes()
    scope = {"original", "copies"} if copies else {"original"}
    require(replays.keys() == scope, "Missing transcription records")
    for kind, record in replays.items():
        verify_version(record, version)
        cases = record["sets"]
        endings = [""] if kind == "original" else ["_" + s for s in scan.RENDERS]
        require(
            record["review_sha256"] == q.labels.PIN
            and cases.keys() == {k + end for k in changes for end in endings},
            "Changed transcription inputs",
        )
        for case, rows in cases.items():
            if case in final:
                result[case] = q.changed_titles(
                    case, "automatic", changes[case.partition("_")[0]], rows, final[case][1]
                )
    return result


def bases(source):
    """Recover the baseline and intermediate results without relying on printed summaries."""
    _, main = c.compute(source=source, include_rows=True)
    study = read(source / q.OUTPUT)
    require(
        study["reader_commits"] == q.CHECKS and study["sha256"] == c.fingerprint(study["panels"]),
        "Changed first field set",
    )
    further = read(source / extension.OUTPUT)
    require(
        further["readers"] == extension.READERS
        and further["supplement"] == study["sha256"]
        and further["sha256"]
        == c.fingerprint([further["records"], read(source / extension.REPEATS), further["review"]]),
        "Changed further field set",
    )
    extension.manifest()
    for case in q.FIELD:
        _, main[case] = q.standard_pair(study["panels"][case], case)
    for case in extension.FIELD:
        _, main[case] = q.standard_pair(further["records"]["field"][case]["standard"], case)
    return main


def make_record(case, base, folder, old, middle, solo):
    record = {}
    if case in reserve.CASES:
        a = load_panel(old, case, "before")
        b = load_panel(middle, case, "after")
        record["baseline"] = a
        record["intermediate"] = c.edits(a, b)
    else:
        a, b = base[case]
    current = load_panel(folder, case)
    record["automatic"] = c.edits(b, current)
    if case in SERIAL:
        record["serial"] = c.edits(current, load_panel(solo, case))
    return record


def evaluate(case, base, record, review):
    expected = {"automatic"}
    audit = {}
    if case in reserve.CASES:
        expected.update(("baseline", "intermediate"))
        a = record["baseline"]
        b = c.restore(a, record["intermediate"])
        for stage, rows in (("old", a), ("b", b)):
            verify_rows(case, rows)
            label = case + ":" + stage
            audit[label] = audit_rows(rows, review[label])
    else:
        a, b = base[case]
    current = c.restore(b, record["automatic"])
    verify_rows(case, current)
    audit[case] = audit_rows(current, review[case])
    report = stats(case, a, current)
    if case in reserve.CASES:
        report["intermediate"] = stats(case, a, b)
    if case in SERIAL:
        expected.add("serial")
        again = c.restore(current, record["serial"])
        verify_rows(case, again)
        label = case + ":serial"
        audit[label] = audit_rows(again, review[label])
        report["serial"] = stats(case, a, again)
        report["serial_changes"] = stats(case, current, again)
    require(record.keys() == expected, "Missing or additional runs")
    return report, (a, current), audit


def compute(
    source=c.EVIDENCE,
    *,
    runs=None,
    old=None,
    middle=None,
    solo=None,
    audit=None,
    output=None,
    include_rows=False,
    include_repeats=False,
):
    check_reserve()
    main = bases(source)
    if runs:
        require(all((old, middle, solo, audit)), "Missing additional runs or visual checks")
        review = read(audit)
        control = {
            "readers": AUTOMATIC,
            "reserve": reserve.LOCK,
            "owners": {"first": load_owner(runs), "serial": load_owner(solo)},
            "stops": read(runs / "stops.json"),
            "replays": {
                "original": read(runs / "labels.json"),
                "copies": read(runs / "labels_copies.json"),
            },
        }
        records = {case: make_record(case, main, runs, old, middle, solo) for case in CASES}
    else:
        saved = read(source / OUTPUT)
        control = saved["control"]
        review = saved["review"]
        records = {case: read(source / name) for case, name in PER_CASE.items()}
        require(
            c.fingerprint([control, records, review]) == saved["sha256"],
            "Changed automatic records",
        )
    require(
        control["readers"] == AUTOMATIC
        and control["reserve"] == reserve.LOCK
        and control["owners"].keys() == {"first", "serial"},
        "Changed versions or owner runs",
    )
    results = {}
    panels = {}
    audits = {}
    for case in CASES:
        outcome, pair, checks = evaluate(case, main, records[case], review)
        results[case] = outcome
        panels[case] = pair
        audits.update(checks)
    require(audits.keys() == review.keys(), "Different visual scope")
    totals = [Counter(), Counter()]
    for group in results.values():
        for total, counts in zip(totals, group["calls"], strict=True):
            total.update(counts)
    report = {
        "panels": results,
        "owners": {k: owner(v) for k, v in control["owners"].items()},
        "stops": repeat_diagnostic(control["stops"]),
        "visual": audits,
        "title_review": sensitivity(control["replays"], panels),
        "calls": [dict(x) for x in totals],
    }
    if output:
        for case, record in records.items():
            c.save(output / PER_CASE[case], record)
        c.save(
            output / OUTPUT,
            {
                "control": control,
                "review": review,
                "summary": c.fingerprint(report),
                "sha256": c.fingerprint([control, records, review]),
            },
        )
    if not runs:
        require(saved["summary"] == c.fingerprint(report), "Changed automatic totals")
    if include_rows and include_repeats:
        for _, _, _, cases in c.old_groups():
            for case in cases:
                panels.setdefault(case, main[case])
    return (report, panels, review) if include_rows else report


def display(report):
    print(
        "Before and updated readers. Count only a value at the right position with the right feature."
    )
    print(
        "Case and subset               Sheets        ID + issue         Dimensions    Named dimensions"
    )
    for case, panel in report["panels"].items():
        group = "uk" if "uk" in panel["groups"] else "all"
        for stage, record in [
            ("first", panel),
            *([("serial", panel["serial"])] if "serial" in panel else []),
        ]:
            stats = record["groups"][group]
            a, b = stats["observations"]
            pair = stats["pair"]

            def difference(x, y, n):
                return f"{x} > {y} / {n}"

            print(
                f"{case + ' ' + (group if stage == 'first' else stage):<30}{stats['sheets']:>6}  "
                f"{difference(pair['before'], pair['after'], pair['eligible']):>16}  "
                f"{difference(a['dimensions'].get('correct', 0), b['dimensions'].get('correct', 0), stats['targets']):>17}  "
                f"{difference(a['labelled_correct'], b['labelled_correct'], stats['labelled_targets']):>17}"
            )
    print("Calls including repeats and controls", report["calls"])
    print("National Highways", report["owners"]["first"])
    print("Serial replay of previous failures", report["stops"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=c.EVIDENCE, help="Directory with interim study receipts"
    )
    parser.add_argument(
        "--runs",
        type=Path,
        help="Updated results from check_bridge_update and check_bridge_reserve",
    )
    parser.add_argument("--old", type=Path, help="Baseline reserve runs")
    parser.add_argument("--middle", type=Path, help="Intermediate reserve runs")
    parser.add_argument("--solo", type=Path, help="Serial diagnostic runs")
    parser.add_argument("--audit", type=Path, help="Independent reading checks for these runs")
    parser.add_argument("--save", type=Path, help="New directory for checked records")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if not args.runs and any((args.old, args.middle, args.solo, args.audit, args.save)):
        parser.error("Use --runs with fresh inputs")
    result = compute(
        source=args.source,
        runs=args.runs,
        old=args.old,
        middle=args.middle,
        solo=args.solo,
        audit=args.audit,
        output=args.save,
    )
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        display(result)


if __name__ == "__main__":
    main()
