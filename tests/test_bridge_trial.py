"""Disjoint River Coquet archive and contemporary bridge sample."""

from copy import deepcopy

import pytest

from scripts import compare_bridge_fallback as earlier
from scripts import compare_bridge_historical as study
from scripts import run_bridge_benchmark as runner

u = study.u
reserve = u.reserve


def test_originals_and_scan_labels_are_separate():
    spec = u.check_reserve("trial27")
    groups = u.groupings(spec, "trial27")
    assert len(spec["files"]) == 5
    for name, count, eligible, points, named in [
        ("all", 46, 31, 138, 135),
        ("bridge_scans", 15, 0, 11, 10),
        ("new_project", 17, 17, 79, 77),
        ("known_project", 29, 14, 59, 58),
        ("lower_thames", 12, 12, 22, 22),
        ("downhill", 2, 2, 26, 26),
    ]:
        sheets = [spec["targets"][k] for k in groups[name]]
        dims = [d for sheet in sheets for d in sheet["dimensions"]]
        assert len(sheets) == count
        assert sum(bool(r["revision_sha256"]) for r in sheets) == eligible
        assert len(dims) == points
        assert sum(d["kind"] != "unassigned" for d in dims) == named
    assert groups["coquet"] == groups["bridge_scans"] == groups["image_only"]
    for key, ref in spec["targets"].items():
        assert ref["drawing_id_sha256"]
        assert ref["as_built"] == (key in groups["coquet"])
        assert "review_input" not in ref
        if key in groups["coquet"]:
            assert [m["kind"] for m in ref["marks"]] == ["stamp"]
            assert ref["revision_sha256"] is None


def test_new_sample_excludes_identifiers_even_from_last_short_replay(monkeypatch):
    spec = deepcopy(reserve.manifest("trial27"))
    first = next(iter(spec["targets"].values()))
    prior = next(iter(reserve.manifest("late")["targets"].values()))
    first["drawing_id_sha256"] = prior["drawing_id_sha256"]
    monkeypatch.setattr(reserve, "manifest", lambda case: spec)
    with pytest.raises(ValueError, match="Repeated UK"):
        u.check_reserve("trial27")


def test_only_pinned_readers_can_run_the_trial(tmp_path, monkeypatch):
    mod = reserve.update
    assert study.PLAN.previous == earlier.PLAN.output
    assert study.PLAN.lock == reserve.TRIAL_LOCK
    assert study.DIRECT == (*earlier.DIRECT, "trial27")
    assert not study.PLAN.all_inputs
    for side in ("before", "historical"):
        jobs = list(runner.commands(side, ["trial27"], tmp_path, tmp_path))
        assert len(jobs) == 1 and jobs[0][0].stem == "trial27"
    for side in ("trial", "after", "automatic", "release", "current", "fallback"):
        with pytest.raises(ValueError):
            list(runner.jobs(side, ["trial27"]))
    monkeypatch.setattr(mod.bridge, "reader_hash", lambda: mod.HISTORICAL_READER)
    monkeypatch.setattr(mod.lines, "crosscheck_hash", lambda: mod.CURRENT_SUPPORT)
    assert reserve.identity()["reader_commit"] == mod.HISTORICAL
    with pytest.raises(ValueError):
        mod.identity(historical=True, current=True)
    with pytest.raises(ValueError):
        mod.identity(fallback=True)
    for selection in ("final", "serial"):
        jobs = list(runner.jobs("historical", [selection]))
        names = [name for name, *_ in jobs]
        assert len(set(names)) == len(names)
        assert ("trial27" in names) == (selection == "final")
        for _, tool, args, _ in jobs:
            if tool == "check_bridge_update":
                assert "--historical" in args
    assert "trial27" not in {job[0] for job in runner.jobs("fallback", ["final"])}
