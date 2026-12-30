"""Recheck source-only suggestions without opening provider files."""

import pytest

from scripts import check_source_titles as source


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
