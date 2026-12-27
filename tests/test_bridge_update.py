"""Reproducible checks for the automatic reader and the last unseen selection."""

from __future__ import annotations

from copy import deepcopy

import pytest

from scripts import compare_bridge_update as update

c = update.c


def test_distinct_final_sheets_and_oversize_handling():
    spec = update.check_reserve()
    groups = update.groupings(spec, "reserve")
    assert len(spec["files"]) == 11 and len(groups["all"]) == 30
    assert len(groups["known_project"]) == 12
    assert len(groups["new_project"]) == 8
    assert len(groups["uk_bridges"]) == 16
    assert len(groups["uk"]) == 20 and len(groups["us"]) == 10
    refs = spec["targets"]
    assert len({refs[k]["drawing_id_sha256"] for k in groups["uk"]}) == 20
    assert sum(len(refs[k]["dimensions"]) for k in groups["uk"]) == 66
    assert sum(bool(refs[k]["revision_sha256"]) for k in groups["uk"]) == 13
    assert sum(bool(refs[k]["as_built"]) for k in groups["uk"]) == 4
    assert all(not refs[k]["dimensions"] for k in groups["us"])
    assert (
        refs["ca19c@10"]["revision_history"] and refs["ca19c@10"]["marks"][0]["kind"] == "revision"
    )
    copies = update.reserve.targets("reserve_mono")
    assert refs.keys() - copies.keys() == {"ma19f@69"}
    converted = refs["ma19f@69"]
    assert converted["review_input"] == "mono"
    assert converted["sheet_sha256"] != converted["pdf_sha256"]
    assert converted["page_bytes"] > update.scan.nh.MAX_PDF
    assert len({t["mono_sha256"] for t in copies.values()}) == 29


def test_reader_and_shared_ocr_module_pins():
    for key in ("transport", "support_sha256", "reader_sha256", "reader_commit"):
        with pytest.raises(ValueError, match="reader"):
            update.verify_version({**update.AUTOMATIC, key: "changed"})
    with pytest.raises(ValueError, match="reserve"):
        update.reserve.targets("not_a_test")


def test_release_holdout_keeps_controls_and_related_projects_separate():
    spec = update.check_reserve("holdout21")
    groups = update.groupings(spec, "holdout21")
    refs = spec["targets"]
    assert len(spec["files"]) == 22 and len(refs) == 44
    assert len(groups["uk_bridges"]) == 36
    assert len(groups["new_bridges"]) == 17
    assert len(groups["bridge_image"]) == 13
    assert len(groups["bridge_scans"]) == 16
    controls = set(groups["status_control"]) | set(groups["us"])
    assert len(controls) == 8
    assert controls.isdisjoint(groups["uk_bridges"])
    assert {k for k, r in refs.items() if r["as_built"]} == controls
    assert sum(len(refs[k]["dimensions"]) for k in groups["uk_bridges"]) == 117
    assert len({r["mono_sha256"] for r in refs.values()}) == 44
    assert len(update.reserve.targets("holdout21_mono")) == len(refs)
    assert update.reserve.BASELINE == update.c.READERS["before"]
    assert not any(t["value_mm"] == "7800" for t in refs["s21l3@9"]["dimensions"])


def test_panel_definitions_resolve_for_every_render():
    assert len(set(update.CASES)) == len(update.PER_CASE) == len(set(update.PER_CASE.values()))
    assert set(update.SERIAL) <= set(update.CASES)
    for key in update.CASES:
        spec = update.references(key)
        groups = update.groupings(spec, key)
        assert groups["all"]
        if key.startswith("confirmation"):
            assert len(groups["uk"]) == 104
            assert len(groups["highway_schemes"]) == 66
        elif key.startswith("challenge"):
            assert len(groups["uk"]) == 73
        elif key.startswith("extension"):
            assert len(groups["uk"]) == 27 and len(groups["design"]) == 22
        elif key.startswith("archive"):
            assert len(groups["all"]) == 34
        elif key.startswith("lines"):
            assert len(groups["all"]) == 24 and len(groups["thickthorn"]) == 8


def test_only_the_prespecified_location_can_earn_credit():
    case = "structures"
    rows = update.p.receipt("scan-structures", update.p.FINAL)["sets"][case]["rows"]
    update.verify_rows(case, rows)
    tampered = deepcopy(rows)
    target = next(r for r in tampered.values() if r["targets"])["targets"][0]
    target["located"] = "correct" if target["located"] != "correct" else "unresolved"
    with pytest.raises(ValueError):
        update.verify_rows(case, tampered)


def test_replay_cannot_credit_a_missing_challenge():
    control = {
        "national": update.p.receipt("public-highways-scan", update.p.FINAL),
        "width": update.p.receipt("width-scan", update.p.FINAL),
        "large": {"rows": {}, "transport": "loopback-asgi"},
    }
    data = control["national"]["rows"]
    with pytest.raises(ValueError, match="isolated-page"):
        update.owner(control)
    changed = deepcopy(control)
    key = next(k for k, v in data.items() if "issued" in v["queries"])
    changed["national"]["rows"][key]["queries"]["issued"] = []
    with pytest.raises(ValueError, match="substitution"):
        update.owner(changed)


def test_release_checks_reader_and_support_and_replays_every_group(monkeypatch, tmp_path):
    from scripts import run_bridge_benchmark as runner

    reader = update.u
    monkeypatch.setattr(reader.bridge, "reader_hash", lambda: reader.RELEASE_READER)
    monkeypatch.setattr(reader.lines, "crosscheck_hash", lambda: reader.SUPPORT)
    version = {"transport": "stdio", **reader.identity(release=True)}
    assert update.reserve.identity() == reader.identity(release=True)
    update.verify_version(version, version)
    with pytest.raises(ValueError):
        reader.identity()
    with pytest.raises(ValueError):
        update.verify_version(version)
    monkeypatch.setattr(reader.lines, "crosscheck_hash", lambda: "unexpected")
    with pytest.raises(ValueError, match="supporting"):
        reader.identity(release=True)
    plan = list(runner.commands("release", ["all"], tmp_path, tmp_path))
    files = {f.stem for f, _ in plan}
    assert len(plan) == len(files)
    assert files >= {
        *reader.CASES,
        *update.reserve.CASES,
        "national-after",
        "width-after",
        "large",
        "legacy-release",
    }
    assert plan[-1][0].stem == "stops"
    for _, _, copies, cases in c.old_groups():
        check = cases if copies else cases[:1]
        for case in check:
            assert (case if case in reader.HISTORY else case + "-release") in files
    for filename, command in plan:
        if filename.stem in reader.CASES:
            assert "--release" in command
        assert "--fetch" not in command
