"""The offline comparison must fail closed on stale or incomplete results."""

import gzip
import json
from collections import Counter
from copy import deepcopy

import pytest

from scripts import compare_bridge_sheets as report


def test_caption_replays_keep_prior_samples_and_use_the_new_identity():
    assert report.VERSIONS["openings"] != report.VERSIONS["captions"]
    pairs = {
        k.removesuffix("-openings"): v for k, v in report.STUDIES.items() if k.endswith("-openings")
    }
    pairs["opening-trial"] = report.STUDIES["opening-trial"]
    for key, (scope, _, method) in pairs.items():
        assert report.STUDIES[key + "-captions"] == (scope, ("microfilm", "captions"), method)
        assert report.groups("captions", scope) == {
            k: {name.replace("-openings", "-captions") for name in names}
            for k, names in report.groups("openings", scope).items()
        }


def test_consultation_holdout_separates_profiles_and_issues():
    report.sheets.check_selection()
    cases = report.sheets.SECTION_TRIAL
    specs = [report.sheets.manifest(case) for case in cases]
    assert [len(s["targets"]) for s in specs] == [3, 15, 54]
    rows = [r for s in specs for r in s["targets"].values()]
    assert len({r["drawing_id_sha256"] for r in rows}) == 72
    assert all(r["revision_sha256"] and not r["as_built"] for r in rows)
    assert sum(r.get("review_input") == "mono" for r in rows) == 7
    assert not any(r["dimensions"] for r in rows[3:])
    targets = [pt for r in rows for pt in r["dimensions"]]
    assert Counter(t["kind"] for t in targets) == {"width": 83, "clearance": 2}
    assert Counter(t.get("qualifier") for t in targets) == {
        None: 73,
        "minimum": 6,
        "if applicable": 2,
        "where applicable": 4,
    }
    scope, sides, _ = report.STUDIES["section-trial"]
    assert sides == ("microfilm", "captions")
    assert report.groups("captions", scope) == {scope: {*cases, "review"}}
    controls = report.sheets.manifest("lockissuesheets")["targets"]
    assert {row["matched_page"] for row in controls.values()} == {"locked779x0@8", "locked779x0@12"}
    assert all(len(r["dimensions"]) == 8 for r in controls.values())
    assert "lockissuesheets" not in report.sheets.RESERVED


def test_unseen_design_options_are_repeated_sections():
    report.sheets.check_selection()
    cases = report.sheets.CAPTION_TRIAL
    options, repeated = (report.sheets.manifest(k)["targets"] for k in cases)
    assert len(options) == 19 and len(repeated) == 13
    rows = [*options.values(), *repeated.values()]
    assert len({r["drawing_id_sha256"] for r in rows}) == 32
    assert all(r["revision_sha256"] and not r["as_built"] for r in rows)
    assert sum(r.get("review_input") == "mono" for r in rows) == 10
    assert Counter(len(r["dimensions"]) for r in options.values()) == {0: 17, 8: 2}
    assert Counter(len(r["dimensions"]) for r in repeated.values()) == {4: 1, 8: 12}
    assert Counter(t["value_mm"] for r in rows for t in r["dimensions"]) == {"1000": 56, "3650": 60}
    scope, sides, _ = report.STUDIES["caption-trial"]
    assert sides == ("microfilm", "overprints", "openings", "captions")
    for side in sides:
        assert report.groups(side, scope) == {scope: {*cases, "review"}}


def test_arundel_and_consultation_references_are_separate():
    report.sheets.check_selection()
    arun, bores = (report.sheets.manifest(k) for k in report.sheets.OPENING_TRIAL)
    drawings, views = arun["targets"].values(), bores["targets"].values()
    assert len(drawings) == len({r["drawing_id_sha256"] for r in drawings}) == 7
    assert all(r["drawing_id_sha256"] and r["revision_sha256"] for r in drawings)
    assert len(views) == 6
    assert not any(r["drawing_id_sha256"] or r["revision_sha256"] for r in views)
    assert not any(r["marks"] or r["as_built"] for r in (*drawings, *views))
    assert Counter(t["kind"] for r in drawings for t in r["dimensions"]) == {
        "width": 63,
        "span": 8,
        "height": 1,
        "clearance": 5,
    }
    assert Counter(t["kind"] for r in views for t in r["dimensions"]) == {
        "width": 95,
        "clearance": 2,
    }
    scope, sides, _ = report.STUDIES["opening-trial"]
    assert sides == ("microfilm", "overprints", "openings")
    for side in sides:
        assert report.groups(side, scope) == {scope: {"lockarun", "lockbores", "review"}}


def test_arundel_rechecks_measurements_and_blank_control_fields():
    data = report.compute("opening-trial")
    for side in ("overprints", "openings"):
        groups = data["comparisons"][side]
        a, t = groups["arundel"], groups["consultation"]
        assert [o["dimensions"]["correct"] for o in a["observations"]] == [38, 44]
        assert a["dimension_changes"]["lost"] == 0
        assert a["pair"]["before"] == a["pair"]["after"] == 7
        assert [o["dimensions"]["correct"] for o in t["observations"]] == [22, 22]
        for key in ("drawing_id", "revision", "as_built"):
            assert t[key]["eligible"] == 0 and t[key]["spurious"] == [0, 0]
        assert data["readings"][side]["lockbores"]["pages"] == 1
        assert data["readings"][side]["lockarun"]["supported"] == 87


def test_nearby_readings_say_why_a_location_failed():
    figure = {"bbox": [10, 10, 20, 20], "kind": "width", "value_mm": "800"}
    ref = {"centre": [12, 12], "kind": "width", "value_mm": "800"}
    explain = report.c.nearby_reasons
    assert list(explain([figure], [ref])) == ["same_kind"]
    assert list(explain([figure], [ref, ref])) == ["ambiguous", "ambiguous"]
    assert list(explain([figure, figure], [ref])) == ["ambiguous"]
    assert list(explain([], [ref])) == ["missing"]
    assert list(explain([dict(figure, kind="unassigned")], [ref])) == ["needs_label"]
    assert list(explain([dict(figure, kind="height")], [ref])) == ["different_kind"]
    assert list(explain([dict(figure, value_mm="80")], [ref])) == ["wrong_value"]


def test_full_replay_retains_partial_responses_and_lost_stamp_locations():
    result = report.compute("benchmark-sections")
    assert [side["inputs"] for side in result["all"]["calls"]] == [5693, 5693]
    assert [side["time_limited"] for side in result["all"]["calls"]] == [39, 457]
    assert [side["affected_inputs"] for side in result["all"]["calls"]] == [0, 0]
    original = result["direct_originals"]
    assert (original["sheets"], original["targets"]) == (961, 1631)
    assert [item["dimensions"]["correct"] for item in original["observations"]] == [1005, 1258]
    assert (original["stamps_gained"], original["stamps_lost"]) == (3, 5)
    assert result["coquet"]["stamps_gained"] == 3
    assert result["coquet"]["stamps_lost"] == 0
    assert result["legacy"]["sheets"] == 202
    assert result["readings"]["sections"]["summary"]["original"]["unclear"] == 1
    assert set(result["changed_queries"]) == {"stoke-deck"}


def test_intermediate_span_run_records_the_failed_mismatch_check():
    result = report.compute("benchmark")
    earlier, later = result["all"]["calls"]
    assert earlier["inputs"] == later["inputs"] == 5693
    assert (later["extraction_stops"], later["assurance_stops"]) == (0, 1)
    assert (earlier["time_limited"], later["time_limited"]) == (39, 401)
    assert result["by_input"]["original"]["stops"] == {"neither": 1964, "new_stop": 1}
    original = result["direct_originals"]
    assert [r["dimensions"]["correct"] for r in original["observations"]] == [1005, 1295]
    assert original["pair"]["after"] == 508 and original["pair"]["lost"] == 17
    assert (original["stamps_gained"], original["stamps_lost"]) == (3, 5)
    assert result["coquet"]["stamps_gained"] == 3
    assert result["readings"]["spans"]["summary"]["original"]["unclear"] == 1


def test_regional_units_are_separate_from_highway_results():
    result = report.compute("regional")
    report_data = result["comparisons"]["overprints"]["regional"]
    assert (report_data["sheets"], report_data["targets"]) == (24, 146)
    assert [v["dimensions"]["correct"] for v in report_data["observations"]] == [33, 37]
    assert report_data["by_file"]["lockregional/civil10"]["correct"] == [0, 0]
    assert result["readings"]["overprints"]["lockregional"]["off_panel"] == 9
    for checks in result["exclusions"].values():
        assert checks == {"unit_conflict": {"positions": 6, "flagged": []}}
    point = {"centre": [4, 3], "reason": "unit_conflict"}
    dummy = {"page": {"readings": [{"bbox": [1, 1, 10, 9]}]}}
    assert report.exclusion_checks(dummy, {"page": {"exclusions": [point]}}) == {
        "unit_conflict": {"positions": 1, "flagged": [["page", 0]]}
    }


def test_further_panels_keep_the_shared_number_and_the_interrupted_sheet():
    comparison = report.compute("further")
    groups = comparison["comparisons"]["overprints"]
    assert sum(g["sheets"] for g in groups.values()) == 28
    assert sum(g["targets"] for g in groups.values()) == 121
    assert groups["land"]["pair"]["after"] == 10
    assert groups["other"]["pair"]["after"] == 5
    assert groups["other"]["strata"]["converted"]["pair"]["after"] == 2
    assert groups["other"]["observations"][1]["dimensions"] == {"correct": 6}
    m25, m5 = groups["m25"], groups["m5"]
    assert m25["pair"]["before"] == m25["pair"]["after"] == 8
    assert m25["observations"][1]["unique_nearby"] == {
        "same_kind": 33,
        "needs_label": 5,
        "missing": 22,
    }
    assert m25["observations"][1]["by_kind"]["clearance"] == {"unresolved": 10}
    assert [q["dimensions"]["correct"] for q in m25["observations"]] == [22, 33]
    assert [q["dimensions"]["correct"] for q in m5["observations"]] == [6, 18]
    assert [q["affected_inputs"] for q in m5["calls"]] == [1, 1]
    assert m5["drawing_id"]["wrong"] == [1, 1]
    assert m5["drawing_id"]["eligible"] == 4
    assert m5["revision"]["after"] == 4
    for side, n in zip(report.OVERPRINT_PAIR, (58, 76), strict=True):
        reviews = comparison["readings"][side]
        assert sum(q["supported"] for q in reviews.values()) == n
        assert sum(q["off_panel"] for q in reviews.values()) == 14
        assert not any(q["exceptions"] for q in reviews.values())


def test_new_highway_and_rail_results_keep_regressions_and_misses():
    result = report.compute("source-trial")
    groups = result["comparisons"]["overprints"]
    roads = groups["highways"]
    assert roads["sheets"] == 21 and roads["targets"] == 5
    assert [roads["pair"][k] for k in ("before", "after", "lost")] == [8, 16, 0]
    assert roads["revision"]["after"] == 20
    assert [o["dimensions"].get("correct", 0) for o in roads["observations"]] == [0, 5]
    assert all(not c["affected_inputs"] for c in roads["calls"])
    rail = groups["rail"]
    assert rail["drawing_id"]["lost"] == 2
    assert [o["dimensions"].get("correct", 0) for o in rail["observations"]] == [4, 0]
    assert rail["calls"][1]["time_limited"] == 2
    assert rail["as_built"]["spurious"] == [0, 0]
    for checks in result["exclusions"].values():
        assert checks == {
            "compound": {"positions": 3, "flagged": []},
            "no_unit": {"positions": 19, "flagged": []},
        }


def test_first_release_drawings_and_controls_stay_distinct():
    groups = report.compute("prospective")["comparisons"]["overprints"]
    road = groups["highways"]
    assert (road["sheets"], road["target_pages"], road["targets"]) == (92, 10, 13)
    assert [road["pair"][k] for k in ("before", "after", "lost")] == [80, 84, 0]
    # A wrong revision can sit beside a blank number. Distinguish wrong
    # fields from wrong pairs where both cells were filled.
    assert road["revision"]["wrong"] == [5, 6]
    assert [r["complete_pairs"] for r in road["observations"]] == [83, 90]
    assert [r["complete_wrong_pairs"] for r in road["observations"]] == [3, 6]
    pdf, converted = (road["strata"][k] for k in ("pdf", "converted"))
    assert (pdf["sheets"], pdf["revision"]["after"], pdf["pair"]["after"]) == (85, 85, 84)
    assert converted["revision"]["wrong"] == [5, 6]
    assert converted["pair"]["after"] == converted["revision"]["after"] == 0
    assert converted["sheets"] == converted["drawing_id"]["after"] == 7
    assert [c["time_limited"] for c in road["calls"]] == [0, 4]
    assert [c["challenged"] for c in road["calls"]] == [92, 92]
    assert [r["dimensions"].get("correct", 0) for r in road["observations"]] == [0, 8]
    assert road["as_built"]["eligible"] == 0
    assert road["as_built"]["spurious"] == [0, 0]
    assert groups["links"]["pair"]["after"] == 20
    assert groups["profile_titles"]["targets"] == 0
    a303 = groups["application_figures"]
    assert a303["drawing_id"]["eligible"] == 0
    assert a303["revision"]["eligible"] == 38
    assert a303["revision"]["after"] == 0
    assert a303["observations"][1]["dimensions"] == {"correct": 4, "unresolved": 8}
    a83 = groups["transport_scotland"]["observations"][1]
    assert a83["dimensions"] == {"correct": 14, "wrong": 26, "unresolved": 49}
    assert a83["unique_nearby"] == {"same_kind": 14, "needs_label": 26, "missing": 49}


def test_wording_distinguishes_record_boxes_and_unticked_options():
    study = report.compute("wording")
    stats = study["comparisons"]["overprints"]["wording"]
    assert (stats["sheets"], stats["targets"], stats["stamp_pages"]) == (5, 0, 1)
    assert [r["stamp_hits"] for r in stats["observations"]] == [1, 1]
    assert stats["as_built"]["spurious"] == [0, 0]
    assert [stats["as_built"][k] for k in ("before", "after", "eligible")] == [1, 1, 2]
    assert [r["challenged"] for r in stats["calls"]] == [5, 5]
    for data in study["readings"].values():
        rows = data["lockwording"]
        assert rows["supported"] == rows["off_panel"] == 17


@pytest.mark.parametrize(
    ("name", "parts", "inputs", "limits", "matches", "targets", "supported"),
    [
        ("retests", None, 294, [5, 18], [165, 1221], 1317, 1368),
        ("follow", None, 141, [0, 4], [36, 249], 249, 254),
        ("transfer", None, 78, [12, 1], [16, 104], 136, 129),
        ("extra", None, 72, [4, 2], [0, 385], 390, 527),
        ("unseen", ("highways", "other_status"), 107, [0, 0], [86, 174], 176, 186),
        ("heldout", ("highways", "a66_headroom"), 128, [0, 0], [134, 254], 254, 259),
    ],
)
def test_final_reader_replays_include_all_copies_and_partial_calls(
    name, parts, inputs, limits, matches, targets, supported
):
    data = report.compute(name + "-overprints")
    results = data["comparisons"]["overprints"]
    rows = [results[k] for k in parts or results.keys()]
    assert sum(r["sheets"] for r in rows) == inputs
    assert sum(r["targets"] for r in rows) == targets
    for i in (0, 1):
        assert sum(r["calls"][i]["affected_inputs"] for r in rows) == 0
        assert sum(r["calls"][i]["time_limited"] for r in rows) == limits[i]
        assert sum(r["observations"][i]["dimensions"].get("correct", 0) for r in rows) == matches[i]
    checks = data["readings"]["overprints"].values()
    assert sum(r["supported"] for r in checks) == sum(r["readings"] for r in checks) == supported
    if name == "retests":
        for mode in ("mono", "faded", "degraded"):
            group = results["coquet_" + mode]
            assert [v["stamp_hits"] for v in group["observations"]] == [1, 18]
            assert group["drawing_id"]["after"] == 18
            assert group["observations"][1]["dimensions"]["correct"] == (
                1 if mode == "degraded" else 2
            )
        assert results["next_100"]["dimension_changes"]["lost"] == 3
    elif name == "transfer":
        assert results["schemes"]["observations"][1]["dimensions"]["wrong"] == 4
        assert results["other_uk"]["observations"][1]["dimensions"]["ambiguous"] == 2
    elif name == "heldout":
        assert results["highways"]["pair"]["lost"] == 2


def test_log_link_failure_without_relaxing_the_owner_decision():
    expected = report.p.receipt("width-scan", report.p.FINAL)
    changed = deepcopy(expected)
    test = changed["tests"]["original_as_issued"]
    test["queries"].append("survey_link")
    with pytest.raises(ValueError):
        report.u.width_warnings(changed, expected, record_link_failure=True)
    test["queries"].append("evidence_mismatch")
    with pytest.raises(ValueError):
        report.u.width_warnings(changed, expected)
    assert report.u.width_warnings(changed, expected, record_link_failure=True) == {
        "evidence_mismatch": 1,
        "survey_link": 1,
    }
    for field, value in [("register_updated", True), ("decision", "owner_review"), ("delta_mm", 0)]:
        bad = deepcopy(changed)
        bad["tests"]["original_as_issued"][field] = value
        with pytest.raises(ValueError):
            report.u.width_warnings(bad, expected, record_link_failure=True)
    test["queries"].remove("measurement_unresolved")
    with pytest.raises(ValueError):
        report.u.width_warnings(changed, expected, record_link_failure=True)


def test_fresh_widths_and_title_revisions_before_further_tuning():
    results = report.compute("heldout")
    groups = results["comparisons"]["carriageways"]
    main = groups["highways"]
    assert (main["sheets"], main["target_pages"], main["targets"]) == (116, 14, 247)
    assert [o["dimensions"] for o in main["observations"]] == [
        {"correct": 134, "unresolved": 113},
        {"correct": 193, "unresolved": 54},
    ]
    assert main["dimension_changes"]["gained"] == 59
    assert main["dimension_changes"]["lost"] == 0
    assert main["pair"]["after"] == 101
    assert main["pair"]["lost"] == 2
    assert main["drawing_id"]["lost"] == 6
    assert main["as_built"]["eligible"] == 0
    assert main["as_built"]["spurious"] == [0, 0]
    assert groups["a66_headroom"]["sheets"] == 12
    assert groups["a66_headroom"]["observations"][1]["dimensions"] == {
        "correct": 6,
        "unresolved": 1,
    }
    assert groups["a66_headroom"]["drawing_id"]["lost"] == 3
    assert results["readings"]["carriageways"]["lockthames"]["off_panel"] == 5


def test_initial_highway_evaluation_stays_separate_from_retests():
    results = report.compute("unseen")
    panels = results["comparisons"]["corridors"]
    highways = panels["highways"]
    assert (highways["sheets"], highways["targets"]) == (102, 176)
    assert [v["dimensions"] for v in highways["observations"]] == [
        {"correct": 86, "unresolved": 90},
        {"correct": 128, "unresolved": 48},
    ]
    assert highways["drawing_id"]["lost"] == 3
    assert highways["pair"]["after"] == 38
    assert highways["as_built"]["eligible"] == 0
    assert panels["other_status"]["as_built"]["eligible"] == 3
    for checks in results["exclusions"].values():
        assert checks == {
            "compound": {"positions": 6, "flagged": []},
            "invisible": {"positions": 1, "flagged": []},
        }


def test_rebuild_first_pass():
    data = report.trials()
    assert data["first_77"]["targets"] == 592
    assert data["development_77"]["drawing_id"]["after"] == 77
    assert data["next_100"]["drawing_id"]["lost"] == 7
    assert data["next_100"]["dimension_changes"]["lost"] == 7
    assert data["next_100"]["dimension_changes"]["gained"] == 12
    assert data["controls"]["shared"]["targets"] == 315
    assert data["controls"]["ferry"]["as_built"]["eligible"] == 26
    assert data["controls"]["railway"]["as_built"]["spurious"] == [0, 0]
    for mode in report.sheets.COQUET:
        assert [o["stamp_hits"] for o in data["controls"][mode]["observations"]] == [1, 18]


def test_reject_extra_members(tmp_path, monkeypatch):
    path = tmp_path / "one.json.gz"
    value = {"group": {"size": 3}}
    digest = report.pack(path, value)
    assert report.unpack(path, digest, {"group"}) == value
    for pin, members in [(digest, {"../group"}), ("0" * 64, {"group"})]:
        with pytest.raises(ValueError):
            report.unpack(path, pin, members)
    path.write_bytes(path.read_bytes() + gzip.compress(b""))
    with pytest.raises(ValueError):
        report.unpack(path, report.digest(path.read_bytes()), {"group"})
    path.write_bytes(gzip.compress(report.c.compact(value)))
    monkeypatch.setattr(report, "MAX_JSON", 3)
    with pytest.raises(ValueError):
        report.unpack(path, report.digest(path.read_bytes()), {"group"})


def test_different_reader_or_missing_sheet():
    report.sheets.check_selection()
    case = "field"
    side = "sections"
    path = report.STUDY / f"trials-{side}.json.gz"
    data = json.loads(gzip.decompress(path.read_bytes()))[case]
    with pytest.raises(ValueError):
        report.panel(data, case, "microfilm")
    rows = report.panel(data, case, side)
    del rows[next(iter(rows))]
    with pytest.raises(ValueError):
        report.panel(data, case, side)


def test_flag_changed_summary_and_missing_visual_check():
    case = "approach"
    side = "sections"
    path = report.STUDY / f"trials-{side}.json.gz"
    data = json.loads(gzip.decompress(path.read_bytes()))
    rows = report.panel(data[case], case, side)
    review = data["review"][case]
    with pytest.raises(ValueError):
        report.reviewed({case: rows}, {})
    assert report.reviewed({case: rows}, {case: review})[case]["exceptions"] == {"unit": 1}
    key = next(iter(review["pages"]))
    rows[key]["readings"][0]["value_mm"] = "1"
    with pytest.raises(ValueError):
        report.reviewed({case: rows}, {case: review})
    data[case]["sets"][case]["summary"]["returned"] = 0
    with pytest.raises(ValueError):
        report.panel(data[case], case, side)
