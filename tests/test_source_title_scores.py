"""Recheck source-only suggestions without opening provider files."""

from collections import Counter

import pytest

from scripts import check_source_titles as source


def test_paired_titles_preserve_every_prior_value_and_the_raw_key(tmp_path):
    records = source.paired_records()
    for k, complete, missing in (("grid", 73, 192), ("revised", 83, 182)):
        q = sum(map(Counter, records[k]["summary"].values()), Counter())
        assert (q["pages"], q["pair_correct"], q["pair_incomplete"]) == (322, complete, missing)
        assert q["pair_wrong"] == q["drawing_id_wrong"] == 2
        assert not q["revision_wrong"] and not q["stopped"]
        assert q["drawing_id_blank"] == 48 and q["revision_blank"] == 16
    (tmp_path / "paired-titles.json").write_bytes(b"{}\n")
    with pytest.raises(ValueError, match="Changed paired title evidence"):
        source.paired_records(source=tmp_path)


def test_grid_replay_checks_every_sheet_and_keeps_the_two_footer_disagreements(tmp_path):
    records = source.grid_records()
    counts = sum((Counter(d) for x in records.values() for d in x["summary"].values()), Counter())
    assert (counts["pages"], counts["check_original"], counts["stopped"]) == (272, 113, 0)
    assert (counts["pair_correct"], counts["pair_wrong"], counts["pair_incomplete"]) == (53, 2, 170)
    assert counts["drawing_id_correct"] == 53 and counts["revision_correct"] == 113
    assert not counts["revision_wrong"]
    assert counts["component_cells"] == 14
    path = source.study.STUDY / "grid-titles.json"
    (tmp_path / path.name).write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="Changed grid retest"):
        source.grid_records(source=tmp_path)


def test_title_display_verifies_saved_locations_as_well_as_scores(tmp_path):
    name = "source-titles-updated"
    receipt = source.checked_record(name)
    assert set(receipt["sets"]) == set(source.CASES)
    path = source.study.STUDY / (name + ".json")
    changed = path.read_bytes().replace(b"974", b"973")
    assert changed != path.read_bytes()
    (tmp_path / path.name).write_bytes(changed)
    with pytest.raises(ValueError, match="Changed title receipt"):
        source.checked_record(name, source=tmp_path)


def test_first_source_pass_on_further_drawings_keeps_the_abstentions():
    record = source.study.read(source.study.STUDY / "source-titles-further.json")
    stats = source.verify(record, cases=source.sheets.CROSS_CHECK)
    assert stats == record["summary"]
    assert sum(v["pages"] for v in stats.values()) == 28
    assert sum(v.get("no_clear_cells", 0) for v in stats.values()) == 27
    assert stats["lockarrange_pdf"]["uncertain_text"] == 1
    assert stats["lockpiffs_pdf"]["drawing_id_blank"] == 1
    assert stats["lockarrange_oversize"]["pair_incomplete"] == 2
    assert all(not v.get("check_original") for v in stats.values())
    with pytest.raises(ValueError, match="Wrong trial"):
        source.verify(record)


def test_footer_review_only_changes_two_individual_reference_numbers(tmp_path):
    rows = source.m5_review()
    assert {k: v["printed_suffix"] for k, v in rows.items()} == {
        "TR010063-001118@19": "001805",
        "TR010063-001118@20": "001806",
    }
    (tmp_path / "m5-footer-check.json").write_text("{}")
    with pytest.raises(ValueError, match="Changed M5 corrections"):
        source.m5_review(tmp_path)
    record = source.study.read(source.study.STUDY / "source-titles-further.json")
    assert source.verify(record, cases=source.sheets.CROSS_CHECK, review=True) == record["summary"]


def test_footer_position_and_source_tag_are_required_together():
    ref = {"drawing_id_sha256": source.sha(b"ABC-123"), "revision_sha256": None}
    field = {"bbox": [128, 978, 205, 983], "sha256": ref["drawing_id_sha256"]}
    row = {"fields": {"drawing_id": field}, "outcome": "check_original"}
    with pytest.raises(ValueError, match="located title"):
        source.classify(row, ref, updated=True)
    field["source"] = "projectwise_footer"
    assert source.classify(row, ref, updated=True)["drawing_id"] == "correct"
    with pytest.raises(ValueError, match="located title"):
        source.classify(row, ref)
    field["bbox"][1] = 907
    with pytest.raises(ValueError, match="located title"):
        source.classify(row, ref, updated=True)
    field["source"] = "unknown"
    field["bbox"] = [810, 934, 912, 945]
    with pytest.raises(ValueError, match="located title"):
        source.classify(row, ref, updated=True)


def test_updated_retest_matches_every_saved_field_and_abstention_on_the_earlier_182():
    record = source.study.read(source.study.STUDY / "source-titles-updated.json")
    assert record["summary"] == source.verify(record, updated=True)
    assert record["sets"] == source.study.read(source.SAVED)["sets"]
    with pytest.raises(ValueError, match="Wrong trial"):
        source.verify(record)
    del record["reader"]["uk_data_mcp._archive_worker"]
    with pytest.raises(ValueError, match="Wrong trial"):
        source.verify(record, updated=True)


def test_updated_source_suggestions_preserve_locked_and_separately_reviewed_grades():
    record = source.study.read(source.study.STUDY / "source-titles-updated-further.json")
    cases = source.sheets.CROSS_CHECK
    scores = source.verify(record, updated=True, cases=cases)
    assert record["summary"] == scores
    assert sum(v["revision_correct"] for v in scores.values()) == 28
    assert sum(v.get("pair_correct", 0) for v in scores.values()) == 17
    assert scores["lockgrove_pdf"]["drawing_id_unresolved"] == 8
    assert scores["lockarrange_pdf"]["component_cells"] == 1
    assert scores["lockpiffs_pdf"]["pair_wrong"] == 2
    assert scores["lockpiffs_pdf"]["projectwise_footer"] == 4
    check = source.verify(record, updated=True, cases=cases, review=True)
    assert check.pop("lockpiffs_pdf") == {
        "pages": 5,
        "check_original": 5,
        "revision_correct": 5,
        "drawing_id_correct": 4,
        "drawing_id_blank": 1,
        "pair_correct": 4,
        "projectwise_footer": 4,
    }
    assert check == {k: v for k, v in scores.items() if k != "lockpiffs_pdf"}
    assert record["summary"] == source.verify(record, updated=True, cases=cases)


@pytest.mark.parametrize("earlier", [True, False])
def test_source_check_remains_separate_and_all_pages_counted(earlier):
    record = source.study.read(source.FIRST if earlier else source.SAVED)
    stats = source.verify(record, earlier=earlier)
    assert stats == record["summary"]
    assert sum(v["pages"] for v in stats.values()) == 182
    assert sum(v.get("stopped", 0) for v in stats.values()) == (13 if earlier else 0)
    assert sum(v.get("check_pdf_view", 0) for v in stats.values()) == (0 if earlier else 13)
    assert stats["lockprofiles_oversize"]["pair_correct"] == 7
    assert stats["lockfigures_oversize"]["drawing_id_blank"] == 2
    assert sum(v.get("revision_correct", 0) for v in stats.values()) == (59 if earlier else 62)
    del record["sets"]["lockprofiles"]
    with pytest.raises(ValueError, match="Wrong trial"):
        source.verify(record, earlier=earlier)


def test_field_is_checked_exactly_including_prefix_and_leading_zero():
    expected = {"drawing_id_sha256": None, "revision_sha256": source.sha(b"P03")}
    row = {
        "outcome": "check_original",
        "fields": {"revision": {"sha256": source.sha(b"03"), "bbox": [900, 870, 912, 876]}},
    }
    assert source.classify(row, expected) == {"drawing_id": "blank", "revision": "wrong"}
    row["fields"]["drawing_id"] = row["fields"]["revision"].copy()
    row["fields"]["revision"]["sha256"] = expected["revision_sha256"]
    assert source.classify(row, expected) == {"drawing_id": "spurious", "revision": "correct"}
    expected["drawing_id_sha256"] = source.sha(b"1234")
    assert source.classify(row, expected)["pair"] == "wrong"
    del row["fields"]["drawing_id"]
    assert source.classify(row, expected)["pair"] == "incomplete"
    row["fields"]["revision"]["bbox"][-1] = 1001
    with pytest.raises(ValueError, match="located title"):
        source.classify(row, expected)
