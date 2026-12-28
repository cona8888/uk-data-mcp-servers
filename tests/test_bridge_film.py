"""Unseen scans, drawing numbers and bridge dimensions for the microfilm reader."""

from copy import deepcopy

import pytest

from scripts import compare_bridge_historical as earlier
from scripts import compare_bridge_microfilm as study
from scripts import run_bridge_benchmark as runner

u = study.u
reserve = u.reserve


def test_scans_imperial_controls_and_other_assets_are_separate():
    spec = u.check_reserve("film28")
    groups = u.groupings(spec, "film28")
    assert len(spec["files"]) == 10
    for name, count, eligible, points, named in [
        ("all", 106, 71, 262, 258),
        ("uk", 74, 71, 262, 258),
        ("uk_bridges", 64, 61, 203, 199),
        ("bridge_scans", 3, 0, 4, 0),
        ("new_project", 4, 4, 17, 17),
        ("new_bridges", 2, 2, 12, 12),
        ("lower_thames_new", 43, 43, 80, 80),
        ("culvert", 5, 5, 38, 38),
        ("underpass", 1, 1, 9, 9),
        ("traffic", 2, 2, 5, 5),
        ("gantry", 2, 2, 7, 7),
        ("us", 32, 0, 0, 0),
    ]:
        sheets = [spec["targets"][k] for k in groups[name]]
        dims = [d for sheet in sheets for d in sheet["dimensions"]]
        assert len(sheets) == count
        assert sum(bool(r["revision_sha256"]) for r in sheets) == eligible
        assert len(dims) == points
        assert sum(d["kind"] != "unassigned" for d in dims) == named
    assert set(groups["bridge_scans"]) == {"z27j0@222", "z27j0@232", "z27j0@234"}
    assert groups["image_only"] == ["z27j0@234"]
    assert set(groups["us"]).isdisjoint(groups["uk"])
    for key, ref in spec["targets"].items():
        assert bool(ref["drawing_id_sha256"]) == (key in groups["uk"])
        assert ref["as_built"] == (key in groups["coquet_new"])
        assert "review_input" not in ref
        if key in groups["coquet_new"]:
            assert [m["kind"] for m in ref["marks"]] == ["stamp"]
            assert ref["revision_sha256"] is None
        if key in groups["us"]:
            assert ref["imperial"] and not ref["dimensions"]


def test_reject_reused_sheet_or_number_from_development(monkeypatch):
    spec = deepcopy(reserve.manifest("film28"))
    prior = reserve.manifest("trial27")
    target = spec["targets"]["z27j0@222"]
    target["drawing_id_sha256"] = prior["targets"]["z27j0@217"]["drawing_id_sha256"]
    monkeypatch.setattr(reserve, "manifest", lambda case: spec)
    with pytest.raises(ValueError, match="Repeated UK number"):
        u.check_reserve("film28")
    spec["files"]["z27j0"]["pages"][0] = 217
    with pytest.raises(ValueError, match="Previously used"):
        u.check_reserve("film28")


def test_only_pinned_readers_can_run_final_sample(tmp_path, monkeypatch):
    mod = reserve.update
    assert study.PLAN.previous == earlier.PLAN.output
    assert study.PLAN.lock == reserve.FILM_LOCK
    assert study.PLAN.all_inputs
    assert study.PLAN.repeats
    assert set(study.DIRECT) == {*earlier.DIRECT, *study.archive.DIRECT, "film28"}
    assert all(k in study.DIRECT for k in ("highways_degraded", "structures_faded", "trial27"))
    for side in ("before", "microfilm"):
        jobs = list(runner.commands(side, ["film28"], tmp_path, tmp_path))
        assert len(jobs) == 1 and jobs[0][0].stem == "film28"
    for side in ("after", "automatic", "release", "current", "fallback", "historical"):
        with pytest.raises(ValueError):
            list(runner.jobs(side, ["film28"]))
    monkeypatch.setattr(mod.bridge, "reader_hash", lambda: mod.MICROFILM_READER)
    monkeypatch.setattr(mod.lines, "crosscheck_hash", lambda: mod.CURRENT_SUPPORT)
    assert reserve.identity()["reader_commit"] == mod.MICROFILM
    assert runner.installed() == "microfilm"
    with pytest.raises(ValueError):
        mod.identity(historical=True, microfilm=True)
    with pytest.raises(ValueError):
        mod.identity(historical=True)
    for selection in ("final", "serial"):
        jobs = list(runner.jobs("microfilm", [selection]))
        names = [name for name, *_ in jobs]
        assert len(set(names)) == len(names)
        if selection == "final":
            assert set(study.DIRECT) <= set(names)
            assert {"legacy-microfilm", "labels_copies", "structures_degraded"} <= set(names)
            assert "stops" not in names
        else:
            assert "stops" in names and "film28" not in names
            assert not any(name in names for name in study.u.REVIEW_HISTORY)
        for _, tool, args, _ in jobs:
            if tool == "check_bridge_update":
                assert "--microfilm" in args
    assert "film28" not in {job[0] for job in runner.jobs("historical", ["final"])}
