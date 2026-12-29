"""Recalculate the Groundwork scan comparison offline, without provider files or OCR.

Run from the repository with Python and the project's core dependencies installed.
The receipts omit source text. This checks pairing and aggregate calculations. Only
a full MCP replay can check the original extraction against the reference readings.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from decimal import Decimal

if __package__:
    from . import check_scan_review as scan
else:
    import check_scan_review as scan

require = scan.nh.require
PUBLIC = scan.check.PUBLIC
# Each group has its own first exposure. Never pool it with later development replays.
FINAL = "twelfth"
ALL_READERS = (
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "eleventh",
    FINAL,
)
# The seventh candidate was only evaluated on its new group and the owner benchmarks.
READERS = (*ALL_READERS[:6], "eighth", FINAL)
GROUPS = {
    "scan": (scan.SOURCE, (*READERS[:-1], "ninth", "tenth", FINAL)),
    "scan-panel": (scan.UNSEEN, READERS[1:]),
    "scan-blind": (scan.BLIND, READERS[2:]),
    "scan-confirm": (scan.CONFIRM, READERS[3:]),
    "scan-fresh": (scan.FRESH, READERS[4:]),
    "scan-check": (scan.CHECK, (*READERS[5:-1], "tenth", FINAL)),
    "scan-verify": (scan.VERIFY, ("seventh", "eighth", "tenth", FINAL)),
    "scan-a38": (scan.A38, ("seventh", "eighth", "tenth", FINAL)),
    "scan-release": (scan.RELEASE, ("eighth", "ninth", "tenth", FINAL)),
    "scan-detail": (scan.DETAIL, ("eighth", "ninth", "tenth", FINAL)),
    "scan-field": (scan.FIELD, ("ninth", "tenth", FINAL)),
    "scan-originals": (scan.ORIGINALS, ("ninth", "tenth", FINAL)),
    "scan-holdback": (scan.HOLDBACK, ("tenth", "eleventh", FINAL)),
    "scan-independent": (scan.INDEPENDENT, ("eleventh", FINAL)),
    "scan-supplement": (scan.SUPPLEMENT, (FINAL,)),
    "scan-transfer": (scan.TRANSFER, (FINAL,)),
    "scan-stamps": (scan.STAMPS, (FINAL,)),
    "scan-structures": (scan.STRUCTURES, (FINAL,)),
    "scan-highways": (scan.HIGHWAYS, (FINAL,)),
}
COPY_GROUPS = {
    "scan-panel": "scan-copies",
    "scan-blind": "scan-blind-copies",
    "scan-confirm": "scan-confirm-copies",
    "scan-fresh": "scan-fresh-copies",
    "scan-check": "scan-check-copies",
    "scan-verify": "scan-verify-copies",
    "scan-release": "scan-release-copies",
    "scan-field": "scan-field-copies",
    "scan-holdback": "scan-holdback-copies",
    "scan-supplement": "scan-supplement-copies",
    "scan-transfer": "scan-transfer-copies",
    "scan-stamps": "scan-stamps-copies",
    "scan-structures": "scan-structures-copies",
    "scan-highways": "scan-highways-copies",
}
GROUP_KEYS = {
    scan.SOURCE: scan.GROUPS,
    scan.UNSEEN: ("unseen", *scan.RENDERS),
    scan.BLIND: scan.BLIND_SETS,
    scan.CONFIRM: scan.CONFIRM_SETS,
    scan.FRESH: scan.FRESH_SETS,
    scan.CHECK: scan.CHECK_SETS,
    scan.VERIFY: scan.VERIFY_SETS,
    scan.RELEASE: scan.RELEASE_SETS,
    scan.A38: ("a38",),
    scan.DETAIL: ("detail",),
    scan.FIELD: scan.FIELD_SETS,
    scan.ORIGINALS: ("originals",),
    scan.HOLDBACK: scan.HOLDBACK_SETS,
    scan.INDEPENDENT: ("independent",),
    scan.SUPPLEMENT: scan.SUPPLEMENT_SETS,
    scan.TRANSFER: scan.TRANSFER_SETS,
    scan.STAMPS: scan.STAMP_SETS,
    scan.STRUCTURES: scan.STRUCTURE_SETS,
    scan.HIGHWAYS: scan.HIGHWAY_SETS,
}
CONTROLS = {
    "stress": {
        "plain",
        "pale",
        "skew",
        "fax",
        "uneven",
        "pale_skew",
        "low",
        "lower",
        "blur",
        "ccw",
    },
    "controls": {
        "empty",
        "draft",
        "negation",
        "superseded",
        "instruction",
        "filename",
        "suffix",
        "misspelt",
        "options",
        "status_date",
        "wrapped_no",
        "clip_negation",
    },
}


def read(path):
    return json.loads(path.read_bytes())


def receipt(prefix, version):
    date = "2026-12-24" if version in {"before", "results", "first", "second"} else "2026-12-25"
    if prefix == "scan-a38" or prefix.startswith(
        (
            "scan-blind",
            "scan-confirm",
            "scan-fresh",
            "scan-check",
            "scan-verify",
            "scan-release",
            "scan-detail",
            "scan-field",
            "scan-originals",
            "scan-holdback",
            "scan-independent",
            "scan-copier",
            "width-scan",
        )
    ):
        date = "2026-12-25"
    if prefix.startswith(
        ("scan-supplement", "scan-transfer", "scan-stamps", "scan-highways", "scan-structures")
    ):
        date = "2026-12-26"
    return read(PUBLIC / f"{prefix}-{version}-{date}.json")


def paired(before, after):
    """Keep failures in the denominator and compare only identical input bytes."""
    require(bool(before) and before.keys() == after.keys(), "Different case labels")
    for name, row in before.items():
        other = after[name]
        require(
            re.fullmatch(r"[a-f0-9]{64}", row["sha256"]) and row["sha256"] == other["sha256"],
            f"Different page bytes for {name}",
        )
        for flag in ("duplicate", "non_drawing", "title_only", "has_stamp"):
            require(row.get(flag) == other.get(flag), f"Different {flag} flag for {name}")
        for key in ("drawing_id", "revision", "as_built", "pair"):
            domain = {"blank", "negative", "spurious", None}
            require(
                (row["score"].get(key) in domain) == (other["score"].get(key) in domain),
                f"Different {key} eligibility for {name}",
            )
        require(
            [t["kind"] for t in row.get("targets", [])]
            == [t["kind"] for t in other.get("targets", [])],
            f"Different dimension targets for {name}",
        )


def included(rows):
    return {k: r for k, r in rows.items() if not r.get("duplicate") and not r.get("non_drawing")}


def verify_title(key, row, ref):
    """Validate eligibility and recompute the pair without storing a transcription."""
    score = row["score"]
    require("ocr_unavailable" not in row.get("issues", []), f"OCR missing for {key}")
    require(
        not row["queries"] or "document_mismatch" in row["queries"],
        f"Missing mismatch warning for {key}",
    )
    methods = row["methods"]
    require(
        methods.keys() <= {"drawing_id", "revision", "document_type"}
        and all(
            sources and set(sources) <= {"ocr", "layout", "text"} for sources in methods.values()
        ),
        f"Missing or unknown title evidence for {key}",
    )
    eligible = []
    for field in ("drawing_id", "revision"):
        value = ref.get(field + "_sha256", ref.get(field))
        allowed = {"blank", "spurious"} if value is None else {"wrong", "correct", "unresolved"}
        require(score[field] in allowed, f"Changed {field} target in {key}")
        require(
            (field in methods) == (score[field] in {"correct", "wrong", "spurious"}),
            f"Missing or unexpected evidence for {field} in {key}",
        )
        if value is not None:
            eligible.append(score[field])
    expected = None
    if len(eligible) == 2:
        expected = next(s for s in ("wrong", "unresolved", "correct") if s in eligible)
    require(score.get("pair") == expected, f"Wrong pair outcome for {key}")
    allowed = {"correct", "unresolved"} if ref["as_built"] else {"negative", "spurious"}
    require(score["as_built"] in allowed, f"Changed as-built target in {key}")
    if score["as_built"] in {"correct", "spurious"}:
        require("document_type" in methods, f"Missing as-built evidence for {key}")
    require(row["status"] in {"ok", "partial", "stopped"}, "Unexpected extraction state")
    if row["status"] == "stopped":
        require(
            not row["methods"]
            and not row.get("readings")
            and "worker_stopped" in row["issues"]
            and not ({"correct", "wrong", "spurious"} & set(score.values())),
            "Readings after a stopped extraction",
        )


def verify_locations(row, target):
    """Recalculate exact dimension and stamp matches on native or transformed sheets."""
    for item in row["readings"]:
        require(
            item["kind"] in (*scan.DIMENSIONS, "unassigned")
            and item["method"] in {"layout", "ocr"}
            and item["unit_basis"]
            in {"value", "sheet_note", "table_heading", "label", "row_unit", "title_pair"}
            and re.fullmatch(r"\d+(?:\.\d+)?", item["value_mm"])
            and Decimal(item["value_mm"]) > 0,
            "Invalid dimension receipt",
        )
    boxes = [t["bbox"] for t in row["readings"]]
    for name in ("mark_boxes", "oval_boxes", "basis_boxes"):
        boxes.extend(row.get(name, []))
    for x, y, r, b in boxes:
        require(
            all(type(n) is int for n in (x, y, r, b)) and 0 <= x < r <= 1000 and 0 <= y < b <= 1000,
            "Invalid location box",
        )
    for point in [*target["dimensions"], *target.get("marks", [])]:
        centre = point["centre"]
        require(
            len(centre) == 2 and all(0 <= n <= 1000 for n in centre),
            "Invalid reference point",
        )
    if row.get("mark_boxes") and "score" in row:
        require(row["score"]["as_built"] in {"correct", "spurious"}, "Mark without a candidate")
    require(
        [v["kind"] for v in row["targets"]] == [v["kind"] for v in target["dimensions"]],
        "Different dimension targets",
    )
    require(
        all(
            v["located"] in {"correct", "ambiguous", "wrong", "unresolved"}
            and isinstance(v["value_only"], bool)
            for v in row["targets"]
        ),
        "Unknown dimension outcome",
    )
    remaining = set(range(len(row["readings"])))
    for ref, outcome in zip(target["dimensions"], row["targets"]):
        hits = [i for i in remaining if scan.contains(row["readings"][i]["bbox"], ref["centre"])]
        exact = [i for i in hits if scan.same_figure(row["readings"][i], ref)]
        result = "unresolved" if not hits else "wrong"
        if exact:
            result = "correct" if len(hits) == 1 else "ambiguous"
        if len(hits) == 1:
            remaining.remove(hits[0])
        require(outcome["located"] == result, "Wrong dimension location score")
    require(row["off_panel"] == sorted(remaining), "Unexpected unmatched readings")
    if "marks" in target:
        found = {
            m["kind"]
            for m in target["marks"]
            if any(scan.contains(b, m["centre"]) for b in row["mark_boxes"])
        }
        require(row["mark_matches"] == sorted(found), "Wrong mark location score")
        oval = any(
            m["kind"] == "stamp" and scan.contains(b, m["centre"])
            for m in target["marks"]
            for b in row.get("oval_boxes", [])
        )
        require(bool(row.get("oval_matches")) == oval, "Wrong oval hint location")


def raster_sizes(manifest):
    if manifest in (scan.HIGHWAYS, scan.STRUCTURES):
        return {k: v["size"] for k, v in read(manifest)["targets"].items()}
    if manifest == scan.STAMPS:
        return read(PUBLIC / "scan-stamps-raster-sizes-2026-12-26.json")
    date = "2026-12-26" if manifest in (scan.SUPPLEMENT, scan.TRANSFER) else "2026-12-25"
    return read(PUBLIC / f"scan-raster-sizes-{date}.json")[GROUP_KEYS[manifest][0]]


def verify_highway_targets(spec):
    """Anchor the image controls to all 16 sheets from the original owner test."""
    owner = read(scan.nh.SAMPLE)
    points = read(scan.PANEL)
    subjects = {k.removesuffix("@pdf"): t for k, t in owner["targets"].items()}
    require(spec["targets"].keys() == subjects.keys(), "Changed highway drawings")
    require(
        spec["files"] == {k: owner["files"][k] for k in {s.split("@")[0] for s in subjects}},
        "Highway sources changed",
    )
    for key, target in spec["targets"].items():
        source = subjects[key]
        require(
            all(target[f] == source[f] for f in ("drawing_id", "revision"))
            and target["dimensions"] == points.get(key, [])
            and bool(target["marks"]) == target["as_built"]
            and bool(target.get("suffix_only")) == (key == "a34-665")
            and target["as_built"]
            == (source.get("document_type") == "as-built" and key != "a34-665")
            and len(target["size"]) == 2
            and 0 < min(target["size"]) <= max(target["size"]) == 4200,
            f"Changed highway target on {key}",
        )


def verify_panel(group, manifest, copies=False):
    """Check the source pins, any exclusions, and each stored summary."""
    paths = [manifest, scan.PANEL] if manifest == scan.SOURCE else [manifest]
    digests = {p.name: scan.nh.digest(p.read_bytes().replace(b"\r\n", b"\n")) for p in paths}
    require(
        group["transport"] == "stdio" and group["sources_sha256"] == digests,
        "Different reference manifest or transport",
    )
    spec = read(manifest)
    targets = spec["targets"]
    require(len(spec["files"]) > 0 and targets, "Empty panel")
    keys = GROUP_KEYS[manifest]
    expected_sets = keys if manifest == scan.SOURCE else keys[1:] if copies else keys[:1]
    require(group["sets"].keys() == set(expected_sets), "Missing or extra groups")
    expected = {
        k
        for k, t in targets.items()
        if not copies or not (t.get("non_drawing") or t.get("duplicate_of"))
    }
    if copies:
        sizes = raster_sizes(manifest)
        require(sizes.keys() == expected, "Missing or extra raster sizes")
    for case, result in group["sets"].items():
        rows = result["rows"]
        require(scan.summary(rows) == result["summary"], f"Stale summary for {case}")
        if case in ("stress", "controls", "dene"):
            if case == "dene":
                dims = read(scan.PANEL)
                require(rows.keys() == dims.keys(), "Changed bridge controls")
                for key, row in rows.items():
                    verify_locations(row, {"dimensions": dims[key]})
            else:
                require(rows.keys() == CONTROLS[case], "Changed synthetic controls")
                for key, row in rows.items():
                    verify_title(
                        key,
                        row,
                        {"drawing_id": "BX-7216", "revision": "C03", "as_built": case == "stress"},
                    )
                    verify_locations(row, {"dimensions": scan.practice_targets(key)})
            continue
        require(rows.keys() == expected, f"Missing or extra pages in {case}")
        for key, row in rows.items():
            t = targets[key]
            verify_title(key, row, t)
            target = (
                scan.rotated_targets(t, sizes[key]) if copies and case.endswith("degraded") else t
            )
            verify_locations(row, target)
            if "marks" in t:
                require(
                    row["has_stamp"] == any(v["kind"] in {"stamp", "watermark"} for v in t["marks"])
                    and set(row["mark_matches"]) <= {v["kind"] for v in t["marks"]},
                    "Incorrect stamp labels",
                )
                require(
                    not row.get("oval_matches") or row["hint_only"] and row.get("oval_boxes"),
                    "Oval credited without a hint",
                )
            require(
                row["duplicate"] == bool(t.get("duplicate_of"))
                and bool(row.get("non_drawing")) == bool(t.get("non_drawing"))
                and bool(row.get("title_only")) == bool(t.get("title_only")),
                f"Changed exclusions for {key}",
            )
            if not copies:
                f = spec["files"][key.split("@")[0]]
                if manifest == scan.HIGHWAYS:
                    original = receipt("drawing-scan", FINAL)["sets"]["national"]["rows"][key]
                    require(row["sha256"] == original["sha256"], "Replaced owner sheet")
                elif f["total"] == 1:
                    require(row["sha256"] == f["sha256"], f"Changed original file for {key}")


def centre_check(rows, refs):
    """Sensitivity check only. Require a unique box covering the unpadded point.

    A single prediction cannot support two targets. Avoid assigning it greedily
    when two rows share a box. Keep the original three-unit scores unchanged.
    """
    outcomes = Counter()
    for key, row in included(rows).items():
        refs_here = refs[key]["dimensions"]
        options = []
        for ref in refs_here:
            u, v = ref["centre"]
            options.append(
                [
                    i
                    for i, reading in enumerate(row["readings"])
                    for x, y, r, b in [reading["bbox"]]
                    if x <= u <= r and y <= v <= b
                ]
            )
        counts = Counter(i for hits in options for i in hits)
        for ref, hits in zip(refs_here, options):
            if not hits:
                outcome = "unresolved"
            elif len(hits) > 1 or counts[hits[0]] > 1:
                outcome = "ambiguous"
            elif scan.same_figure(row["readings"][hits[0]], ref):
                outcome = "correct"
            else:
                outcome = "wrong"
            outcomes[outcome] += 1
    return dict(outcomes)


def changes(a, b, field):
    """Count gains and losses in the same sheets. Count wrong candidates separately."""
    left = [r["score"].get(field) for r in a.values()]
    right = [b[k]["score"].get(field) for k in a]
    return {
        "eligible": sum(s in ("correct", "wrong", "unresolved") for s in left),
        "before": left.count("correct"),
        "after": right.count("correct"),
        "gained": sum(x != "correct" and y == "correct" for x, y in zip(left, right)),
        "lost": sum(x == "correct" and y != "correct" for x, y in zip(left, right)),
        "wrong": [left.count("wrong"), right.count("wrong")],
        "spurious": [left.count("spurious"), right.count("spurious")],
    }


def compare(a, b):
    paired(a, b)
    a, b = included(a), included(b)
    stats = {k: changes(a, b, k) for k in scan.check.FIELDS}

    def stamp_hit(row):
        return bool({"stamp", "watermark"}.intersection(row.get("mark_matches", [])))

    def observations(rows):
        dims = [t for r in rows.values() for t in r.get("targets", [])]
        # A single wrong field with the other missing is scored wrong for the
        # pair, but the reader did not supply a complete number and revision.
        both = [
            r["score"]["pair"]
            for r in rows.values()
            if "pair" in r["score"]
            and all(r["score"][k] in {"correct", "wrong"} for k in ("drawing_id", "revision"))
        ]
        return {
            "complete_pairs": len(both),
            "complete_wrong_pairs": both.count("wrong"),
            "correct_methods": correct_methods(rows),
            "stamp_hits": sum(stamp_hit(r) for r in rows.values()),
            "marked": sum(bool(r.get("mark_matches")) for r in rows.values()),
            "positive_hints": sum(
                bool(r.get("hint_only")) and r["score"]["as_built"] == "unresolved"
                for r in rows.values()
            ),
            "other_hints": sum(
                bool(r.get("hint_only")) and r["score"]["as_built"] == "negative"
                for r in rows.values()
            ),
            "oval_hints_located": sum(bool(r.get("oval_matches")) for r in rows.values()),
            "qualifications": sum(bool(r.get("basis_boxes")) for r in rows.values()),
            "status_conflicts": sum(
                "check_issue_conflict" in r.get("issues", []) for r in rows.values()
            ),
            "qualified_records": sum(
                "check_record_basis" in r.get("issues", []) for r in rows.values()
            ),
            "dimensions": dict(Counter(t["located"] for t in dims)),
            "by_kind": {
                kind: dict(Counter(t["located"] for t in dims if t["kind"] == kind))
                for kind in sorted({t["kind"] for t in dims})
            },
            "value_only": sum(t["value_only"] for t in dims),
            "returned": sum(len(r.get("readings", [])) for r in rows.values()),
            "extraction_stops": sum(r["status"] == "stopped" for r in rows.values()),
            "assurance_stops": sum(not r["queries"] for r in rows.values()),
            "off_panel": sum(len(r.get("off_panel", [])) for r in rows.values()),
            "sheets_with_correct_dimensions": sum(
                any(t["located"] == "correct" for t in r.get("targets", [])) for r in rows.values()
            ),
            "held": sum(bool(r["queries"]) for r in rows.values()),
        }

    return {
        "sheets": len(a),
        **stats,
        "stamp_pages": sum(bool(r.get("has_stamp")) for r in a.values()),
        "stamps_gained": sum(stamp_hit(b[k]) and not stamp_hit(a[k]) for k in a),
        "stamps_lost": sum(stamp_hit(a[k]) and not stamp_hit(b[k]) for k in a),
        "targets": sum(len(r.get("targets", [])) for r in a.values()),
        "target_pages": sum(bool(r.get("targets")) for r in a.values()),
        "observations": [observations(a), observations(b)],
    }


def correct_methods(rows):
    """Separate OCR recovery from layout gains on pages containing both."""
    results = {}
    for target, fields in (
        ("pair", ("drawing_id", "revision")),
        ("as_built", ("document_type",)),
    ):
        counts = Counter()
        for row in rows.values():
            if row["score"].get(target) != "correct":
                continue
            methods = {m for f in fields for m in row.get("methods", {}).get(f, [])}
            counts["+".join(sorted(methods)) or "unrecorded"] += 1
        results[target] = dict(counts)
    return results


def reviewed_field(rows, targets):
    """Sensitivity only. Two previously missed positives were found on reinspection."""
    revised = dict(rows)
    points = {
        "field-fq91-2@25": ("status", [903, 726]),
        "field-fw91-5@72": ("stamp", [912, 650]),
    }
    for key, (kind, point) in points.items():
        old = rows[key]
        require(
            not targets[key]["marks"]
            and not targets[key]["as_built"]
            and old["score"]["as_built"] in {"negative", "spurious"},
            f"Expected original negative for {key}",
        )
        target = dict(targets[key], as_built=True, marks=[{"kind": kind, "centre": point}])
        status = "correct" if old["score"]["as_built"] == "spurious" else "unresolved"
        hits = [kind] if any(scan.contains(b, point) for b in old["mark_boxes"]) else []
        revised[key] = dict(
            old,
            score=dict(old["score"], as_built=status),
            has_stamp=kind == "stamp",
            mark_matches=hits,
            oval_matches=kind == "stamp"
            and any(scan.contains(b, point) for b in old.get("oval_boxes", [])),
        )
        verify_title(key, revised[key], target)
        verify_locations(revised[key], target)
    return revised


def verify_legacy(case, result):
    spec = read(scan.check.CASES[case][0])
    expected = {}
    for name, target in spec["targets"].items():
        if case in scan.check.SCAN_EDGES and not spec["files"][name.split("@")[0]]["text_layer"]:
            continue
        if case == "national":
            name = name.removesuffix("@pdf")
            target = {**target, "as_built": target.get("document_type") == "as-built"}
        expected[name] = target
    rows = result["rows"]
    require(rows.keys() == expected.keys(), f"Different pages for {case}")
    require(result["summary"] == scan.check.summarize(rows), "Stale title count")
    for key, row in rows.items():
        verify_title(key, row, expected[key])
        require(
            bool(row["queries"]) != bool(row.get("assurance_stopped")),
            f"Missing mismatch check for {key}",
        )


def earlier_panels(manifest):
    paths = {p for p, _ in GROUPS.values()} | {p for p, _ in scan.check.CASES.values()}
    later = (
        scan.RELEASE,
        scan.DETAIL,
        scan.FIELD,
        scan.ORIGINALS,
        scan.HOLDBACK,
        scan.INDEPENDENT,
        scan.SUPPLEMENT,
        scan.TRANSFER,
        scan.STAMPS,
        scan.STRUCTURES,
    )
    return paths - set(later[later.index(manifest) :])


def prior_files(manifest=scan.RELEASE):
    """Check independence at file level and identify repeated numbers on new sheets."""
    files, urls, numbers = set(), set(), set()
    for path in earlier_panels(manifest):
        panel = read(path)
        for source in panel["files"].values():
            files.add(source["sha256"])
            urls.add(source["url"])
        for target in panel["targets"].values():
            if target.get("drawing_id_sha256"):
                numbers.add(target["drawing_id_sha256"])
            elif target.get("drawing_id"):
                numbers.add(scan.nh.digest(target["drawing_id"].encode("utf-8")))
    return files, urls, numbers


def verify_release(spec, manifest=scan.RELEASE):
    files, urls, numbers = prior_files(manifest)
    earlier_pages = set()
    earlier_targets = {}
    if manifest in (scan.ORIGINALS, scan.INDEPENDENT, scan.STAMPS):
        for path in earlier_panels(manifest):
            previous = read(path)
            earlier_targets.update(previous["targets"])
            for source in previous["files"].values():
                earlier_pages.update((source["sha256"], page) for page in source.get("pages", []))
    seen = set()
    for key, target in spec["targets"].items():
        if manifest == scan.INDEPENDENT and target.get("duplicate_of"):
            for first in target["duplicate_of"]:
                reference = spec["targets"].get(first, earlier_targets.get(first, {}))
                require(
                    first != key
                    and not (reference.get("non_drawing") or reference.get("duplicate_of"))
                    and all(
                        target.get(field) and target[field] == reference.get(field)
                        for field in ("drawing_id_sha256", "revision_sha256")
                    ),
                    f"Unmatched repeated sheet for {key}",
                )
        if target.get("non_drawing") or target.get("duplicate_of"):
            continue
        file, _, page = key.partition("@")
        source = spec["files"][file]
        repeated_file = source["sha256"] in files or source["url"] in urls
        continuation = manifest in (scan.ORIGINALS, scan.INDEPENDENT, scan.STAMPS) and bool(
            target.get("prior_file")
        )
        require(
            int(page) in source["pages"]
            and repeated_file == continuation
            and (source["sha256"], int(page)) not in earlier_pages
            and (source["sha256"], int(page)) not in seen,
            f"Repeated or unknown page in final test: {key}",
        )
        seen.add((source["sha256"], int(page)))
        require(
            (target["drawing_id_sha256"] in numbers) == bool(target.get("prior_number")),
            f"Incorrect number overlap flag for {key}",
        )
        require(target["as_built"] == bool(target["marks"]), f"Inconsistent mark for {key}")


def release_groups(spec, case, a, b, version):
    """Show effects of selection, shared designs and different types of evidence."""
    targets = spec["targets"]
    flags = (
        "unselected_option",
        "future_instruction",
        "conditional_or_legend",
        "mixed_issue",
        "basis_target",
        "inset_scan",
        "title_wording",
        "standard_plate",
        "approval",
        "highways",
        "dft",
        "m5",
        "as_constructed",
        "external_record",
        "prior_file",
        "viewing_copy",
        "construction_record_only",
        "related_scheme",
        "archive",
        "issue_box",
        "road",
        "sideways",
        "canada",
        "usa",
        "limited_scope",
        "revision_history",
        "negative_film",
        "rounded_box",
    )
    eligible = included(a)
    groups = {flag: [k for k in eligible if targets[k].get(flag)] for flag in flags}
    if case in ("originals", "independent", "stamps"):
        groups["new-files"] = [k for k in eligible if not targets[k].get("prior_file")]
        groups["new-image-only"] = [
            k
            for k in groups["new-files"]
            if not targets[k].get("text_layer", spec["files"][k.split("@")[0]]["text_layer"])
        ]
    if case.split("_", 1)[0] in (
        "field",
        "originals",
        "holdback",
        "independent",
        "supplement",
        "transfer",
        "stamps",
    ):
        groups["separate-stamp"] = [k for k in eligible if a[k]["has_stamp"]]
    if case in ("independent", "supplement", "transfer"):
        # Keep sheets without a readable number for the status tests.
        groups["no-prior-number"] = [k for k in eligible if not targets[k].get("prior_number")]
    if case in ("supplement", "transfer"):
        groups["image-only-stamps"] = [
            k for k in groups["separate-stamp"] if not targets[k]["text_layer"]
        ]
    if case.split("_", 1)[0] == "stamps":
        for flag in ("stamp", "watermark"):
            groups[flag] = [
                k for k in eligible if any(m["kind"] == flag for m in targets[k]["marks"])
            ]
        groups["other-boxes"] = [k for k in groups["stamp"] if not targets[k].get("rounded_box")]
    if case == "holdback":
        groups["other-stamps"] = [
            k for k in groups["separate-stamp"] if not targets[k].get("viewing_copy")
        ]
    groups["no-known-overlap"] = [
        k
        for k in eligible
        if not any(
            targets[k].get(flag)
            for flag in ("prior_file", "prior_number", "standard_plate", "related_scheme")
        )
    ]
    groups["new-number"] = [
        k
        for k in eligible
        if targets[k]["drawing_id_sha256"] and not targets[k].get("prior_number")
    ]
    # Keep one eligible drawing per source hash, taking the first in the locked manifest.
    first = {}
    for k, t in targets.items():
        if k in a and not (t.get("non_drawing") or t.get("duplicate_of")):
            first.setdefault(spec["files"][k.split("@")[0]]["sha256"], k)
    groups["per-file"] = list(first.values())
    if case in ("originals", "independent", "stamps"):
        groups["per-new-file"] = [k for k in first.values() if not targets[k].get("prior_file")]
    for group, keys in groups.items():
        if keys:
            result = compare({k: a[k] for k in keys}, {k: b[k] for k in keys})
            result.update(file_counts(spec, keys))
            yield f"{case}-{group}/{version}", result


def file_counts(spec, keys):
    """Use distinct source digests, not URLs or transformed copies, to expose clustering."""
    groups = {"source_files": set(), "stamp_files": set(), "target_files": set()}
    for key in keys:
        ref = spec["targets"][key]
        digest = spec["files"][key.split("@")[0]]["sha256"]
        groups["source_files"].add(digest)
        if any(p["kind"] in {"stamp", "watermark"} for p in ref.get("marks", [])):
            groups["stamp_files"].add(digest)
        if ref["dimensions"]:
            groups["target_files"].add(digest)
    return {field: len(digests) for field, digests in groups.items()}


def check_replays(report):
    records = [receipt("drawing", "results"), receipt("drawing-audit", "results")]
    readers = {v: receipt("drawing-scan", v) for v in ALL_READERS}
    require(
        all(
            t["transport"] == "stdio" and t["parser"] == records[0]["parser"]
            for t in [*records, *readers.values()]
        ),
        "Different title reader environment",
    )
    before = {
        **records[0]["sets"],
        **records[1]["sets"],
    }
    for case, result in before.items():
        verify_legacy(case, result)
    for version, reader in readers.items():
        current = reader["sets"]
        require(before.keys() == current.keys() == scan.check.CASES.keys(), "Missing drawing group")
        for case, panel in current.items():
            verify_legacy(case, panel)
            label = case if version == FINAL else f"{case}/{version}"
            report[label] = compare(before[case]["rows"], panel["rows"])

    highway = receipt("public-highways", "results")
    replays = [receipt("public-highways-scan", version) for version in ALL_READERS]
    for test in [highway, *replays]:
        require(
            {k: v["sha256"] for k, v in highway["rows"].items()}
            == {k: v["sha256"] for k, v in test["rows"].items()},
            "Different highway inputs",
        )
        require(
            len(test["rows"]) == 43
            and test["transport"] == "stdio"
            and test["parser"] == highway["parser"]
            and test["fictional_control"] == "owner_review"
            and test["missing_owner_data"] == "invalid_assurance_input",
            "Changed highway sample or controls",
        )
        require(
            scan.nh.summarize(read(scan.nh.SAMPLE), test["rows"]) == test["summary"],
            "Stale highway count",
        )
        calls = [item for row in test["rows"].values() for item in row["queries"].items()]
        require(
            len(calls) == 64
            and all(
                ("document_mismatch" if role in {"issued", "returned"} else "evidence_mismatch")
                in codes
                for role, codes in calls
            ),
            "Missing mismatch queries",
        )
    width = receipt("width-scan", "before")
    require(
        all(width == receipt("width-scan", v) for v in ALL_READERS[2:])
        and len(width["tests"]) == 10,
        "Width check changed",
    )
    report["controls"] = {
        "highways": [t["summary"] for t in (highway, replays[-1])],
        "width_checks": len(width["tests"]),
    }


def verify_copier(group):
    require(
        group["transport"] == "stdio"
        and group["sources_sha256"] == {}
        and set(group["sets"]) == {"copier"},
        "Changed copier panel",
    )
    case = group["sets"]["copier"]
    rows = case["rows"]
    require(set(rows) == set(scan.COPIER), "Missing copier cases")
    require(scan.summary(rows) == case["summary"], "Stale copier summary")
    for key, row in rows.items():
        require(
            not row["duplicate"] and not row["non_drawing"] and not row["has_stamp"],
            "Changed copier labels",
        )
        verify_title(key, row, {"drawing_id": "BX-7216", "revision": "C03", "as_built": True})
        verify_locations(row, scan.copier_targets(key))
    return rows


def failed_inputs(version):
    """Cases with an explicit worker stop, including any excluded context sheets."""
    for prefix, (manifest, _) in GROUPS.items():
        for name in [prefix] + ([COPY_GROUPS[prefix]] if prefix in COPY_GROUPS else []):
            group = receipt(name, version)
            verify_panel(group, manifest, name != prefix)
            for case, panel in group["sets"].items():
                affected = {
                    key: row
                    for key, row in panel["rows"].items()
                    if row["status"] == "stopped" or not row["queries"]
                }
                if affected:
                    yield case, affected, manifest, name != prefix


def reference_for(case, key, manifest, copies):
    if case == "dene":
        return {"dimensions": read(scan.PANEL)[key]}
    if case in ("controls", "stress"):
        return {
            "drawing_id": "BX-7216",
            "revision": "C03",
            "as_built": case == "stress",
            "dimensions": scan.practice_targets(key),
        }
    ref = read(manifest)["targets"][key]
    if copies and case.endswith("degraded"):
        return scan.rotated_targets(ref, raster_sizes(manifest)[key])
    return ref


def stop_counts(old, repeat):
    """One repeat for every affected input. The original observations stand."""
    paired(old, repeat)
    counts = {"affected_inputs": len(old)}
    for role, failed in (
        ("extraction", lambda r: r["status"] == "stopped"),
        ("assurance", lambda r: not r["queries"]),
    ):
        counts[role] = {
            "initial_stops": sum(failed(v) for v in old.values()),
            "repeated_stops": sum(failed(old[k]) and failed(v) for k, v in repeat.items()),
            "new_stops": sum(not failed(old[k]) and failed(v) for k, v in repeat.items()),
        }
    return counts


def verify_retries(data, version=FINAL):
    """Validate one serial diagnostic replay without changing the published comparison."""
    require(
        data["reader"] == version and data["transport"] == "stdio",
        "Changed diagnostic reader or transport",
    )
    groups = list(failed_inputs(version))
    require(data["sets"].keys() == {case for case, *_ in groups}, "Different stopped cases")
    report = {}
    for case, old, manifest, copies in groups:
        retry = data["sets"][case]
        report[case] = stop_counts(old, retry)
        for k, row in retry.items():
            target = reference_for(case, k, manifest, copies)
            if case != "dene":
                verify_title(k, row, target)
            verify_locations(row, target)
    return report


def owner_series(report):
    """Keep a repeated contractor declaration and faint historical stamps apart."""
    for label, release, groups in (
        ("contractor", "e288a274-27d1-40d1-8c26-23adf46e23f5", ("blind",)),
        ("swinford", "a9bdd9a5-5e4c-4466-81a6-237f0346892c", ("fresh", "check")),
    ):
        for render in ("", *scan.RENDERS):
            sides = [{}, {}]
            tag = "_" + render if render else ""
            for group in groups:
                key = "scan-" + group
                spec = read(GROUPS[key][0])
                name = COPY_GROUPS[key] if render else key
                for out, version in zip(sides, ("before", FINAL)):
                    rows = receipt(name, version)["sets"][group + tag]["rows"]
                    for k, row in included(rows).items():
                        file = spec["files"][k.partition("@")[0]]
                        if row["has_stamp"] and file.get("release", "").endswith("/" + release):
                            out[group + "/" + k] = row
            report[f"highways-{label}{tag}/{FINAL}"] = compare(*sides)


def verify_figure_review(rows, review):
    """Bind the later visual audit to every reading and its index on the reviewed page."""
    pages = review["pages"]
    expected = {k for k, row in rows.items() if row["readings"]}
    require(pages.keys() == expected, "Review does not cover all pages with figures")
    counts = Counter()
    for key, page in pages.items():
        row = rows[key]
        readings = row["readings"]
        raw = json.dumps(readings, sort_keys=True, separators=(",", ":")).encode()
        require(
            scan.nh.digest(raw) == page["sha256"] and page["observations"] == len(readings),
            f"Reviewed figures changed on {key}",
        )
        exceptions = page["exceptions"]
        require(
            isinstance(exceptions, dict)
            and exceptions.keys() <= {str(i) for i in range(len(readings))}
            and all(
                issue in {"number", "unit", "kind", "location", "unclear"}
                for issue in exceptions.values()
            ),
            "Unknown reading or unsupported visual review outcome",
        )
        for i, value in enumerate(readings):
            issue = exceptions.get(str(i), "supported")
            counts[issue] += 1
            if i in row["off_panel"]:
                counts["off_panel"] += 1
            if value["method"] == "ocr":
                counts["ocr"] += 1
    return {
        "pages": len(pages),
        "files": len({k.partition("@")[0] for k in pages}),
        "readings": sum(len(rows[k]["readings"]) for k in pages),
        "supported": counts["supported"],
        "ocr": counts["ocr"],
        "off_panel": counts["off_panel"],
        "exceptions": {
            k: counts[k] for k in ("number", "unit", "kind", "location", "unclear") if counts[k]
        },
    }


def run():
    report = {}
    check_replays(report)
    review = read(PUBLIC / "scan-figure-review-2026-12-26.json")
    require(
        review["reader"] == FINAL
        and review["cases"].keys()
        == set(
            scan.SUPPLEMENT_SETS
            + scan.TRANSFER_SETS
            + scan.STAMP_SETS
            + scan.HIGHWAY_SETS
            + scan.STRUCTURE_SETS
        ),
        "Incomplete visual audit",
    )
    verify_release(read(scan.RELEASE))
    verify_release(read(scan.FIELD), scan.FIELD)
    verify_release(read(scan.ORIGINALS), scan.ORIGINALS)
    verify_release(read(scan.HOLDBACK), scan.HOLDBACK)
    verify_release(read(scan.INDEPENDENT), scan.INDEPENDENT)
    verify_release(read(scan.SUPPLEMENT), scan.SUPPLEMENT)
    verify_release(read(scan.TRANSFER), scan.TRANSFER)
    verify_release(read(scan.STAMPS), scan.STAMPS)
    verify_release(read(scan.STRUCTURES), scan.STRUCTURES)
    verify_highway_targets(read(scan.HIGHWAYS))
    owner_series(report)
    for version in ("ninth", "tenth", FINAL):
        report[f"copier/{version}"] = compare(
            verify_copier(receipt("scan-copier", "before")),
            verify_copier(receipt("scan-copier", version)),
        )
    for prefix, (manifest, versions) in GROUPS.items():
        for name in [prefix] + ([COPY_GROUPS[prefix]] if prefix in COPY_GROUPS else []):
            copies = name != prefix
            old = receipt(name, "before")
            verify_panel(old, manifest, copies)
            spec = read(manifest)
            for version in versions:
                if copies and prefix == "scan-blind" and version == "third":
                    continue
                if copies and prefix == "scan-release" and version in ("ninth", "tenth"):
                    continue
                new = receipt(name, version)
                verify_panel(new, manifest, copies)
                require(old["sets"].keys() == new["sets"].keys(), "Different groups")
                for case, baseline in old["sets"].items():
                    a = baseline["rows"]
                    b = new["sets"][case]["rows"]
                    result = compare(a, b)
                    if version == FINAL and case in review["cases"]:
                        result["visual_audit"] = verify_figure_review(b, review["cases"][case])
                    report[f"{case}/{version}"] = result
                    if manifest == scan.HIGHWAYS:
                        result["suffix_only"] = [r["a34-665"]["score"]["as_built"] for r in (a, b)]
                        sizes = raster_sizes(manifest)
                        refs = spec["targets"]
                        if case.endswith("degraded"):
                            refs = {k: scan.rotated_targets(refs[k], sizes[k]) for k in a}
                            result["centre_check"] = [centre_check(r, refs) for r in (a, b)]
                        elif copies:
                            result["centre_check"] = [centre_check(r, refs) for r in (a, b)]
                    if case == "field" and version == FINAL:
                        report[f"field-reviewed/{version}"] = compare(
                            reviewed_field(a, spec["targets"]), reviewed_field(b, spec["targets"])
                        )
                    if not copies and case not in ("dene", "controls", "stress"):
                        result["centre_check"] = [centre_check(r, spec["targets"]) for r in (a, b)]
                    if manifest in {
                        scan.RELEASE,
                        scan.FIELD,
                        scan.ORIGINALS,
                        scan.HOLDBACK,
                        scan.INDEPENDENT,
                        scan.SUPPLEMENT,
                        scan.TRANSFER,
                        scan.STAMPS,
                        scan.STRUCTURES,
                    }:
                        result.update(file_counts(spec, included(a)))
                        report.update(release_groups(spec, case, a, b, version))
                        if copies:
                            refs = spec["targets"]
                            if case.endswith("degraded"):
                                sizes = raster_sizes(manifest)
                                refs = {k: scan.rotated_targets(refs[k], sizes[k]) for k in a}
                            result["centre_check"] = [centre_check(r, refs) for r in (a, b)]
                    if manifest in {scan.BLIND, scan.FRESH, scan.CHECK, scan.VERIFY, scan.RELEASE}:
                        owner = {
                            k
                            for k, v in spec["files"].items()
                            if v["url"].startswith("https://nationalhighways.disclosurelog.co.uk/")
                        }
                        if owner:
                            report[f"highways-{case}/{version}"] = compare(
                                {k: v for k, v in a.items() if k.partition("@")[0] in owner},
                                {k: v for k, v in b.items() if k.partition("@")[0] in owner},
                            )
                    if not copies and case in (
                        "new",
                        "unseen",
                        "blind",
                        "confirm",
                        "fresh",
                        "check",
                        "verify",
                        "release",
                        "field",
                        "originals",
                        "holdback",
                        "independent",
                        "supplement",
                        "transfer",
                        "stamps",
                        "structures",
                    ):
                        files = spec["files"]
                        for has_text in [True, False]:
                            keys = [
                                k
                                for k in a
                                if spec["targets"][k].get(
                                    "text_layer", files[k.split("@")[0]]["text_layer"]
                                )
                                == has_text
                            ]
                            subset = "with-text" if has_text else "image-only"
                            if not keys:
                                continue
                            report[f"{case}-{subset}/{version}"] = compare(
                                {k: a[k] for k in keys}, {k: b[k] for k in keys}
                            )
    return report


def display(report, *, all_groups=False):
    checks = report["controls"]
    old, new = checks["highways"]
    print(
        "National Highways used 43 inputs and flagged 64 mismatches per run. "
        f"Scores unchanged = {old == new}. All {checks['width_checks']} width controls matched."
    )
    print(
        "Correct before>after / eligible. False = false as-built calls. "
        "Stamp = separate stamp or watermark located. Dims = exact kind, value and position.\n"
        "Both +/- = gained/lost pairs. Wrong = incorrect pairs among eligible sheets."
    )
    print(
        f"{'Group':31} {'N':>3} {'Number':>10} {'Revision':>10} {'Both':>10} "
        f"{'Both +/-':>9} {'Wrong':>7} {'As built':>10} {'False':>7} {'Stamp':>9} {'Dims':>10}"
    )
    if all_groups:
        names = [key for key in report if key != "controls"]
    else:
        names = [
            "national",
            "audit",
            *(
                f"{case}/{FINAL}"
                for case in (
                    "dene",
                    *scan.HIGHWAY_SETS,
                    *scan.STRUCTURE_SETS,
                    "structures-as_constructed",
                    "highways-contractor",
                    "highways-swinford",
                    "stress",
                    "copier",
                    "controls",
                    "new",
                    "unseen",
                    "blind",
                    "confirm",
                    "fresh",
                    "check",
                    "verify",
                    "verify-image-only",
                    "verify-with-text",
                    "highways-verify",
                    "a38",
                    *scan.VERIFY_SETS[1:],
                    "release",
                    "release-image-only",
                    "release-with-text",
                    "release-per-file",
                    "release-new-number",
                    "release-no-known-overlap",
                    "highways-release",
                    *scan.RELEASE_SETS[1:],
                    "detail",
                    "field",
                    "field-reviewed",
                    "field-image-only",
                    "field-with-text",
                    "field-per-file",
                    "field-new-number",
                    "field-no-known-overlap",
                    "field-highways",
                    "field-approval",
                    *scan.FIELD_SETS[1:],
                    "originals",
                    "originals-image-only",
                    "originals-new-files",
                    "originals-new-image-only",
                    "originals-per-new-file",
                    "originals-prior_file",
                    "originals-m5",
                    "originals-external_record",
                    "holdback",
                    "holdback-per-file",
                    "holdback-no-known-overlap",
                    "holdback-highways",
                    "holdback-image-only",
                    "holdback-inset_scan",
                    "holdback-viewing_copy",
                    "holdback-other-stamps",
                    "holdback-construction_record_only",
                    *scan.HOLDBACK_SETS[1:],
                    "independent",
                    "independent-no-prior-number",
                    "independent-new-number",
                    "independent-highways",
                    "independent-per-file",
                    "independent-image-only",
                    "independent-separate-stamp",
                    "independent-issue_box",
                    "independent-no-known-overlap",
                    "supplement",
                    "supplement-highways",
                    "supplement-road",
                    "supplement-image-only",
                    "supplement-with-text",
                    "supplement-new-number",
                    "supplement-no-known-overlap",
                    "supplement-per-file",
                    "supplement-unselected_option",
                    "supplement-separate-stamp",
                    "supplement-basis_target",
                    *scan.SUPPLEMENT_SETS[1:],
                    "transfer",
                    "transfer-image-only",
                    "transfer-per-file",
                    "transfer-separate-stamp",
                    "transfer-image-only-stamps",
                    "transfer-limited_scope",
                    *scan.TRANSFER_SETS[1:],
                    "stamps",
                    "stamps-new-files",
                    "stamps-prior_file",
                    "stamps-negative_film",
                    "stamps-rounded_box",
                    "stamps-watermark",
                    "stamps-other-boxes",
                    *scan.STAMP_SETS[1:],
                )
            ),
        ]
    for name in names:
        row = report[name]
        a, b = row["observations"]

        def ratio(x, y, n):
            return f"{x}>{y}/{n}" if n else "-"

        def field(key):
            s = row[key]
            return ratio(s["before"], s["after"], s["eligible"])

        stamp = ratio(a["stamp_hits"], b["stamp_hits"], row["stamp_pages"])
        dims = ratio(
            a["dimensions"].get("correct", 0), b["dimensions"].get("correct", 0), row["targets"]
        )
        fp = ">".join(map(str, row["as_built"]["spurious"]))
        wrong = ">".join(map(str, row["pair"]["wrong"]))
        net = f"+{row['pair']['gained']}/-{row['pair']['lost']}"
        print(
            f"{name:31} {row['sheets']:3} {field('drawing_id'):>10} {field('revision'):>10} "
            f"{field('pair'):>10} {net:>9} {wrong:>7} {field('as_built'):>10} {fp:>7} "
            f"{stamp:>9} {dims:>10}"
        )
    print(f"Use supplement/{FINAL} for the previously unused UK files.")
    print(f"Keep transfer/{FINAL} separate. It tests North American drawings.")
    print(f"Use stamps/{FINAL} for a targeted UK follow-up including new pages of earlier files.")
    print("The image copies reuse the same drawings. Earlier groups are development replays.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Include gains, losses and wrong reads")
    parser.add_argument(
        "--all", action="store_true", help="Display intermediate and subgroup results"
    )
    args = parser.parse_args()
    results = run()
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        display(results, all_groups=args.all)
