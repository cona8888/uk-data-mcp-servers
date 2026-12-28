"""Keep unseen inputs, earlier runs and serial diagnostics separate in the release comparison."""

from __future__ import annotations

from copy import deepcopy

import pytest

from scripts import compare_bridge_release as release

c, u = release.c, release.u


def test_release_plan_covers_the_repeated_cases_and_both_unseen_inputs(tmp_path):
    from scripts import run_bridge_benchmark as runner

    runs = list(runner.commands("release", ["all"], tmp_path, tmp_path))
    names = {f.stem for f, _ in runs}
    assert len(names) == len(runs)
    packed = set(release.OLD) - {"dene", "stress", "controls"}
    assert names == set(release.DIRECT) | {k + "-release" for k in packed} | {
        "national-after",
        "large",
        "width-after",
        "legacy-release",
        "stops",
    }
    assert set(release.HOLDOUT).isdisjoint(u.CASES)
    assert set(release.OLD).isdisjoint(release.DIRECT)
    assert len(set(release.DETAILS.values())) == len(release.DIRECT)
    for path, args in runs:
        if path.stem in u.u.CASES:
            assert "--release" in args
        if path.stem in release.DIRECT:
            assert str(path.parent) == args[args.index("--out") + 1]
    assert runs[-1][0].stem == "stops"


def test_repeat_denominators_include_all_failures_and_exclude_copier():
    previous = {}
    for group, _, _, _ in c.old_groups():
        record = u.p.receipt(group, u.p.FINAL)
        for key, item in record["sets"].items():
            previous[key] = (item["rows"], item["rows"])
    result = release.history_stats(previous)
    assert result["all"]["calls"][0]["inputs"] == 3937
    assert result["original"]["calls"][0]["inputs"] == 1240
    assert result["copies"]["calls"][0]["inputs"] == 2697
    assert result["all"]["stops"] == {"both": 88, "neither": 3849}
    for mode in u.scan.RENDERS:
        assert result[mode]["calls"][0]["inputs"] == 899


def test_recovery_counts_either_failure_only_once_and_flags_limited_recovery():
    example = u.p.receipt("scan-structures", u.p.FINAL)["sets"]["structures"]["rows"]
    key = next(k for k, r in example.items() if r["status"] != "stopped" and r["queries"])
    current = {key: {**example[key], "issues": ["ocr_time_limit"]}}
    old = {key: {**example[key], "status": "stopped", "queries": []}}
    assert release.changes(old, current) == {"recovered": 1, "recovered_with_limit": 1}
    assert release.changes(current, old) == {"new_stop": 1}
    assert release.changes(old, old) == {"both": 1}
    with pytest.raises(ValueError):
        release.changes(old, {key: {**current[key], "sha256": "c" * 64}})


def test_breakdown_retains_kinds_and_file_clustering():
    rows = u.p.receipt("scan-structures", u.p.FINAL)["sets"]["structures"]["rows"]
    scores = release.breakdown(rows, rows)
    assert sum(v["targets"] for v in scores["properties"].values()) == 15
    assert sum(v["after"] for v in scores["source_files"].values()) == 0
    changed = deepcopy(rows)
    item = next(row for row in changed.values() if row.get("targets"))
    item["targets"][0]["kind"] = "unknown"
    with pytest.raises(ValueError):
        release.breakdown(rows, changed)


def test_changes_to_the_release_and_model_are_detected():
    assert release.RELEASE["reader_sha256"] not in c.bridge.READERS
    assert release.RELEASE["reader_sha256"] != u.AUTOMATIC["reader_sha256"]
    for key in release.RELEASE:
        with pytest.raises(ValueError):
            u.verify_version({**release.RELEASE, key: "modified"}, release.RELEASE)


def test_unit_bearing_sketch_without_a_line_still_needs_callout_evidence():
    item = {
        "method": "ocr",
        "kind": "unassigned",
        "value_mm": "25",
        "unit": "mm",
        "review_required": True,
        "page": 1,
        "printed_unit": "mm",
        "unit_basis": "value",
        "label": "Inspection callout",
        "context": "Confirm which leader applies.",
        "bbox": [50, 60, 60, 70],
        "label_bbox": [40, 30, 70, 45],
    }
    assert u.scan.check_trace(item)["kind"] == "unassigned"
    for change in [
        {"label": ""},
        {"unit_basis": "label"},
        {"method": "layout"},
        {"context": ""},
        {"label_bbox": []},
        {"label_bbox": [0, 2, 5, 1]},
        {"label_bbox": [1, 2, 3, 2]},
        {"line_bbox": [1, 2, 1, 2]},
        {"line_bbox": [-1, 2, 3, 2]},
        {"line_bbox": [1, 2, 3, 1001]},
        {"line_bbox": [1, 2, 3, "2"]},
        {"printed_unit": "m"},
    ]:
        with pytest.raises(ValueError):
            u.scan.check_trace({**item, **change})
    assert u.scan.check_trace({**item, "method": "layout", "line_bbox": [8, 60, 97, 61]})
    for rule in ([8, 60, 97, 60], [60, 30, 60, 70]):
        assert u.scan.check_trace({**item, "line_bbox": rule})
