"""Test the results page without a browser, original drawings or OCR."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import scan_results as view


@pytest.mark.parametrize(
    "url",
    [
        "file:///drawing.pdf",
        "http://docs.planning.org.uk/page.pdf",
        "https://invalid.example/page",
        "https://docs.planning.org.uk/page#part",
        "https://docs.planning.org.uk/page\n",
        "https://docs.planning.org.uk@invalid.example/page",
    ],
)
def test_report_links_accept_only_known_public_sources(url):
    with pytest.raises(ValueError, match="public source"):
        view.source_link(url, 1)


def test_results_escape_markup_and_contain_no_source_pixels():
    rows = view.collect("supplement", originals_only=True)
    assert len(rows) == 122
    assert sum(s["highways"] for s in rows) == 36
    assert sum(s["positive"] for s in rows) == 22
    assert sum(s["stamp"] for s in rows) == 3
    assert sum(len(s["targets"]) for s in rows) == 101
    assert sum(len(s["runs"]["original"]["figures"]) for s in rows) == 31
    rows[0]["note"] = "</script><img src=bad>"
    html = view.render({"supplement": rows})
    assert html.count("</script>") == 2
    assert "<img" not in html and "preview_png" not in html and "innerHTML" not in html
    encoded = html.split('id="data">')[1].split("</script>")[0]
    assert json.loads(encoded) == {"supplement": rows}


@pytest.mark.skipif(not shutil.which("node"), reason="Optional JavaScript runtime")
def test_public_results_filters_and_sheet_details(tmp_path):
    node = shutil.which("node")
    check = Path(__file__).parent / "frontend" / "scan-results.cjs"
    data = {key: view.collect(key) for key in view.GROUPS}
    for group, rows in data.items():
        assert all(set(row["runs"]) == {"original", *view.scan.RENDERS} for row in rows)
        assert (
            len(rows)
            == {"supplement": 122, "highways": 16, "transfer": 32, "stamps": 42, "structures": 32}[
                group
            ]
        )
    output = tmp_path / "comparison.html"
    output.write_text(view.render(data), encoding="utf-8")
    subprocess.run([node, str(check), str(output)], check=True, timeout=25)


def test_first_test_viewer_checks_each_round_and_publisher_link(tmp_path):
    from scripts import bridge_sheet_results as page

    document = page.render(first=True)
    assert document.count("</script>") == 2
    assert "<img" not in document and "preview_png" not in document and "innerHTML" not in document
    assert "bridge-sheet-protocol.md" in document
    data = json.loads(document.split('id="data">')[1].split("</script>")[0])
    assert len(data["prospective"]) == 92
    assert len(data["newhighways"]) == 21
    assert all(s["originalCheck"]["fresh"] and s["highways"] for s in data["newhighways"])
    assert not any(
        s["highways"] for k in ("portishead", "chelt", "nounits", "inshes") for s in data[k]
    )
    assert len(data["portishead"]) == 6
    for row in data["prospective"]:
        extra = row["originalCheck"]
        assert len(extra["targets"]) == len(row["targets"])
        assert not extra["fresh"]
        assert not any(key in str(extra) for key in ("sha256", "reader_commit"))
        assert all(len(v) == 4 for v in extra["cells"].values())
    assert (
        sum(
            row["originalCheck"]["title"]["revision"] == "correct"
            for row in data["prospective"]
            if row["converted"]
        )
        == 7
    )
    assert all("originalCheck" not in row for row in data["roads"])
    assert len(data["links"]) == 21
    assert len(data["regional"]) == 24
    assert len(data["grove"]) == 8 and all(x["highways"] for x in data["grove"])
    assert len(data["piffs"]) == 5 and not any(x["highways"] for x in data["piffs"])
    assert "001805" in data["piffs"][-2]["note"]
    assert "001806" in data["piffs"][-1]["note"]
    assert len(data["land"]) == 10 and not any(x["targets"] for x in data["land"])
    assert sum(x["converted"] for x in data["arrange"]) == 2
    assert "coquet" not in data
    for _, _, initial, groups in page.ROUNDS:
        for key, _, cases, _ in groups:
            version = page.short_version("sheets" if key == "early" else initial)
            expected = {
                f"{file}@{number}": f"{source['url']}#page={number}"
                for case in cases
                for file, source in page.sheets.manifest(case)["files"].items()
                for number in source["pages"]
            }
            assert len(data[key]) == len(expected)
            assert {row["key"]: row["url"] for row in data[key]} == expected
            assert all(
                row["basis"].startswith("First test") and version in row["basis"]
                for row in data[key]
            )
    node = shutil.which("node")
    if node:
        output = tmp_path / "first.html"
        output.write_text(document, encoding="utf-8")
        check = Path(__file__).parent / "frontend" / "scan-results.cjs"
        subprocess.run([node, str(check), str(output)], check=True, timeout=60)


def test_bridge_report_reconstructs_original_and_serial_results(tmp_path):
    from scripts import bridge_results as bridges

    document = bridges.render()
    assert document.count("</script>") == 2
    assert "<img" not in document and "preview_png" not in document and "innerHTML" not in document
    data = json.loads(document.split('id="data">')[1].split("</script>")[0])
    assert set(data) == {"final", "previous", "earlier", "archive"}
    current = data["final"]["data"]
    # New sheets and individual repeats must take reviewers to the *source*
    # PDF page, including the cover, even though the working PDF has one page.
    labels = json.loads(
        (Path(__file__).parents[1] / "docs/validation/bridge-film-2026-12-28.json").read_bytes()
    )
    expected = {
        f"{key}@{page}": f"{source['url']}#page={page}"
        for key, source in labels["files"].items()
        for page in source["pages"]
    }
    assert len(expected) == 106
    for prefix in ("", "serial_"):
        sheets = current[prefix + "film28"] + current[prefix + "film_us"]
        assert {row["key"]: row["url"] for row in sheets} == expected
        assert all(sheet["url"].endswith(f"#page={sheet['page']}") for sheet in sheets)
    for key, count in [
        ("structures", 32),
        ("highways", 16),
        ("lines", 24),
        ("trial27", 46),
        ("film28", 74),
        ("film_us", 32),
    ]:
        serial = current["serial_" + key]
        assert len(current[key]) == len(serial) == count
        assert [r["key"] for r in serial] == [r["key"] for r in current[key]]
        assert all(set(r["runs"]) == {"original"} for r in serial)
        assert all(
            r["runs"]["original"]["exceptions"] is not None
            for r in serial
            if r["runs"]["original"]["figures"]
        )
    node = shutil.which("node")
    if node:
        output = tmp_path / "bridges.html"
        output.write_text(document, encoding="utf-8")
        check = Path(__file__).parent / "frontend" / "scan-results.cjs"
        subprocess.run([node, str(check), str(output)], check=True, timeout=60)
