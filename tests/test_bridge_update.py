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
