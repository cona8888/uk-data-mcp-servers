"""No automatic recovery claims based on substituted retries or different sheets."""

import hashlib
from copy import deepcopy

import pytest

from scripts import compare_bridge_interruptions as interruptions
from scripts import compare_bridge_serial as serial

u, c = serial.u, serial.c


def test_interrupted_development_diagnostic_logged_grades_match_the_full_repeat():
    path = c.EVIDENCE / "bridge-diagnostic-interruption-2026-12-29.json"
    assert hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == (
        "89e7d130fee68a4355918a85e0b43138370ca36c287777989fb7618426a14ddf"
    )
    log = c.read(path)
    run = c.read(c.EVIDENCE / serial.full.OUTPUT)["control"]["stops"]
    assert log["reader_sha256"] == run["reader_sha256"]
    assert not log["changed_grades"]
    assert sum(map(len, run["sets"].values())) == 88
    assert sum(map(len, log["interrupted"].values())) == 42
    for case, scores in log["interrupted"].items():
        for key, grade in scores.items():
            assert grade == run["sets"][case][key]["score"]


def test_host_log_scores_are_separate_from_stop_counts():
    report = interruptions.host()
    assert sum(v["panels"] for v in report.values()) == 15
    assert sum(v["logged"] for v in report.values()) == 671
    assert sum(v["planned"] for v in report.values()) == 1211
    assert sum(v["changed"] for v in report.values()) == 84
    latest = report["microfilm"]
    assert latest["logged"] == 570 and latest["changed"] == 71
    start, end = latest["grades"]["pair"]
    assert sum(start.values()) == sum(end.values()) == 388
    assert start["correct"] == 59 and end["correct"] == 72
    assert start["wrong"] == 4 and end["wrong"] == 5


def test_host_log_cannot_substitute_a_different_grade_or_omit_a_change():
    record = c.read(c.EVIDENCE / interruptions.HOST_FILE)["panels"]["21-verify_mono"]
    rows = {k: {"score": deepcopy(v)} for k, v in record["completed_scores"].items()}
    for i in range(record["input_count"] - len(rows)):
        rows[str(i)] = {}
    panels = {"release": {"verify_mono": ({}, rows)}}
    result = interruptions.logged_scores({"sample": record}, panels)
    assert result["release"]["changed"] == 9
    key = next(iter(record["changes"]))
    rows[key]["score"] = record["interrupted_scores"][key]
    with pytest.raises(ValueError, match="Changed completed"):
        interruptions.logged_scores({"sample": record}, panels)
    rows[key]["score"] = record["completed_scores"][key]
    record["changes"].pop(key)
    with pytest.raises(ValueError, match="Changed host differences"):
        interruptions.logged_scores({"sample": record}, panels)


def test_repeats_include_stops_on_either_side_without_repeating_older_panels():
    group = u.p.receipt("scan-structures", u.p.FINAL)["sets"]["structures"]["rows"]
    a = {
        name: {**row, "status": "partial", "queries": ["document_mismatch"]}
        for name, row in group.items()
    }
    b = deepcopy(a)
    x, y, z = list(a)[:3]
    a[x]["queries"] = []
    b[y]["status"] = "stopped"
    a[z]["status"] = "stopped"
    b[z]["queries"] = []
    pairs = {k: (a, b) for k in ("example", "structures", "film28", "trial27")}
    selection = interruptions.selection(pairs, {"example": {z: {}}})
    assert selection.keys() == {"example"}
    for side in selection["example"]:
        assert side.keys() == {x, y}
        assert side[x]["sha256"] == a[x]["sha256"]
    assert not interruptions.failed(
        {"status": "partial", "queries": ["document_mismatch"], "issues": ["ocr_time_limit"]}
    )
    b[y]["sha256"] = "1" * 64
    with pytest.raises(ValueError, match="Different page bytes"):
        interruptions.selection(pairs, {})


def test_diagnostic_excludes_extra_runs_and_incompatible_reviews():
    assert serial.extra_cases() == {
        "structures-before",
        "highways-before",
        "trial27-before",
        "trial27-historical",
        "trial27-microfilm",
        "film28-before",
        "film28-microfilm",
    }
    with pytest.raises(ValueError, match="serial readers"):
        serial.comparison("trial27", {}, {}, {})
    with pytest.raises(ValueError, match="Missing diagnostics"):
        interruptions.matrix({}, {"microfilm": {}})
    with pytest.raises(ValueError, match="Changed interrupted cases"):
        interruptions.matrix({}, {"before": {"trial27": {}}, "microfilm": {}})


def test_replayed_interruptions_still_count_both_calls(capsys):
    result = interruptions.compute()
    totals = result["all_inputs"]
    for key, expected in [
        ("inputs", [5693, 5693]),
        ("affected_inputs", [250, 1]),
        ("time_limited", [0, 749]),
        ("extraction_stops", [225, 1]),
        ("assurance_stops", [237, 1]),
    ]:
        assert [x[key] for x in totals["calls"]] == expected
    assert totals["paired"]["new_stop"] == 1 and totals["paired"]["recovered"] == 250
    repeats = result["interrupted"]["all"]["serial"]["calls"]
    assert [(v["inputs"], v["affected_inputs"]) for v in repeats] == [(251, 2), (251, 0)]
    interruptions.print_summary(result)
    rendered = " ".join(capsys.readouterr().out.split())
    assert "5,693 250 / 1 0 / 749" in rendered
    assert "one at a time 251 2 / 0 0 / 0" in rendered
    initial, serial_run = result["first"], result["serial"]
    for index in range(2):
        assert initial["calls"][index]["inputs"] == serial_run["calls"][index]["inputs"] > 0
        for stage in (initial, serial_run):
            values = stage["calls"][index]
            assert values["affected_inputs"] == len(stage["stopped"][index])
            assert values["assurance_stops"] + values["challenged"] == values["inputs"]
    assert initial["paired"].get("neither", 0) == 0
    assert set(initial["stopped"][0]) | set(initial["stopped"][1])
    joined = result["interrupted"]
    for name, part in joined.items():
        n = sum(part["sources"].values())
        assert n == len(set().union(*part["first"]["stopped"]))
        for phase in ("first", "serial"):
            assert all(count["inputs"] == n for count in part[phase]["calls"])
            assert (
                sum(
                    part[phase]["paired"].get(key, 0)
                    for key in ("both", "neither", "recovered", "new_stop")
                )
                == n
            )
        if name == "all":
            assert part["sources"]["additional"] == initial["calls"][0]["inputs"]


def test_shared_interruption_is_counted_once_and_retries_keep_the_same_page():
    rows = u.p.receipt("scan-structures", u.p.FINAL)["sets"]["structures"]["rows"]
    name, row = next(iter(rows.items()))
    passed = {**row, "status": "partial", "queries": ["document_mismatch"]}
    stopped = {**row, "status": "stopped", "queries": []}
    first = {"structures": ({name: stopped}, {name: passed})}
    early = {"structures": {name: stopped}}
    later = {"structures": {name: passed}}
    # The other panel gives a different outcome, so it would change the result if used.
    other = {"structures": {"before": {name: passed}, "microfilm": {name: stopped}}}
    counts = interruptions.matched_repeats(first, early, early, later, other, {})
    assert counts["published"]["sources"] == {"earlier": 1, "drawing": 0, "additional": 0}
    assert counts["all"]["serial"]["stopped"] == [["structures/" + name], []]
    assert counts["extension"]["serial"]["stopped"] == [[], []]
    later["structures"][name] = {**passed, "sha256": "f" * 64}
    with pytest.raises(ValueError, match="Different page bytes"):
        interruptions.matched_repeats(first, early, early, later, other, {})
