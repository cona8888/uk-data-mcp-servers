"""Offline contracts for the supplemental cross-check and erratum."""

from copy import deepcopy

import pytest

from scripts import compare_bridge_lines as study


def test_manual_mark_cannot_supply_a_value_or_unit():
    mark = {"bbox": [30, 30, 80, 45], "rotate_ccw": 0, "reason": "read_original"}
    row = {"sha256": "1" * 64, "dimensions": [], "manual_checks": [mark]}
    assert not study.figures(row, {})["readings"]
    for change in (
        {"value_mm": "50"},
        {"raw": "300mm"},
        {"bbox": [0, 0, 0, 8]},
        {"rotate_ccw": 42},
    ):
        with pytest.raises(ValueError, match="Manual checks"):
            study.figures({**row, "manual_checks": [{**mark, **change}]}, {})


def test_change_to_source_value_box_or_unit_is_detected():
    item = {
        "method": "ocr",
        "printed": "1.5m",
        "unit_basis": "printed_suffix",
        "kind": "unassigned",
        "value_mm": "1500",
        "bbox": [55, 66, 79, 86],
        "unit_bbox": [55, 66, 79, 86],
        "line_bbox": [14, 90, 133, 101],
        "line_type": "opposing_arrows",
        "rotate_ccw": 0,
    }
    ref = {"dimensions": [{"centre": [66, 77], "kind": "width", "value_mm": "1500"}]}
    row = {
        "sha256": "a" * 64,
        "dimensions": [item],
        "status": "review",
        "manual_checks": [],
        "title": None,
        "issues": ["check_title_manually"],
    }
    study.verify_extra(row, row, final=True)
    got = study.figures(row, ref)
    points = study.c.location_checks({"test": got}, {"test": ref})
    assert points["unique_nearby"] == {"needs_label": 1}
    for change in (
        {"value_mm": "150"},
        {"unit_basis": "general_note"},
        {"unit_bbox": [10, 20, 110, 120]},
        {"kind": "width"},
        {"bbox": [50, 60, 50, 72]},
        {"line_type": "assumed"},
    ):
        with pytest.raises(ValueError, match="number, unit or position"):
            study.figures({**row, "dimensions": [{**item, **change}]}, ref)
    for change in (
        {"sha256": "wrong"},
        {"status": "unreadable"},
        {"issues": []},
        {"status": "approved"},
    ):
        with pytest.raises(ValueError):
            study.verify_extra({**row, **change}, row, final=True)


def test_optional_title_has_its_own_review_and_cannot_supply_a_pair_without_revision():
    title = {
        "drawing_id_sha256": "7" * 64,
        "revision_sha256": None,
        "bbox": [1, 1, 10, 8],
        "revision_bbox": [11, 1, 15, 8],
    }
    row = {
        "sha256": "0" * 64,
        "title": title,
        "status": "review",
        "manual_checks": [],
        "dimensions": [],
        "issues": ["check_dimensions_manually", "check_title_manually"],
    }
    study.verify_extra(row, row, final=True)
    assert study.pair(["correct", "blank"]) is None
    assert study.pair(["correct", "unresolved"]) == "unresolved"
    assert study.pair(["correct", "wrong"]) == "wrong"
    with pytest.raises(ValueError, match="title"):
        study.verify_extra({**row, "title": {**title, "revision_bbox": None}}, row, final=True)


def test_posthoc_review_does_not_rewrite_failed_or_inconsistent_evidence():
    changes = study.labels.changes()
    assert len(changes["confirmation"]) == 11
    key = "tr059@33"
    original = {
        "status": "partial",
        "sha256": "0" * 64,
        "score": {"drawing_id": "correct", "revision": "wrong"},
    }
    reference = deepcopy(original)
    edit = changes["challenge"][key]
    replay = {"sha256": "0" * 64, "status": "partial", "candidate": edit["revised"]}

    def sensitivity(**extra):
        return study.changed_titles(
            "challenge", "trial", changes["challenge"], {key: {**replay, **extra}}, {key: original}
        )

    assert sensitivity()["locked"]["pair"] == {"wrong": 1}
    assert sensitivity()["sensitivity"]["pair"] == {"correct": 1}
    for candidate in (None, edit["locked"]):
        check = sensitivity(candidate=candidate)
        assert check["changes"] == {key: "unconfirmed"}
        assert check["locked"] == check["sensitivity"]
    assert sensitivity(status="stopped", candidate=None)["changes"] == {key: "unconfirmed"}
    with pytest.raises(ValueError, match="Invalid re-read"):
        sensitivity(sha256="different")
    assert original == reference


def test_additional_sample_and_locked_references():
    assert (
        study.c.digest(study.lines.SAMPLE.read_bytes().replace(b"\r\n", b"\n")) == study.SAMPLE_SHA
    )
    spec = study.read(study.lines.SAMPLE)
    assert len(spec["files"]) == 7
    assert sum(len(v["pages"]) for v in spec["files"].values()) == 24
    refs = list(spec["targets"].values())
    assert len({r["sheet_sha256"] for r in refs}) == 24
    assert sum(len(r["dimensions"]) for r in refs) == 71
    assert sum(bool(r["revision_sha256"] and r["drawing_id_sha256"]) for r in refs) == 12
    earlier = set()
    for source in study.c.bridge.REFERENCES.values():
        earlier.update(x["sheet_sha256"] for x in study.read(source)["targets"].values())
    assert not earlier.intersection(r["sheet_sha256"] for r in refs)
    assert not any(r["as_built"] for r in refs)
