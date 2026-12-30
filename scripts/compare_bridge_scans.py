"""Compare two installed Groundwork readers offline using paired, page-level evidence.

Run without arguments to check the published results. --runs reads fresh local
outputs instead. --save writes a new set of compact receipts, never source PDFs.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from . import check_bridge_scans as bridge
else:
    import check_bridge_scans as bridge

previous, scan, require = bridge.compare, bridge.scan, bridge.require
read, digest = previous.read, scan.nh.digest
DATE = "2026-12-27"
EVIDENCE = previous.PUBLIC
LOCK = "cd0302a0bd2133d662734f5cb2ad9f6116afbd69457105b04d778e9090c60f15"
LOCKS = {
    "challenge": LOCK,
    "confirmation": "b7bbe4bc44147ef24fa642a5fc3a7f9793cc6eb9766962a701ef10d390f99e56",
    "archive": "531bc755b40645d23e150e8332131cc9d2b39282489d941b2c7c34f7c4ce7410",
}
SIDES = ("before", "after")
REVIEW_GROUPS = ("structures", "highways", "supplement", "stamps", "transfer")
READERS = dict(zip(("before", "trial", "after"), bridge.READERS, strict=True))
NEW_UK = {
    "northumberland",
    "newark",
    "other_uk",
    "archive_uk",
    "a417",
    "a1_options",
    "rail_plans",
    "essex",
    "a57",
    "derby",
    "structures_east",
}
HIGHWAYS = {
    "newark",
    "northumberland",
    "a417",
    "a1_options",
    "structures_east",
    "derby",
    "a57",
    "smithy",
}


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def fingerprint(value):
    return digest(compact(value))


def save(path, value):
    """One entry per line for the larger repeat panels, stable on Windows and Unix."""
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write("{\n")
        for i, (name, case) in enumerate(sorted(value.items())):
            if i:
                f.write(",\n")
            f.write("  " + json.dumps(name) + ": " + compact(case).decode("ascii"))
        f.write("\n}\n")


def edits(old, new):
    """Changed row fields and a checksum of each complete receipt, including untouched rows."""
    previous.paired(old, new)
    delta = {}
    for key, row in new.items():
        if row == old[key]:
            continue
        delta[key] = {
            "set": {k: v for k, v in row.items() if k not in old[key] or old[key][k] != v}
        }
        drop = old[key].keys() - row.keys()
        if drop:
            delta[key]["remove"] = sorted(drop)
    return {"base": fingerprint(old), "result": fingerprint(new), "changes": delta}


def restore(old, delta):
    require(set(delta) == {"base", "result", "changes"}, "Unknown delta fields")
    require(fingerprint(old) == delta["base"], "Wrong base rows")
    result = old.copy()
    for key, change in delta["changes"].items():
        require(key in old and change.keys() <= {"set", "remove"}, "Unknown row or edit")
        row = old[key].copy()
        for name in change.get("remove", []):
            require(name in row and name not in change["set"], "Inconsistent edit")
            del row[name]
        result[key] = {**row, **change["set"]}
    require(fingerprint(result) == delta["result"], "Changed row data")
    previous.paired(old, result)
    return result


def check_history(row, target):
    boxes = row.get("history_boxes", [])
    for box in boxes:
        left, top, right, bottom = box
        require(
            all(type(n) is int for n in box)
            and 0 <= left < right <= 1000
            and 0 <= top < bottom <= 1000,
            "Invalid history box",
        )
    match = any(
        mark["kind"] == "revision" and scan.contains(box, mark["centre"])
        for mark in target.get("marks", [])
        for box in boxes
    )
    # An OCR deadline can interrupt a pass after it appended a dated
    # amendment hint but before the caller received its specific warning.
    # Validate the review-only evidence separately and count these cases.
    partial = (
        match
        and row.get("status") == "partial"
        and row.get("score", {}).get("as_built") == "unresolved"
        and {"ocr_time_limit", "check_stamp_text"} <= set(row.get("issues", ()))
        and not row.get("has_stamp")
        and not row.get("mark_boxes")
    )
    require(
        row.get("history_matches", False) is match
        and (
            not boxes
            or (row["hint_only"] and ("check_revision_history" in row["issues"] or partial))
        ),
        "Unsupported revision history hint",
    )


def check_manifest(name="challenge"):
    """The Smithy Lane appendix is an explicit continuation. Check other files for reuse."""
    manifest = bridge.REFERENCES[name]
    spec = read(manifest)
    require(digest(manifest.read_bytes().replace(b"\r\n", b"\n")) == LOCKS[name], "Changed labels")
    hashes, urls, seen, earlier = set(), set(), set(), set()
    prior_numbers = set()
    history = {m for m, _ in previous.GROUPS.values()} | {p for p, _ in scan.check.CASES.values()}
    if name in {"confirmation", "archive"}:
        history.add(bridge.MANIFEST)
    if name == "archive":
        history.add(bridge.CONFIRMATION)
    for path in history:
        prior = read(path)
        prior_numbers.update(
            t["drawing_id_sha256"] for t in prior["targets"].values() if t.get("drawing_id_sha256")
        )
        prior_numbers.update(
            digest(t["drawing_id"].encode())
            for t in prior["targets"].values()
            if t.get("drawing_id")
        )
        for file in prior["files"].values():
            hashes.add(file["sha256"])
            urls.add(file["url"])
            earlier.update((file["sha256"], n) for n in file.get("pages", []))
    keys = set()
    for f, source in spec["files"].items():
        sha = source["sha256"]
        link = urlsplit(source["url"])
        reused = sha in hashes or source["url"] in urls
        require(
            re.fullmatch("[0-9a-f]{64}", sha)
            and sha not in seen
            and link.scheme == "https"
            and link.netloc in bridge.HOSTS
            and not link.fragment
            and not any(ch.isspace() or ch in "\\<>'\"" for ch in source["url"])
            and reused == (source["group"] == "smithy" or bool(source.get("continuation"))),
            f"Unexpected file or exposure for {f}",
        )
        seen.add(sha)
        for n in source["pages"]:
            k = f"{f}@{n}"
            require(
                k not in keys and 1 <= n <= source["total"] and (sha, n) not in earlier,
                f"Reused or invalid page for {k}",
            )
            keys.add(k)
    require(keys == spec["targets"].keys(), "Changed selection")
    require(
        len(keys) == len({t["sheet_sha256"] for t in spec["targets"].values()}), "Repeated page"
    )
    for k, target in spec["targets"].items():
        require(
            re.fullmatch("[0-9a-f]{64}", target["sheet_sha256"])
            and len(target["size"]) == 2
            and 0 < min(target["size"]) <= max(target["size"]) == 4200,
            f"Invalid sheet for {k}",
        )
        if name in {"confirmation", "archive"} and (
            spec["files"][k.partition("@")[0]]["group"] in NEW_UK or name == "archive"
        ):
            require(
                (target.get("drawing_id_sha256") in prior_numbers)
                == bool(target.get("known_identifier")),
                f"Changed prior drawing number flag on {k}",
            )
    return spec


def verify_reader(value, side):
    sha = READERS[side]
    require(
        value["reader_sha256"] == sha
        and value["reader_commit"] == bridge.READERS[sha]
        and value["transport"] == "stdio",
        "Changed reader or transport",
    )


def verify_new(spec, case, panel):
    original = "_" not in case
    refs = spec["targets"]
    rows = panel["rows"]
    require(
        rows.keys() == {k for k, r in refs.items() if original or not r.get("non_drawing")}
        and scan.summary(rows) == panel["summary"],
        "Incomplete or stale new drawing panel",
    )
    for k, row in rows.items():
        ref = refs[k]
        if original:
            require(row["sha256"] == ref["sheet_sha256"], f"Changed input for {k}")
        if case.endswith("degraded"):
            ref = scan.rotated_targets(ref, ref["size"])
        previous.verify_title(k, row, ref)
        previous.verify_locations(row, ref)
        check_history(row, ref)
        require(
            row["non_drawing"] == bool(ref.get("non_drawing"))
            and not row["duplicate"]
            and not row["title_only"]
            and row["has_stamp"] == any(p["kind"] in {"stamp", "watermark"} for p in ref["marks"]),
            f"Changed exclusion or stamp flag for {k}",
        )


def panel(rows):
    return {"rows": rows, "summary": scan.summary(rows)}


def new_pair(spec, case, runs=None, receipt=None, *, reader="after"):
    root = case.partition("_")[0]
    lock = {bridge.REFERENCES[root].name: LOCKS[root]}
    require(reader == "after" or (root == "challenge" and reader == "trial"), "Unknown reader")
    if runs is None:
        a = receipt["before"]
        b = restore(a, receipt[reader])
        for rows in (a, b):
            verify_new(spec, case, panel(rows))
    else:
        pair = []
        for side in ("before", reader):
            item = read(runs / f"{case}-{side}.json")
            verify_reader(item, side)
            require(
                item["sources_sha256"] == lock and item["sets"].keys() == {case},
                "Different references or extra panels",
            )
            data = item["sets"][case]
            verify_new(spec, case, data)
            pair.append(data["rows"])
        a, b = pair
    previous.paired(a, b)
    return a, b


def totals(rows):
    """Count the calls as run, including every failure, support sheet and repeated input."""
    result = Counter()
    for row in rows.values():
        result["inputs"] += 1
        stopped = row["status"] == "stopped"
        held = bool(row["queries"])
        result["extraction_stops"] += stopped
        result["assurance_stops"] += not held
        result["affected_inputs"] += stopped or not held
        result["challenged"] += held
        result["time_limited"] += bool(
            {"ocr_time_limit", "document_time_limit"} & set(row["issues"])
        )
        result["no_render"] += "check_render_limit" in row["issues"]
        result["reduced_image"] += "check_reduced_scan" in row["issues"]
        result["strict_parser"] += "strict_pdf_rejected" in row["issues"]
        result["raster_limit"] += "pdf_raster_limit" in row["issues"]
        result["read_warnings"] += bool(
            {
                "page_unreadable",
                "strict_pdf_rejected",
                "title_area_unreadable",
                "unreadable_document",
                "invalid_pdf",
                "pdf_raster_limit",
            }
            & set(row["issues"])
        )
    return result


def nearby_reasons(readings, targets):
    """Explain a point only when it has a unique reading and vice versa.

    These diagnostic codes never replace the scored result. Two nearby
    points can compete for the same reading in the strict location test.
    """
    options = [
        [i for i, f in enumerate(readings) if scan.contains(f["bbox"], target["centre"])]
        for target in targets
    ]
    uses = Counter(i for hits in options for i in hits)
    for hits, target in zip(options, targets, strict=True):
        if not hits:
            yield "missing"
        elif len(hits) > 1 or uses[hits[0]] > 1:
            yield "ambiguous"
        else:
            item = readings[hits[0]]
            if item["value_mm"] != target["value_mm"]:
                yield "wrong_value"
            elif item["kind"] == target["kind"]:
                yield "same_kind"
            elif item["kind"] == "unassigned":
                yield "needs_label"
            else:
                yield "different_kind"


def location_checks(rows, refs):
    """Check how much the type requirement and the three-unit margin affect the result."""
    figures = Counter()
    for k, row in rows.items():
        figures.update(nearby_reasons(row["readings"], refs[k]["dimensions"]))
    return {"no_margin": previous.centre_check(rows, refs), "unique_nearby": dict(figures)}


def metrics(a, b, refs, *, checked_points=False):
    counts = previous.compare(a, b)
    left, right = previous.included(a), previous.included(b)
    history = {k for k in left if refs.get(k, {}).get("revision_history")}
    counts["history_pages"] = len(history)
    for rows, info in zip((left, right), counts["observations"], strict=True):
        if checked_points:
            info.update(location_checks(rows, refs))
        info["unassigned"] = sum(
            f["kind"] == "unassigned" for row in rows.values() for f in row["readings"]
        )
        info["labelled_correct"] = sum(
            t["kind"] != "unassigned" and t["located"] == "correct"
            for row in rows.values()
            for t in row.get("targets", [])
        )
        info["history_located"] = sum(bool(rows[k].get("history_matches")) for k in history)
        info["history_generic_warning"] = sum(
            bool(rows[k].get("history_matches"))
            and "check_revision_history" not in rows[k]["issues"]
            for k in history
        )
        info["history_as_status"] = sum(rows[k]["score"]["as_built"] == "correct" for k in history)
        info["figure_methods"] = dict(
            Counter(f["method"] for r in rows.values() for f in r["readings"])
        )
        info["limit_warnings"] = dict(
            Counter(issue for row in rows.values() for issue in row["issues"] if "limit" in issue)
        )
    counts["calls"] = [dict(totals(rows)) for rows in (a, b)]
    counts["labelled_targets"] = sum(
        t["kind"] != "unassigned" for row in left.values() for t in row.get("targets", [])
    )
    transitions = Counter(
        (old["located"], new["located"])
        for key, row in left.items()
        for old, new in zip(row.get("targets", []), right[key].get("targets", []), strict=True)
    )
    counts["dimension_changes"] = {
        "gained": sum(n for (x, y), n in transitions.items() if x != "correct" and y == "correct"),
        "lost": sum(n for (x, y), n in transitions.items() if x == "correct" and y != "correct"),
        "counts": {f"{x}_to_{y}": n for (x, y), n in sorted(transitions.items())},
    }
    return counts


def split_new(spec, a, b, case=""):
    refs = spec["targets"]
    if case.endswith("_degraded"):
        refs = {k: scan.rotated_targets(t, t["size"]) for k, t in refs.items()}
    groups = {k: spec["files"][k.partition("@")[0]]["group"] for k in a}

    def filtered(keys):
        return metrics(*({k: rows[k] for k in keys} for rows in (a, b)), refs, checked_points=True)

    if "forth_only" in groups.values():
        # Extra diagnostics on familiar projects. No page here contributes
        # to the primary unseen score or to the A1 repeat.
        panels = {
            group: filtered([k for k in a if groups[k] == group])
            for group in ("forth_only", "next_a1", "next_scotland")
        }
        panels["negated"] = filtered([k for k in a if refs[k].get("negated")])
        panels["next_scotland_new_ids"] = filtered(
            [k for k in a if groups[k] == "next_scotland" and not refs[k].get("known_identifier")]
        )
        return {"all_drawings": filtered(a), **panels}
    # Four earlier UK drawing numbers recur in different report versions.
    # Keep these sheets in the results, outside the unseen UK denominator.
    uk_all = [k for k in a if groups[k] in NEW_UK]
    uk = [k for k in uk_all if not refs[k].get("known_identifier")]
    result = {"all_drawings": filtered(a), "new_uk": filtered(uk)}
    result["highway_schemes"] = filtered(
        [k for k in uk if groups[k] in HIGHWAYS or k.partition("@")[0] == "TR010031-000941"]
    )
    if len(uk) < len(uk_all):
        result["known_uk_numbers"] = filtered([k for k in uk_all if k not in uk])
        result["unfamiliar_uk_projects"] = filtered(
            [k for k in uk if not spec["files"][k.partition("@")[0]].get("known_project")]
        )
    if "tr059@33" in uk:
        # The locked revision conflicts with the visible issue number.
        # The primary counts keep it. This sensitivity check drops the whole page.
        result["without_disputed_page"] = filtered([k for k in uk if k != "tr059@33"])
    for group in sorted(set(groups.values()) - {"maps", "report_controls"}):
        result[group] = filtered([k for k in a if groups[k] == group])
    for name, predicate in (
        ("image_only", lambda t: not t["text_layer"]),
        ("some_text", lambda t: t["text_layer"]),
        ("scan_originals", lambda t: t.get("scan")),
    ):
        result[name] = filtered([k for k in uk if predicate(refs[k])])
    # Sensitivity to large files. Take the first eligible page per file
    # independently for the two outcomes, not the first successful read.
    for label, field in (("first_pair", "pair"), ("first_dimensions", "targets")):
        first = {}
        for k in sorted(uk, key=lambda k: (k.split("@")[0], int(k.split("@")[1]))):
            if (field == "pair" and "pair" in a[k]["score"]) or (
                field == "targets" and a[k]["targets"]
            ):
                first.setdefault(k.partition("@")[0], k)
        result[label] = filtered(list(first.values()))
    return result


def old_groups():
    """43 owner tests, copier controls and legacy title checks are counted separately."""
    for prefix, (manifest, _) in previous.GROUPS.items():
        cases = previous.GROUP_KEYS[manifest]
        yield prefix, manifest, False, cases if manifest == scan.SOURCE else cases[:1]
        if prefix in previous.COPY_GROUPS:
            yield previous.COPY_GROUPS[prefix], manifest, True, cases[1:]
    yield "scan-copier", None, False, ("copier",)


def read_group(runs, side, cases):
    """Accept the original runner's combined panels or separately checkpointed copies."""
    outputs = []
    for case in cases:
        path = runs / f"{case}-{side}.json"
        if path.exists():
            outputs.append(read(path))
    require(outputs and all(v["transport"] == "stdio" for v in outputs), "Missing stdio runs")
    panels = {k: p for item in outputs for k, p in item["sets"].items()}
    require(
        set(panels) == set(cases)
        and len(panels) == sum(len(r["sets"]) for r in outputs)
        and all(v["sources_sha256"] == outputs[0]["sources_sha256"] for v in outputs),
        "Incomplete or repeated group",
    )
    return {**outputs[0], "sets": panels}


def check_group(group, manifest, copies):
    if manifest is None:
        previous.verify_copier(group)
        return
    previous.verify_panel(group, manifest, copies)
    refs = read(manifest)["targets"]
    for case, data in group["sets"].items():
        for key, row in data["rows"].items():
            if "history_matches" in row or row.get("history_boxes"):
                target = previous.reference_for(case, key, manifest, copies)
                check_history(row, target)
            elif key in refs:
                check_history(row, refs[key])


def historical(group_name, manifest, copies, cases, runs=None, stored=None):
    published = previous.receipt(group_name, previous.FINAL)
    check_group(published, manifest, copies)
    pair = []
    delta = {}
    reference = published
    for side in SIDES:
        if runs is not None:
            current = read_group(runs, side, cases)
            delta[side] = {
                case: edits(reference["sets"][case]["rows"], current["sets"][case]["rows"])
                for case in cases
            }
        else:
            require(stored[side].keys() == set(cases), "Missing or extra screens")
            current = {
                **published,
                "sets": {
                    case: panel(restore(reference["sets"][case]["rows"], stored[side][case]))
                    for case in cases
                },
            }
        check_group(current, manifest, copies)
        reference = current
        pair.append({key: cfg["rows"] for key, cfg in current["sets"].items()})
    return {case: (pair[0][case], pair[1][case]) for case in cases}, delta


def stops(runs, receipt):
    """The repeated inputs were selected by the older published first run only."""
    labels = {case: old for case, old, *_ in previous.failed_inputs(previous.FINAL)}
    before, after = [], []
    delta = {}
    for side, results in zip(SIDES, (before, after), strict=True):
        if runs:
            retry = read(runs / f"stops-{side}.json")
            verify_reader(retry, side)
            require(retry["selection"] == previous.FINAL, "Changed diagnostic selection")
            rows = retry["sets"]
            delta[side] = {case: edits(labels[case], group) for case, group in rows.items()}
        else:
            rows = {case: restore(labels[case], diff) for case, diff in receipt[side].items()}
        previous.verify_retries({"sets": rows, "reader": previous.FINAL, "transport": "stdio"})
        results.extend((case, k, v) for case, group in rows.items() for k, v in group.items())
        labels = rows
    data = []
    for values in (before, after):
        matrix = {f"{case}/{k}": v for case, k, v in values}
        info = dict(totals(matrix))
        info["stopped"] = [
            k for k, r in matrix.items() if r["status"] == "stopped" or not r["queries"]
        ]
        info["limits"] = dict(
            Counter(issue for r in matrix.values() for issue in r["issues"] if "limit" in issue)
        )
        data.append(info)
    return data, delta


def owner(runs, summary):
    tests = {}
    baseline = previous.receipt("public-highways-scan", previous.FINAL)
    widths = previous.receipt("width-scan", previous.FINAL)
    spec = read(scan.nh.SAMPLE)
    if runs:
        require(read(runs / "national-before.json") == baseline, "Changed National baseline")
        current = read(runs / "national-after.json")
        for side in SIDES:
            require(read(runs / f"width-{side}.json") == widths, f"Changed width tests: {side}")
    else:
        current = summary["national_after"]
    # The raw scores, challenged substitutions and document hashes must
    # match. Report newly renderable scans separately from correct fields.
    reduced = []
    reference = baseline["rows"]
    expected = {}
    for k, old in reference.items():
        row = current["rows"][k]
        if "pdf_raster_limit" in old["issues"] and "check_reduced_scan" in row["issues"]:
            require(
                sorted(
                    (set(old["issues"]) - {"pdf_raster_limit"})
                    | {"check_reduced_scan", "ocr_no_title_block"}
                )
                == row["issues"],
                "Inconsistent render status",
            )
            reduced.append(k)
            expected[k] = {**old, "issues": row["issues"]}
        else:
            expected[k] = old
    require(current == {**baseline, "rows": expected}, "Changed Highways control outcome")
    tests["national_after"] = current
    tests["national_baseline_sha256"] = fingerprint(baseline)
    tests["width"] = [fingerprint(widths)] * 2
    require(baseline["summary"] == scan.nh.summarize(spec, baseline["rows"]), "Stale owner totals")
    challenges = [
        (role, codes) for r in baseline["rows"].values() for role, codes in r["queries"].items()
    ]
    require(
        len(challenges) == 64
        and all(
            ("document_mismatch" if role in {"issued", "returned"} else "evidence_mismatch")
            in queries
            for role, queries in challenges
        ),
        "Unchallenged substitution",
    )
    large = read(runs / "large.json") if runs else summary["large"]
    expected = {
        k
        for k, r in baseline["rows"].items()
        if r["source"] == "page"
        and baseline["rows"][k.partition("@")[0]]["issues"] == ["size_limit"]
    }
    require(
        large["transport"] == "loopback-asgi" and large["rows"].keys() == expected,
        "Incomplete single-page test",
    )
    for key, row in large["rows"].items():
        k, _, n = key.partition("@")
        source = row["source_document"]
        reference = baseline["rows"][key]
        require(
            source["sha256"] == spec["files"][k]["sha256"]
            and source["page"] == int(n) <= source["pages"] <= 500
            and row["sha256"] == reference["sha256"]
            and row["status"] == reference["status"]
            and row["score"] == reference["score"],
            f"Single-page inspection differs on {key}",
        )
    tests["large"] = large
    if not runs:
        require(tests == summary, "Changed control receipts")
    return {
        "summary": baseline["summary"],
        "width_controls": len(widths["tests"]),
        "reduced_scans": sorted(reduced),
        "isolated_pages": len(expected),
    }, tests


def legacy(runs, receipt, *, sides=SIDES):
    """Independent repeat of the previous 202 title cases, including its own National set."""
    reference = previous.receipt("drawing-scan", previous.FINAL)
    # A restored baseline contains only the graded sets. Preserve the
    # original parser identity when pairing it with a fresh run.
    parser = reference["parser"]
    cases = reference["sets"].keys()
    diff = {}
    pairs = []
    for side in sides:
        if runs and (not receipt or side not in receipt):
            current = read(runs / f"legacy-{side}.json")
            require(
                current["sets"].keys() == cases
                and current["transport"] == "stdio"
                and current.get("parser") == parser,
                "Changed legacy cases",
            )
            diff[side] = {
                case: edits(reference["sets"][case]["rows"], current["sets"][case]["rows"])
                for case in cases
            }
        else:
            require(receipt[side].keys() == cases, "Missing legacy cases")
            diff[side] = receipt[side]
            current = {"sets": {}}
            for case in cases:
                rows = restore(reference["sets"][case]["rows"], receipt[side][case])
                current["sets"][case] = {"rows": rows, "summary": scan.check.summarize(rows)}
        for case, result in current["sets"].items():
            previous.verify_legacy(case, result)
        reference = current
        pairs.append(current["sets"])
    return {
        case: previous.compare(pairs[0][case]["rows"], pairs[1][case]["rows"]) for case in cases
    }, diff


def label_file(name):
    return f"bridge-{name}-{DATE}.json"


def audit_cases():
    """Separate the returned-figure audit from the preselected exact-match test."""
    for group in (*REVIEW_GROUPS, *bridge.REFERENCES, "trial_challenge"):
        for suffix in ("", *(f"_{kind}" for kind in scan.RENDERS)):
            yield group + suffix


def audit_figures(all_rows, review):
    """Check every scored reading in the main drawing groups on both sides."""
    require(review["readers"] == READERS, "Unexpected figure review versions")
    cases = set(audit_cases())
    result = {}
    for side, section, expected in (
        (0, "before", {k for k in cases if not k.startswith("trial_")}),
        (1, "cases", cases),
    ):
        require(review[section].keys() == expected, "Missing or extra figure review groups")
        for key, audit in review[section].items():
            rows = all_rows[key][side]
            counts = previous.verify_figure_review(rows, audit)
            require(
                audit["inputs"] == fingerprint({k: r["sha256"] for k, r in rows.items()}),
                "Changed figure audit input",
            )
            result.setdefault(key, {})[SIDES[side]] = counts
    for key in cases:
        if key.startswith("trial_"):
            result[key]["before"] = result[key.removeprefix("trial_")]["before"]
    return result


def compute(runs=None, output=None, *, include_rows=False, source=EVIDENCE, audit=None):
    """Reconstruct all comparisons in memory. Reuse the preceding release for unchanged rows."""
    specs = {name: check_manifest(name) for name in bridge.REFERENCES}
    saved = {} if runs else read(source / label_file("summary"))
    headers = {
        "reader_fingerprints": dict(bridge.READERS),
        "manifest_sha256": LOCKS,
        "baseline": previous.FINAL,
    }
    if not runs:
        require(saved["inputs"] == headers, "Changed inputs")
    all_rows = {}
    groups = {}
    receipts = {}
    for case in bridge.CASES:
        root = case.partition("_")[0]
        spec = specs[root]
        path = label_file("results-" + case.replace("_", "-"))
        stored = read(source / path) if not runs else None
        a, b = new_pair(spec, case, runs, stored)
        if output:
            receipts[path] = {"before": a, "after": edits(a, b)}
        all_rows[case] = (a, b)
        groups[case] = split_new(spec, a, b, case)
        if root == "challenge":
            # The trial was first to see this material. Keep those numbers
            # alongside the engineering retest after the second code freeze.
            _, trial = new_pair(spec, case, runs, stored, reader="trial")
            if output:
                receipts[path]["trial"] = edits(a, trial)
            all_rows["trial_" + case] = (a, trial)
            groups["trial_" + case] = split_new(spec, a, trial, case)

    initial = [Counter(), Counter()]
    old_counts = {}
    repeats = {}
    path = label_file("repeat-originals")
    stored = {} if runs else read(source / path)
    content = {}
    for name, manifest, copies, cases in old_groups():
        if copies:
            continue
        checks, changes = historical(name, manifest, False, cases, runs, stored.get(name))
        repeats[name] = checks
        content[name] = changes
    if not runs:
        require(content.keys() == stored.keys(), "Missing repeat groups")
    if output:
        receipts[path] = content

    # The older panels are validated as a whole, even when the three
    # image transformations are stored separately.
    split = {
        kind: {} if runs else read(source / label_file("repeat-" + kind)) for kind in scan.RENDERS
    }
    if not runs:
        for values in split.values():
            require(values.keys() == set(previous.COPY_GROUPS.values()), "Missing copy groups")
    for name, manifest, copies, cases in old_groups():
        if not copies:
            continue
        stored = (
            None
            if runs
            else {
                side: {case: split[case.split("_")[-1]][name][side] for case in cases}
                for side in SIDES
            }
        )
        checks, changes = historical(name, manifest, True, cases, runs, stored)
        repeats[name] = checks
        if output:
            for case in cases:
                split[case.split("_")[-1]][name] = {s: changes[s][case] for s in SIDES}
    if output:
        for kind in scan.RENDERS:
            receipts[label_file("repeat-" + kind)] = split[kind]

    for name, manifest, copies, cases in old_groups():
        refs = read(manifest)["targets"] if manifest else {}
        for case, (a, b) in repeats[name].items():
            all_rows[case] = a, b
            reviewed = case.partition("_")[0] in REVIEW_GROUPS
            points = refs
            if reviewed and case.endswith("_degraded"):
                sizes = previous.raster_sizes(manifest)
                points = {k: scan.rotated_targets(refs[k], sizes[k]) for k in a}
            old_counts[case] = metrics(a, b, points, checked_points=reviewed)
            if case != "copier":
                for total, rows in zip(initial, (a, b), strict=True):
                    total.update(totals(rows))

    for name in ("controls", "legacy", "stops"):
        tests, diff = {"controls": owner, "legacy": legacy, "stops": stops}[name](
            runs, None if runs else read(source / label_file(name))
        )
        groups[name] = tests
        if output:
            receipts[label_file(name)] = diff
    report = {
        "inputs": headers,
        "repeat_calls": list(map(dict, initial)),
        "panels": old_counts,
        **groups,
    }
    # Reproduction on new images needs its own visual check. Do not transfer
    # judgements to fresh runs by default, even if the aggregate totals agree.
    if not runs and "figure_review" in saved:
        audit = source / label_file("figure-review")
        require(fingerprint(read(audit)) == saved["figure_review"], "Changed figure review")
    summary = {"inputs": headers}
    if audit is not None:
        review = read(audit)
        report["visual_audit"] = audit_figures(all_rows, review)
        summary["figure_review"] = fingerprint(review)
        if output:
            receipts[label_file("figure-review")] = review
    if output:
        for file, value in receipts.items():
            save(output / file, value)
        save(output / label_file("summary"), {**summary, "sha256": fingerprint(report)})
    if not runs:
        require(fingerprint(report) == saved["sha256"], "Published totals differ")
    return (report, all_rows) if include_rows else report


def display(report):
    print("Repeated calls including support and duplicates (copier and legacy runs separate)")
    for side, values in zip(SIDES, report["repeat_calls"], strict=True):
        print(side, values)
    print("Repeated stop inputs", report["stops"])
    print("Highways", report["controls"])
    print("Paired drawings     pages   title pair   mark    history hint    figure+location")

    def show(name, result):
        def score(k):
            field = result[k]
            return f"{field['before']}>{field['after']}/{field['eligible']}"

        a, b = result["observations"]
        print(
            f"{name:<20}{result['sheets']:>5}  {score('pair'):<12} {score('as_built'):<11}"
            f" {a['history_located']}>{b['history_located']}/{result['history_pages']:<6} "
            f" {a['dimensions'].get('correct', 0)}>{b['dimensions'].get('correct', 0)}/{result['targets']}"
        )

    for name in ("highways", "structures", "supplement", "stamps", "transfer"):
        show(name, report["panels"][name])
    for case in bridge.CASES:
        if case.startswith("challenge"):
            show("first exposure", report["trial_" + case]["new_uk"])
        print(case)
        for name, result in report[case].items():
            show(name, result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, help="Read new paired runs in a local directory")
    parser.add_argument("--save", type=Path, help="Write new compact receipt files")
    parser.add_argument("--json", action="store_true", help="Show detailed results")
    parser.add_argument("--audit", type=Path, help="Separate visual review of these local runs")
    args = parser.parse_args()
    if (args.save or args.audit) and not args.runs:
        parser.error("--save and --audit require --runs")
    result = compute(args.runs, args.save, audit=args.audit)
    if args.save:
        require(compute(source=args.save) == result, "Reconstruction differs")
    if args.json:
        print(json.dumps(result, sort_keys=True, indent=2))
    else:
        display(result)
