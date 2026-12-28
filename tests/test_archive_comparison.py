"""Archive checks never replace ordinary runs or spend a dimension point twice."""

import hashlib
import json
from pathlib import Path

import pytest

from scripts import compare_archive_marks as archive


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
    for module, sha in files.items():
        path = Path(__file__).resolve().parents[1] / "src" / (module.replace(".", "/") + ".py")
        assert sha == hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    for text in ("source_text", "preview_png", "pdf_base64"):
        assert text not in json.dumps(data)
    refs = [archive.targets(k) for k in archive.GROUPS]
    assert len({v["render_sha256"] for group in refs for v in group.values()}) == 49
    assert not any("cairn30@244" in group for group in refs)
    assert len({v["sheet_sha256"] for group in refs for v in group.values()}) == 49
    with pytest.raises(ValueError):
        archive.insets.manifest(True, True)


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
