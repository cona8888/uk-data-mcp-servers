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
        ("bridge_image", 12, 4, 21, 20),
        ("bridge_scans", 10, 2, 1, 0),
        ("no_text_cad", 2, 2, 20, 20),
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


def test_extra_safety_warnings_cannot_mask_a_width_regression():
    expected = u.p.receipt("width-scan", u.p.FINAL)
    assert not u.width_warnings(expected, expected)
    actual = deepcopy(expected)
    sample = actual["tests"]["original_as_issued"]
    sample["queries"].extend(["revision_mismatch", "evidence_mismatch"])
    assert u.width_warnings(actual, expected) == {"revision_mismatch": 1, "evidence_mismatch": 1}
    sample["queries"].remove("measurement_unresolved")
    with pytest.raises(ValueError):
        u.width_warnings(actual, expected)
    for key in ["original_as_issued", "transcribed_agreement"]:
        changed = deepcopy(expected)
        changed["tests"][key]["register_updated"] = True
        with pytest.raises(ValueError):
            u.width_warnings(changed, expected)
    changed = deepcopy(expected)
    changed["tests"]["original_as_issued"]["queries"] = ["other_warning"]
    with pytest.raises(ValueError):
        u.width_warnings(changed, expected)


def test_final_panels_are_exactly_the_replayed_original_inputs(tmp_path):
    from scripts import compare_bridge_fallback as last

    paired = list(runner.commands("fallback", ["final"], tmp_path, tmp_path))
    solo = list(runner.commands("fallback", ["serial"], tmp_path, tmp_path))
    owner = {"national-after", "width-after", "large"}
    assert len(paired) == len(last.DIRECT) + 4
    assert {name.stem for name, _ in paired} == {*last.DIRECT, *owner, "labels"}
    assert {name.stem for name, _ in solo} == {*u.SERIAL, *owner, "stops"}
    assert last.PLAN.fresh == ("late",)
    assert last.PLAN.lock == rv.LATE_LOCK
    assert last.PLAN.previous == archive.PLAN.output
    assert not last.PLAN.all_inputs and archive.PLAN.all_inputs
    assert len(last.DIRECT) == 15
    assert set(last.DIRECT) == {k for k in archive.DIRECT if "_" not in k} | {"late"}
    for mode, selected in (("current", ["final"]), ("fallback", ["final", "owner"])):
        with pytest.raises(ValueError):
            list(runner.jobs(mode, selected))


def test_final_release_cannot_be_scored_with_an_earlier_reader():
    from scripts import compare_bridge_fallback as last

    u.verify_version(last.FALLBACK, last.FALLBACK)
    assert last.FALLBACK["support_sha256"] == archive.CURRENT["support_sha256"]
    for k in ("reader_commit", "reader_sha256", "support_sha256", "transport"):
        altered = {**last.FALLBACK, k: "changed"}
        with pytest.raises(ValueError, match="Unexpected automatic reader"):
            u.verify_version(altered, last.FALLBACK)
    with pytest.raises(ValueError):
        u.verify_version(archive.CURRENT, last.FALLBACK)
