"""Archive checks never replace ordinary runs or spend a dimension point twice."""

import hashlib
import json
from pathlib import Path

import pytest

from scripts import compare_archive_marks as archive


def test_final_pages_distinguish_a_returned_query_from_a_successful_read():
    data = archive.load(archive.ADDENDUM_FILE, archive.ADDENDUM_LOCK)
    repeat = archive.load(archive.REPEAT_FILE, archive.REPEAT_LOCK)
    assert data["archive"]["archive_modules"] == repeat["default"]["archive_modules"]
    results = archive.compare_records(data, "addendum")
    refs = [archive.targets(k) for k in (*archive.GROUPS, "records", "addendum")]
    assert len({v["render_sha256"] for r in refs for v in r.values()}) == 49 + 36 + 28
    assert len({v["sheet_sha256"] for r in refs for v in r.values()}) == 49 + 36 + 28
    for side in ("before", "microfilm"):
        assert sum(v[side]["pages"] for v in results.values()) == 28
        assert sum(v[side]["queries_returned"] for v in results.values()) == 28
        assert sum(v[side]["positions"] for v in results.values()) == 48
        assert sum(v[side]["readings"] for v in results.values()) == 0
        assert results["forth"][side]["limits"]["pdf_raster_limit"] == 8
        assert results["forth"][side]["titles"]["pair"] == {"unresolved": 8}
        assert results["earthworks"][side]["titles"]["pair"] == {"correct": 3}
        assert results["nz_heading"][side]["stamp_targets"] == 0
        assert results["nz_heading"][side]["title_marks"] == 1
        assert results["nz_heading"][side]["located_title_marks"] == 0
    assert results["forth"]["archive"]["grades"] == {"stopped": 8}
    with pytest.raises(ValueError, match="Wrong control"):
        archive.compare_records(data)
    data["standard"]["addendum"]["before"]["rows"]["doc52_1@61"]["targets"][0]["located"] = (
        "correct"
    )
    with pytest.raises(ValueError, match="Wrong dimension location"):
        archive.compare_records(data, "addendum")


def test_record_checks_do_not_pool_different_countries_or_annotated_copies():
    data = archive.load(archive.CONTROL_FILE, archive.CONTROL_LOCK)
    report = archive.compare_records(data)
    assert (
        data["archive"]["archive_modules"] == archive.load()["archive"]["retest"]["archive_modules"]
    )
    assert len({v["render_sha256"] for v in archive.targets("records").values()}) == 36
    for group, size, count, stamps in [
        ("uk", 14, 2, 0),
        ("nz_imperial", 7, 0, 1),
        ("nz_duplicate", 1, 0, 1),
        ("nz_metric", 2, 5, 0),
        ("nz_plan", 1, 7, 1),
        ("nz_annotations", 11, 77, 11),
    ]:
        for side in ("before", "microfilm"):
            result = report[group][side]
            assert result["pages"] == result["queries_returned"] == size
            assert result["stopped"] == result["matched"] == result["readings"] == 0
            assert result["positions"] == count
            assert result["located_stamps"] == stamps
        extra = report[group]["archive"]
        assert extra["returned"] == 0 and "stopped" not in extra["grades"]
    assert report["nz_imperial"]["microfilm"]["stamp_targets"] == 3
    assert report["nz_annotations"]["microfilm"]["titles"]["pair"]["correct"] == 7
    assert report["nz_annotations"]["archive"]["issues"]["stamp_search_limit"] == 11
    with pytest.raises(ValueError):
        archive.insets.manifest(True, False, True)
    data["standard"]["records"]["before"]["rows"].pop("nz43a@93")
    with pytest.raises(ValueError, match="Changed standard sample"):
        archive.compare_records(data)


def test_checked_runs_keep_the_limits_and_the_fixed_denominators():
    data = archive.load()
    report = archive.compare(data)
    for group, n in (("insets", 9), ("rail", 44), ("diagrams", 292)):
        for side in ("before", "microfilm"):
            result = report["standard"][group][side]
            assert result["positions"] == n
            assert result["matched"] == result["stopped"] == 0
            assert result["pages"] == result["queries_returned"]
    history = report["archive"]
    final = history["retest"]
    assert len(data["archive"]["retest"]["archive_modules"]) == 6
    assert final == history["wording"]
    assert final["film28"]["grades"]["correct_footer"] == 12
    assert final["film28"]["grades"]["stamp_hit"] == 2
    assert final["trial27"]["grades"]["stamp_hit"] == 15
    assert final["highways"]["grades"]["stamp_hit"] == 3
    assert final["stamps"]["marked_locations"] == 24
    assert final["stamps"]["grades"]["wording_at_stamp"] == 21
    assert final["stamps"]["grades"]["wording_elsewhere"] == 3
    assert sum(x["issues"].get("stamp_search_limit", 0) for x in final.values()) == 37
    assert sum(x["issues"].get("check_render_limit", 0) for x in final.values()) == 23
    assert sum(x["issues"].get("stamp_not_checked", 0) for x in final.values()) == 158
    assert sum(x["grades"].get("stopped", 0) for x in history["first"].values()) == 15
    assert sum(x["grades"].get("stopped", 0) for x in history["short"].values()) == 2
    assert sum(x["grades"].get("stopped", 0) for x in final.values()) == 0
    assert sum(report["excluded_interruption"].values()) == 78
    assert final["insets"]["matched"] == 1
    assert history["rail_retest"]["rail"]["matched"] == 21
    extra = history["further"]["diagrams"]
    assert extra["matched"] == 19 and extra["returned"] == 22
    assert extra["notes"] == 10 and extra["sheets_with_figures"] == 9


def test_archive_comparison_binds_the_code_and_preserves_first_exposures():
    data = archive.load()
    files = data["archive"]["retest"]["archive_modules"]
    assert files == data["archive"]["further"]["archive_modules"]
    assert files == data["archive"]["rail_retest"]["archive_modules"]
    replay = archive.load(archive.REPEAT_FILE, archive.REPEAT_LOCK)
    current = replay["default"]["archive_modules"]
    assert files.keys() == current.keys()
    assert {k.split(".")[-1] for k in files if files[k] != current[k]} == {
        "_archive_worker",
        "_report_insets",
        "_short_stamp",
        "_survey_figures",
    }
    recovery = archive.load(archive.RECOVERY_FILE, archive.RECOVERY_LOCK)
    plots = archive.load(archive.PLOTS_FILE, archive.PLOTS_LOCK)
    latest = archive.load(archive.PLOT_RETEST_FILE, archive.PLOT_RETEST_LOCK)
    assert recovery["default"]["archive_modules"] == plots["archive"]["archive_modules"]
    for module, sha in latest["default"]["archive_modules"].items():
        path = Path(__file__).resolve().parents[1] / "src" / (module.replace(".", "/") + ".py")
        assert sha == hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    for text in ("source_text", "preview_png", "pdf_base64"):
        assert text not in json.dumps([data, replay, recovery, plots, latest])
    refs = [archive.targets(k) for k in archive.GROUPS]
    assert len({v["render_sha256"] for group in refs for v in group.values()}) == 49
    assert not any("cairn30@244" in group for group in refs)
    assert len({v["sheet_sha256"] for group in refs for v in group.values()}) == 49
    with pytest.raises(ValueError):
        archive.insets.manifest(True, True)


def test_archive_replay_keeps_both_gains_and_losses():
    replay = archive.load(archive.REPEAT_FILE, archive.REPEAT_LOCK)
    report = archive.compare_repeat(replay)
    assert sum(v["after"]["sheets"] for v in report.values()) == 327
    assert not any(v["after"]["grades"].get("stopped") for v in report.values())
    assert {k for k, v in report.items() if v["changed_sheets"]} == {"diagrams", "records"}
    assert report["records"]["changed_sheets"] == ["nz43a@88", "nz43a@91", "nz43a@93"]
    assert report["records"]["after"]["grades"]["stamp_hit"] == 3
    retest = report["diagrams"]
    assert retest["before"]["matched"] == 19
    assert retest["after"]["matched"] == 65 and retest["after"]["returned"] == 70
    assert retest["after"]["notes"] == retest["after"]["sheets_with_figures"] == 19
    assert len(retest["gains"]) == 47 and retest["losses"] == [("cairn30@269", 13)]
    assert archive.targets("diagrams")["cairn30@269"]["dimensions"][13]["value_mm"] == "200"
    replay["rail"]["archive_modules"]["unknown"] = "other"
    with pytest.raises(ValueError, match="Mixed archive readers"):
        archive.compare_repeat(replay)


def test_plot_recovery_keeps_skipped_scans_and_revision_zeros():
    data = archive.load(archive.RECOVERY_FILE, archive.RECOVERY_LOCK)
    stats = archive.compare_recovery(data)
    assert sum(v["after"]["sheets"] for v in stats.values()) == 355
    assert not any(v["after"]["grades"].get("stopped") for v in stats.values())
    assert {k for k, v in stats.items() if v["changed_sheets"]} == {"addendum"}
    outcome = stats["addendum"]
    assert outcome["before"]["grades"]["stopped"] == 8
    assert len(outcome["changed_sheets"]) == 8
    assert outcome["after"]["correct_pairs"] == 6
    assert outcome["after"]["issues"]["plot_titles_only"] == 8
    rows = data["addendum"]["sets"]["addendum"]["rows"]
    rows["z27f0@35"]["revision_sha256"] = hashlib.sha256(b"1").hexdigest()
    with pytest.raises(ValueError, match="Wrong revision grade"):
        archive.compare_recovery(data)


@pytest.mark.parametrize(
    "field", ["matched_index", "value_mm", "bbox", "line_bbox", "sha256", "missing"]
)
def test_mismatch_stops_the_comparison(field):
    group = archive.load()["archive"]["rail_retest"]["sets"]["rail"]
    row = group["rows"]["cairn30@251"]
    if field == "missing":
        del group["rows"]["nr-7-5@3"]
    elif field == "sha256":
        row[field] = "x" * 64
    else:
        row["figures"][0][field] = {
            "matched_index": None,
            "value_mm": "33",
            "bbox": [1, 2, 3, 4],
            "line_bbox": [0, 0, 1, 1],
        }[field]
    with pytest.raises(ValueError):
        archive.panel_score("rail", group)


def test_do_not_count_three_extra_figures_in_the_selected_sample():
    group = archive.load()["archive"]["further"]["sets"]["diagrams"]
    extra = {
        (k, t["value_mm"])
        for k, v in group["rows"].items()
        for t in v.get("figures", [])
        if t["matched_index"] is None
    }
    assert extra == {("cairn30@262", "402"), ("cairn30@262", "122"), ("cairn30@266", "130")}


def test_further_plots_separate_first_pass_and_later_recovery():
    trial = archive.compare_plots(archive.load(archive.PLOTS_FILE, archive.PLOTS_LOCK))
    sets = [archive.targets(k) for k in (*archive.GROUPS, *archive.CONTROLS)]
    assert len({v["render_sha256"] for r in sets for v in r.values()}) == 140
    assert len({v["sheet_sha256"] for r in sets for v in r.values()}) == 140
    for side in ("before", "microfilm"):
        assert sum(v[side]["pages"] for v in trial.values()) == 27
        assert sum(v[side]["queries_returned"] for v in trial.values()) == 27
        assert sum(v[side]["positions"] for v in trial.values()) == 10
        assert sum(v[side]["matched"] for v in trial.values()) == 0
        assert sum(v[side]["titles"]["pair"].get("correct", 0) for v in trial.values()) == 9
        assert sum(v[side]["limits"].get("pdf_raster_limit", 0) for v in trial.values()) == 18
    replay = archive.load(archive.PLOT_RETEST_FILE, archive.PLOT_RETEST_LOCK)
    stats = archive.compare_plot_retest(replay)
    assert sum(v["after"]["sheets"] for v in stats.values()) == 382
    assert not any(v["after"]["grades"].get("stopped") for v in stats.values())
    assert {k for k, v in stats.items() if v["changed_sheets"]} == {"addendum", "plots"}
    assert stats["addendum"]["after"]["correct_pairs"] == 8
    assert stats["plots"]["before"]["grades"]["stopped"] == 18
    final = stats["plots"]["after"]
    assert final["issues"]["plot_crops_only"] == final["issues"]["stamp_not_checked"] == 18
    assert final["issues"]["stamp_search_limit"] == 2
    assert final["correct_pairs"] == 23 and final["other_pairs"] == 1
    assert final["correct_revisions"] == 24
    assert stats["plots"]["erratum"]["correct_pairs_after_review"] == 24
    assert final["matched"] == final["returned"] == len(stats["plots"]["gains"]) == 9
    assert final["positions"] == 10 and not stats["plots"]["losses"]
    rows = replay["plots"]["sets"]["plots"]["rows"]
    assert "spans" not in rows["b57_011@1"]
    assert rows["b57_481@1"]["repeated"] is False
    assert sum(v["spans"][0]["context"] == "note" for v in rows.values() if "spans" in v) == 5


@pytest.mark.parametrize("field", ["context", "value_mm", "line_bbox", "matched_index", "copy"])
def test_span_must_be_a_single_printed_value_at_the_expected_point(field):
    group = archive.load(archive.PLOT_RETEST_FILE, archive.PLOT_RETEST_LOCK)["plots"]["sets"][
        "plots"
    ]
    values = group["rows"]["b57_001@1"]["spans"]
    if field == "copy":
        values.append({**values[0], "matched_index": None})
    else:
        values[0][field] = {
            "context": "note",
            "value_mm": "720000",
            "line_bbox": [0, 0, 1000, 1000],
            "matched_index": None,
        }[field]
    with pytest.raises(ValueError):
        archive.panel_score("plots", group)
