"""Last sample, reader guard and boundary between the replays."""

from copy import deepcopy

import pytest

from scripts import compare_bridge_current as archive
from scripts import run_bridge_benchmark as runner

u = archive.u
rv = u.reserve


def test_extra_sample_is_disjoint_and_preserves_separate_denominators():
    spec = u.check_reserve("late")
    groups = u.groupings(spec, "late")
    rows = spec["targets"]
    assert len(spec["files"]) == 12 and len(rows) == 67
    for group, count, eligible, points, named in [
        ("all", 67, 57, 131, 124),
        ("uk_bridges", 50, 40, 97, 90),
        ("drainage", 17, 17, 34, 34),
        ("new_bridges", 39, 29, 40, 37),
        ("bridge_scans", 12, 4, 21, 20),
        ("imperial", 8, 0, 0, 0),
        ("broken_encoding", 10, 10, 16, 14),
    ]:
        sample = [rows[k] for k in groups[group]]
        assert len(sample) == count
        assert sum(bool(r["revision_sha256"]) for r in sample) == eligible
        dims = [pt for r in sample for pt in r["dimensions"]]
        assert len(dims) == points
        assert sum(pt["kind"] != "unassigned" for pt in dims) == named
    assert set(groups["uk_bridges"]).isdisjoint(groups["drainage"])
    assert set(groups["new_bridges"]).isdisjoint(groups["known_project"])
    assert groups["converted"] == ["q26o1@20", "q26o1@24"]
    for key in groups["converted"]:
        assert rows[key]["sheet_sha256"] != rows[key]["pdf_sha256"]
        assert rows[key]["page_bytes"] > rv.nh.MAX_PDF
    assert sum(bool(r["as_built"]) for r in rows.values()) == 2
    assert all(rows[k]["marks"][0]["kind"] == "revision" for k in groups["repairs"])
    assert "late" not in archive.DIRECT


def test_late_rejects_recurring_identifiers(monkeypatch):
    spec = deepcopy(rv.manifest("late"))
    first = next(iter(rv.targets("proof").values()))
    spec["targets"]["r26h0@201"]["drawing_id_sha256"] = first["drawing_id_sha256"]
    monkeypatch.setattr(rv, "manifest", lambda name: spec)
    with pytest.raises(ValueError, match="Repeated UK number"):
        u.check_reserve("late")


def test_fallback_guard_and_separate_plan(monkeypatch, tmp_path):
    module = rv.update
    monkeypatch.setattr(module.bridge, "reader_hash", lambda: module.FALLBACK_READER)
    monkeypatch.setattr(module.lines, "crosscheck_hash", lambda: module.CURRENT_SUPPORT)
    assert rv.identity() == module.identity(fallback=True)
    with pytest.raises(ValueError, match="Choose one"):
        module.identity(current=True, fallback=True)
    with pytest.raises(ValueError, match="pinned automatic"):
        module.identity(current=True)
    monkeypatch.setattr(module.lines, "crosscheck_hash", lambda: module.SUPPORT)
    with pytest.raises(ValueError, match="supporting OCR"):
        rv.identity()
    for side in ("before", "fallback"):
        runs = list(runner.commands(side, ["late"], tmp_path, tmp_path))
        assert len(runs) == 1 and runs[0][0].stem == "late"
    for side in ("trial", "after", "automatic", "release", "current"):
        with pytest.raises(ValueError):
            list(runner.jobs(side, ["late"]))
    plans = list(runner.commands("fallback", ["all"], tmp_path, tmp_path))
    assert len(set(path for path, _ in plans)) == len(plans)
    for path, args in plans:
        if path.stem in module.CASES:
            assert "--fallback" in args and "--current" not in args
    assert plans[-1][0].stem == "stops"
