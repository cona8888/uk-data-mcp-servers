"""First-use evidence and ordinary replays must retain separate denominators."""

from copy import deepcopy

import pytest

from scripts import compare_bridge_current as current
from scripts import run_bridge_benchmark as runner

u = current.u
reserve = u.reserve


def test_pinned_cases_are_distinct_and_do_not_inflate_the_uk_sample():
    spec = u.check_reserve("proof")
    rows = reserve.targets("proof")
    copies = reserve.targets("proof_mono")
    groups = u.groupings(spec, "proof")
    assert len(rows) == 66 and len(copies) == 65
    assert len(groups["uk_bridges"]) == 57 and len(groups["new_bridges"]) == 28
    assert len(groups["status_control"]) == 4 and len(groups["us"]) == 5
    assert set(groups["status_control"]).isdisjoint(groups["uk_bridges"])
    assert set(groups["us"]).isdisjoint(groups["uk"])
    assert len(groups["bridge_scans"]) == 6
    assert len(groups["companion_units"]) == 1
    assert sum(len(rows[k]["dimensions"]) for k in groups["new_bridges"]) == 86
    assert sum(len(r["dimensions"]) for r in rows.values()) == 268
    assert sum(r["as_built"] for r in rows.values()) == 9
    assert rows.keys() - copies.keys() == {"f24e3@1"}
    assert rows["f24e3@1"]["review_input"] == "mono"
    assert len({r["mono_sha256"] for r in copies.values()}) == len(copies)
    assert len({r["sheet_sha256"] for r in rows.values()}) == len(rows)


def test_technical_illustrations_are_separate_from_drawing_scores():
    spec = u.check_reserve("figures")
    groups = u.groupings(spec, "figures")
    assert len(groups["all"]) == 21 and len(groups["negative_control"]) == 7
    assert not {"uk_bridges", "new_bridges"} & groups.keys()
    assert len(groups["archive_scans"]) == 14
    assert len(groups["inspection"]) == 5 and len(groups["digital"]) == 2
    for name, n in [("archive_scans", 45), ("inspection", 24), ("digital", 9)]:
        assert sum(len(spec["targets"][k]["dimensions"]) for k in groups[name]) == n
    assert all(not r["drawing_id_sha256"] for r in spec["targets"].values())


def test_proof_rejects_repeated_or_replaced_sheets(monkeypatch):
    original = reserve.manifest("proof")
    for mutation in ("hash", "number", "source", "host", "source tag"):
        spec = deepcopy(original)
        row = spec["targets"]["f24b0@2"]
        if mutation == "hash":
            row["sheet_sha256"] = spec["targets"]["f24b0@1"]["sheet_sha256"]
        elif mutation == "number":
            row["drawing_id_sha256"] = spec["targets"]["f24b0@1"]["drawing_id_sha256"]
        elif mutation == "source":
            spec["files"]["s21l2"]["pages"][0] = 3
        elif mutation == "host":
            spec["files"]["s21l2"]["url"] = "https://example.org/untrusted"
        else:
            spec["files"]["s21l2"].pop("continuation")
        monkeypatch.setattr(reserve, "manifest", lambda case, s=spec: s)
        with pytest.raises(ValueError):
            u.check_reserve("proof")


def test_current_replay_pairs_every_group_and_keeps_later_inputs_separate(tmp_path):
    full = current.full
    entries = list(runner.commands("current", ["all"], tmp_path, tmp_path))
    names = {f.stem for f, _ in entries}
    assert len(entries) == len(names)
    combined = set(full.OLD) - {"dene", "stress", "controls"}
    assert names == set(current.DIRECT) | {k + "-current" for k in combined} | {
        "national-after",
        "large",
        "width-after",
        "legacy-current",
        "stops",
    }
    assert set(current.PLAN.details).isdisjoint(full.OLD)
    assert current.PLAN.previous == full.OUTPUT
    assert current.PLAN.reader != full.RELEASE
    assert current.PLAN.lock == full.c.fingerprint([reserve.PROOF_LOCK, reserve.FIGURE_LOCK])
    assert set(full.DIRECT).isdisjoint(reserve.PROOF)
    assert entries[-1][0].stem == "stops"
    for path, args in entries:
        if path.stem in reserve.update.CASES:
            assert "--current" in args and "--release" not in args
        if path.stem in current.DIRECT:
            assert str(path.parent) == args[args.index("--out") + 1]
    for side in ("trial", "release", "automatic", "after"):
        with pytest.raises(ValueError):
            list(runner.jobs(side, ["proof"]))
    for side in ("current", "before"):
        runs = list(runner.commands(side, ["proof"], tmp_path, tmp_path))
        assert tuple(path.stem for path, _ in runs) == reserve.PROOF
        illustrations = list(runner.commands(side, ["figures"], tmp_path, tmp_path))
        assert tuple(path.stem for path, _ in illustrations) == reserve.FIGURES


def test_archive_reader_requires_the_corresponding_ocr_support(monkeypatch):
    module = reserve.update
    monkeypatch.setattr(module.bridge, "reader_hash", lambda: module.CURRENT_READER)
    monkeypatch.setattr(module.lines, "crosscheck_hash", lambda: module.SUPPORT)
    with pytest.raises(ValueError, match="supporting OCR"):
        reserve.identity()
    monkeypatch.setattr(module.lines, "crosscheck_hash", lambda: module.CURRENT_SUPPORT)
    assert {**reserve.identity(), "transport": "stdio"} == current.CURRENT
    with pytest.raises(ValueError):
        module.identity(release=True)
