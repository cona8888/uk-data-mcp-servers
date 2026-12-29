"""Offline contract for the historical bridge study. No publisher or OCR access."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from scripts import compare_bridge_scans as bench
from scripts import run_bridge_benchmark as runner


@pytest.mark.parametrize(
    ("name", "files", "pages", "controls", "primary", "eligible", "targets"),
    [("challenge", 19, 102, 2, 73, 57, 106), ("confirmation", 16, 145, 3, 104, 102, 134)],
)
def test_unchanged_reference_and_exclusions(
    name, files, pages, controls, primary, eligible, targets
):
    spec = bench.check_manifest(name)
    refs = spec["targets"]
    assert len(spec["files"]) == files and len(refs) == pages
    assert sum(bool(v.get("non_drawing")) for v in refs.values()) == controls
    uk = [
        t
        for k, t in refs.items()
        if spec["files"][k.partition("@")[0]]["group"] in bench.NEW_UK
        and not t.get("known_identifier")
    ]
    assert len(uk) == primary
    assert sum(bool(t["drawing_id_sha256"] and t["revision_sha256"]) for t in uk) == eligible
    assert sum(len(t["dimensions"]) for t in uk) == targets
    if name == "confirmation":
        assert sum(len(v["dimensions"]) for v in refs.values()) == 140
        assert sum(len(v["dimensions"]) for v in refs.values() if v.get("known_identifier")) == 6
        assert sum(not v["text_layer"] for v in uk) == 50
        assert sum(len(v["dimensions"]) for v in uk if not v["text_layer"]) == 26
        assert sum(bool(t["as_built"]) for t in uk) == 0
        assert sum(bool(t["as_built"]) for t in refs.values()) == 25


def test_changed_label_fails_even_if_valid_json(tmp_path, monkeypatch):
    path = tmp_path / "copy.json"
    spec = bench.check_manifest()
    spec["targets"]["tr059@33"]["revision_sha256"] = None
    bench.save(path, spec)
    monkeypatch.setitem(bench.bridge.REFERENCES, "challenge", path)
    with pytest.raises(ValueError, match="Changed labels"):
        bench.check_manifest()


def test_legacy_replay_restores_baseline_and_still_checks_fresh_parser(tmp_path):
    ref = bench.previous.receipt("drawing-scan", bench.previous.FINAL)
    saved = {"before": {k: bench.edits(g["rows"], g["rows"]) for k, g in ref["sets"].items()}}
    bench.save(tmp_path / "legacy-repeat.json", ref)
    scores, record = bench.legacy(tmp_path, saved, sides=("before", "repeat"))
    assert record["repeat"] == saved["before"]
    assert bench.legacy(None, record, sides=("before", "repeat"))[0] == scores
    bench.save(tmp_path / "legacy-wrong.json", {**ref, "parser": "different"})
    with pytest.raises(ValueError, match="Changed legacy cases"):
        bench.legacy(tmp_path, saved, sides=("before", "wrong"))


def test_batches_plan_covers_all_and_only_expected_readers(tmp_path):
    planned = {}
    for side in bench.READERS:
        jobs = list(runner.commands(side, ["all"], tmp_path, Path("cache"), True))
        planned[side] = {f.stem for f, _ in jobs}
        assert len(jobs) == len(planned[side])
        for f, command in jobs:
            assert Path(command[1]).is_file()
            dest = f.parent if f.stem in runner.reserve.ALL else f
            assert command[command.index("--out") + 1] == str(dest)
            assert ("--fetch" in command) == (not f.stem.startswith("width-"))
            if f.stem.startswith("national-"):
                assert Path(command[command.index("--cache") + 1]).name == "highways-20261223"
            if f.stem.startswith("new-"):
                assert command[3:7] == ["new", "dene", "stress", "controls"]
    assert planned["trial"] == {
        f"{k}-trial" for k in bench.bridge.CASES if k.startswith("challenge")
    }
    assert planned["after"] == {
        *(
            s.replace("-before", "-after")
            for s in planned["before"]
            - set(
                runner.reserve.FINAL
                + runner.reserve.PROOF
                + runner.reserve.FIGURES
                + runner.reserve.LATE
                + runner.reserve.TRIAL
                + runner.reserve.FILM
            )
        ),
        "large",
    }
    assert {"national-before", "width-before", "confirmation-before"} <= planned["before"]
    assert set(runner.reserve.FILM) <= planned["before"]
    assert not set(runner.reserve.FILM) & (planned["trial"] | planned["after"])
    assert next(reversed(list(runner.jobs("before", ["all"]))))[0] == "stops-before"
    with pytest.raises(ValueError):
        list(runner.jobs("trial", ["confirmation"]))
    for _, cmd in runner.commands("after", ["owner"], tmp_path, tmp_path):
        assert "--fetch" not in cmd


def test_automatic_replay_plan_has_separate_reference_and_repeat_checks(tmp_path):
    commands = list(runner.commands("automatic", ["all"], tmp_path, tmp_path))
    names = [path.stem for path, _ in commands]
    expected = {
        *runner.reserve.CASES,
        *runner.reserve.update.CASES,
        "large",
        "width-after",
        "national-after",
    }
    assert len(names) == len(expected)
    assert set(names) == expected
    assert names[-1] == "stops"
    for path, args in commands:
        assert Path(args[1]).is_file() and "--fetch" not in args
        target = (
            path.parent
            if path.stem in {*runner.reserve.CASES, *runner.reserve.update.CASES}
            else path
        )
        assert Path(args[args.index("--out") + 1]) == target
    reserve = list(runner.commands("automatic", ["reserve"], tmp_path, tmp_path))
    assert [f.stem for f, _ in reserve] == list(runner.reserve.CASES)
    assert all(
        "--standard" in args for _, args in runner.commands("before", ["lines"], tmp_path, tmp_path)
    )


def test_wrong_installed_reader_or_transport_is_rejected():
    sha = bench.READERS["after"]
    data = {"reader_sha256": sha, "reader_commit": bench.bridge.READERS[sha], "transport": "stdio"}
    bench.verify_reader(data, "after")
    with pytest.raises(ValueError):
        bench.verify_reader(data, "before")
    with pytest.raises(ValueError):
        bench.verify_reader({**data, "transport": "other"}, "after")


def test_last_blind_selection_only_runs_with_paired_readers(tmp_path):
    for side in ("release", "before"):
        group = list(runner.commands(side, ["holdout"], tmp_path, tmp_path))
        assert [f.stem for f, _ in group] == list(runner.reserve.FINAL)
        for f, cmd in group:
            assert Path(cmd[cmd.index("--out") + 1]) == f.parent
    for side in ("after", "automatic", "trial"):
        with pytest.raises(ValueError):
            list(runner.jobs(side, ["holdout"]))


def test_changed_rows_round_trip_detects_rewritten_values_flags_or_bytes():
    original = {
        "input": {
            "sha256": "0" * 64,
            "score": {"revision": "unresolved"},
            "old_field": True,
        }
    }
    row = {"sha256": "0" * 64, "score": {"revision": "correct"}, "observed": 4}
    new = {"input": row}
    delta = bench.edits(original, new)
    assert bench.restore(original, delta) == new
    assert "old_field" in original["input"]
    with pytest.raises(ValueError, match="base"):
        bench.restore(new, delta)
    for field in ("sha256", "non_drawing", "duplicate", "has_stamp"):
        with pytest.raises(ValueError, match="Different"):
            bench.edits(original, {"input": {**row, field: "a" * 64}})
    changed = deepcopy(delta)
    changed["changes"]["input"]["set"]["score"]["revision"] = "wrong"
    with pytest.raises(ValueError, match="row data"):
        bench.restore(original, changed)
    with pytest.raises(ValueError, match="Unknown delta"):
        bench.restore(original, {**delta, "override": {}})


def test_revision_row_is_cited_and_never_silently_upgraded():
    ref = {"marks": [{"kind": "revision", "centre": [210, 312]}]}
    row = {
        "history_boxes": [[201, 300, 218, 319]],
        "history_matches": True,
        "hint_only": True,
        "issues": ["check_revision_history"],
    }
    bench.check_history(row, ref)
    for changes in (
        {"hint_only": False},
        {"issues": []},
        {"history_matches": False},
        {"history_boxes": [[201, 1001, 202, 1002]]},
        {"history_boxes": [[240, 410, 241, 415]]},
    ):
        with pytest.raises(ValueError):
            bench.check_history({**row, **changes}, ref)


def test_interrupted_history_hint_needs_a_matching_review_box_and_both_warnings():
    ref = {"marks": [{"kind": "revision", "centre": [210, 312]}]}
    row = {
        "history_boxes": [[201, 300, 218, 319]],
        "history_matches": True,
        "hint_only": True,
        "status": "partial",
        "score": {"as_built": "unresolved"},
        "issues": ["check_stamp_text", "ocr_time_limit"],
    }
    bench.check_history(row, ref)
    for changes in (
        {"status": "ok"},
        {"issues": ["ocr_time_limit"]},
        {"issues": ["check_stamp_text"]},
        {"hint_only": False},
        {"has_stamp": True},
        {"mark_boxes": [[201, 300, 218, 319]]},
        {"score": {"as_built": "correct"}},
        {"history_boxes": [[201, 610, 218, 625]], "history_matches": False},
    ):
        with pytest.raises(ValueError):
            bench.check_history({**row, **changes}, ref)


def test_processing_either_or_both_calls_are_counted_without_replacing_failures():
    ok = {"status": "partial", "queries": ["document_mismatch"], "issues": []}
    rows = {
        "a": {**ok, "status": "stopped", "queries": []},
        "b": {**ok, "status": "stopped"},
        "c": {**ok, "queries": [], "issues": ["check_render_limit"]},
        "d": {**ok, "issues": ["ocr_time_limit", "document_time_limit"]},
        "e": {**ok, "issues": ["check_reduced_scan"]},
    }
    counts = bench.totals(rows)
    assert counts["inputs"] == 5 and counts["challenged"] == 3
    assert counts["assurance_stops"] == counts["extraction_stops"] == 2
    assert counts["affected_inputs"] == 3
    assert counts["time_limited"] == counts["reduced_image"] == counts["no_render"] == 1


def test_gain_and_loss_tallied_separately_when_total_does_not_change():
    row = bench.previous.receipt("scan-structures", bench.previous.FINAL)["sets"]["structures"]
    a = {k: r for k, r in row["rows"].items() if r["targets"]}
    b = deepcopy(a)
    one, two, *_ = a
    a[one]["targets"][0]["located"] = "correct"
    b[one]["targets"][0]["located"] = "unresolved"
    a[two]["targets"][0]["located"] = "wrong"
    b[two]["targets"][0]["located"] = "correct"
    change = bench.metrics(a, b, {})["dimension_changes"]
    assert change["gained"] == change["lost"] == 1
    assert change["counts"]["wrong_to_correct"] == 1
    assert change["counts"]["correct_to_unresolved"] == 1


def test_forth_warnings_older_sheets_and_additional_stamps_have_their_own_panel():
    spec = bench.check_manifest("archive")
    refs = spec["targets"]
    assert len(refs) == 37
    assert sum(t.get("non_drawing", False) for t in refs.values()) == 3
    assert sum(bool(t["as_built"]) for t in refs.values()) == 7
    assert sum(not t["text_layer"] for t in refs.values()) == 26
    assert sum(len(t["dimensions"]) for t in refs.values()) == 11
    assert [k for k, t in refs.items() if t.get("known_identifier")] == ["s5-a2@6"]
    warnings = [k for k, t in refs.items() if t.get("negated")]
    assert warnings == [f"frb-end@{page}" for page in range(30, 34)]
    assert all(not refs[k]["as_built"] for k in warnings)
    assert not bench.NEW_UK.intersection(v["group"] for v in spec["files"].values())


def test_extra_checks_distinguish_missing_labels_wrong_units_and_margin():
    point = {"value_mm": "1780", "kind": "width", "centre": [105, 108]}
    refs = {"sheet": {"dimensions": [point]}}
    good = {"kind": "width", "value_mm": "1780", "bbox": [100, 105, 120, 116]}

    def check(*readings):
        return bench.location_checks({"sheet": {"readings": readings}}, refs)

    assert check(good)["unique_nearby"] == {"same_kind": 1}
    assert check({**good, "kind": "unassigned"})["unique_nearby"] == {"needs_label": 1}
    assert check({**good, "kind": "cover"})["unique_nearby"] == {"different_kind": 1}
    assert check({**good, "value_mm": "178"})["unique_nearby"] == {"wrong_value": 1}
    assert check(good, good)["unique_nearby"] == {"ambiguous": 1}
    assert check({**good, "bbox": [108, 105, 130, 116]}) == {
        "no_margin": {"unresolved": 1},
        "unique_nearby": {"same_kind": 1},
    }
    refs["sheet"]["dimensions"].append({**point, "centre": [116, 103]})
    assert check(good)["unique_nearby"] == {"ambiguous": 2}


def test_preselected_points_and_visual_review_cannot_be_moved():
    original = bench.previous.receipt("scan-supplement", bench.previous.FINAL)
    rows = original["sets"]["supplement"]["rows"]
    audit = bench.read(bench.EVIDENCE / "scan-figure-review-2026-12-26.json")["cases"]["supplement"]
    bench.previous.verify_figure_review(rows, audit)
    key = next(k for k, r in rows.items() if any(t["located"] == "correct" for t in r["targets"]))
    target = bench.read(bench.scan.SUPPLEMENT)["targets"][key]
    edited = deepcopy(rows[key])
    bench.previous.verify_locations(edited, target)
    for item in edited["readings"]:
        item["bbox"] = [0, 0, 1, 1]
    with pytest.raises(ValueError, match="location score"):
        bench.previous.verify_locations(edited, target)
    with pytest.raises(ValueError, match="Reviewed figures"):
        bench.previous.verify_figure_review({**rows, key: edited}, audit)


def test_incomplete_or_doubled_batch_does_not_reconstruct(tmp_path):
    first = {"transport": "stdio", "sets": {"one": {}}, "sources_sha256": {}}
    bench.save(tmp_path / "one-before.json", first)
    with pytest.raises(ValueError, match="Incomplete"):
        bench.read_group(tmp_path, "before", ["one", "two"])
    second = {**first, "sets": {"one": {}, "two": {}}}
    bench.save(tmp_path / "two-before.json", second)
    with pytest.raises(ValueError, match="repeated"):
        bench.read_group(tmp_path, "before", ["one", "two"])


def test_wrong_stamp_or_input_cannot_enter_new_sets():
    spec = bench.check_manifest("archive")
    ref = spec["targets"]["s5-b3@32"]
    panel = {"rows": {}, "summary": {}}
    with pytest.raises(ValueError, match="Incomplete"):
        bench.verify_new(spec, "archive", panel)
    assert ref["marks"][0]["kind"] == "status"
    assert len({r["sheet_sha256"] for r in spec["targets"].values()}) == len(spec["targets"])
