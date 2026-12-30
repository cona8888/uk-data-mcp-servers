"""End-to-end check of the short local MCP example on the fictional source sheet."""

import csv
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from examples import read_drawing

SCRIPT = Path(read_drawing.__file__)


def test_title_text_requires_a_source_page_and_never_writes_exports(monkeypatch, tmp_path, capsys):
    from test_title_block import sheet

    def reject(*_):
        pytest.fail("no OCR or handback tool needed")

    monkeypatch.setattr(read_drawing, "extract", reject)
    source = tmp_path / "local.pdf"
    source.write_bytes(sheet("ABC-1234"))
    args = ["read_drawing.py", str(source), "--title-text"]
    csv_path = tmp_path / "figures.csv"
    for extra in (
        [],
        ["--source-page", "1", "--csv", str(csv_path)],
        ["--source-page", "1", "--bridge"],
        ["--pages", "1", "--out", str(tmp_path / "batch")],
    ):
        monkeypatch.setattr(sys, "argv", [*args, *extra])
        with pytest.raises(SystemExit, match="2"):
            read_drawing.main()
    monkeypatch.setattr(sys, "argv", [*args, "--source-page", "1"])
    read_drawing.main()
    output = capsys.readouterr().out
    assert "ABC-1234" in output and "C03" in output and "Check the number" in output
    assert hashlib.sha256(source.read_bytes()).hexdigest() in output
    assert not csv_path.exists()


def test_page_list_saves_failure_and_keeps_processing(tmp_path):
    pdf, folder = tmp_path / "source.pdf", tmp_path / "checks"
    pdf.write_bytes(read_drawing.source(None, "layout"))
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    cmd = [sys.executable, str(SCRIPT), str(pdf), "--pages", "2", "1", "--out", str(folder)]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    assert result.returncode == 1 and "2 requested, 1 stopped" in result.stdout
    assert json.loads((folder / "plan.json").read_bytes())["requested_pages"] == [2, 1]
    bad = json.loads((folder / "page-002.json").read_bytes())
    assert bad["source_document_sha256"] == digest
    assert bad["status"] == "stopped" and bad["stage"] == "isolation"
    assert "outside" in bad["reason"] and not (folder / "page-002.csv").exists()
    ok = json.loads((folder / "page-001.json").read_bytes())
    assert ok["figures"] == 2 and ok["candidates"]["drawing_id"] == "BX-7216"
    assert ok["review_required"] and ok["source_document_sha256"] == digest
    assert ok["csv"] == "page-001.csv" and "previews" not in ok
    saved = folder / ok["csv"]
    assert ok["csv_sha256"] == hashlib.sha256(saved.read_bytes()).hexdigest()
    with saved.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    for row in rows:
        assert row["source_sha256"] == ok["sheet_sha256"]
        assert row["source_page"] == "1" and row["source_document_sha256"] == digest
    saved.write_text("keep", encoding="utf-8")
    second = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    assert second.returncode == 2 and "new output folder" in second.stderr
    assert saved.read_text(encoding="utf-8") == "keep"


@pytest.mark.asyncio
async def test_serial_reads_keep_skips_disputes_and_partial_warnings(monkeypatch, tmp_path):
    pdf, folder = tmp_path / "source.pdf", tmp_path / "checks"
    pdf.write_bytes(b"%PDF-TEST")
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    seen = []

    def isolate(data, page, checkpoint):
        assert checkpoint == digest and data == pdf.read_bytes()
        return bytes([page]), {"pages": 4, "page": page, "sha256": digest}

    async def call(sheet):
        seen.append(sheet[0])
        if sheet[0] == 1:
            raise ExceptionGroup("private", [OSError("private")])
        return {
            "status": "partial",
            "kind": "asset_drawing_extraction",
            "sha256": "0" * 64 if sheet[0] == 2 else hashlib.sha256(sheet).hexdigest(),
            "page_count": None if sheet[0] == 3 else 1,
            "parser": "reader",
            "fields": {
                "drawing_id": {"state": "candidate", "value": "TR123456/APP/2.10"},
                "revision": {"state": "conflict", "value": "P01"},
            },
            "dimensions": [],
            "stamp_hints": [],
            "previews": ["private"],
            "disputed_figures": [{"bbox": [10, 20, 25, 35]}],
            "problems": [{"problem": "ocr_time_limit", "page": 1}],
        }

    monkeypatch.setattr(read_drawing, "isolate_page", isolate)
    monkeypatch.setattr(read_drawing, "extract", call)
    assert await read_drawing.review_pages(pdf, [1, 2, 3, 4], folder) == 3
    assert seen == [1, 2, 3, 4] and not list(folder.glob("*.csv"))
    rows = [json.loads(p.read_bytes()) for p in sorted(folder.glob("page-*.json"))]
    assert "private" not in str(rows)
    assert [r["stage"] for r in rows[:3]] == ["extraction", "verification", "reading"]
    assert rows[2]["warnings"] == ["ocr_time_limit"]
    ok = rows[3]
    assert ok["status"] == "partial" and ok["figures"] == 0 and ok["disputed_figures"]
    assert ok["warnings"] == ["check_individual_number_below_frame", "ocr_time_limit"]
    assert ok["candidates"] == {"drawing_id": "TR123456/APP/2.10"}


@pytest.mark.parametrize(
    "options",
    [
        ["--out", "results"],
        ["--pages", "1"],
        ["--pages", "0", "--out", "results"],
        ["--pages", "501", "--out", "results"],
        ["--pages", "2", "2", "--out", "results"],
        ["--pages", "1", "--out", "results", "--compare"],
        ["--pages", "1", "--out", "results", "--csv", "export.csv"],
        ["--pages", "1", "--out", "results", "--rotate", "0"],
    ],
)
def test_reject_invalid_page_list_options(monkeypatch, options):
    monkeypatch.setattr(sys, "argv", ["example", "input.pdf", *options])
    monkeypatch.setattr(read_drawing, "review_pages", lambda *a: pytest.fail("unexpected read"))
    with pytest.raises(SystemExit) as status:
        read_drawing.main()
    assert status.value.code == 2


@pytest.mark.parametrize(
    "reading,warning",
    [
        ("AA100002/APP/2.10", True),
        ("tr123456 / app / 3.1/A-01", True),
        ("001/R/APP/01", False),
        ("TR123456/APPROVED/31", False),
        ("X-TR123456/APP/3", False),
        (None, False),
    ],
)
def test_warn_when_an_application_number_could_cover_more_than_one_sheet(reading, warning, capsys):
    read_drawing.check_page_number(reading)
    assert ("below the frame" in capsys.readouterr().out) is warning


@pytest.mark.parametrize(
    "identifier,issue,warning",
    [
        ("PLAN-011-P01", "P01", True),
        ("PLAN-011_P01.02", "p01.02", True),
        ("PLAN-011/AB2", " AB2 ", True),
        ("PLAN-011-P01", "P02", False),
        ("PLAN-011P01", "P01", False),
        ("A34/AB", "AB", False),
        ("PLAN-011-P01", None, False),
    ],
)
def test_warn_about_repeated_revision_without_changing_either_field(
    identifier, issue, warning, capsys
):
    read_drawing.check_page_number(identifier, issue)
    assert ("ends with the reported revision" in capsys.readouterr().out) is warning


@pytest.mark.asyncio
async def test_serial_read_preserves_both_candidates_and_marks_repeated_issue(monkeypatch):
    data = b"test"
    sha = hashlib.sha256(data).hexdigest()
    fields = {"drawing_id": "EXAMPLE-077-P01", "revision": "P01"}

    async def extract(sheet):
        return {
            "status": "ok",
            "kind": "asset_drawing_extraction",
            "sha256": sha,
            "page_count": 1,
            "parser": "test",
            "fields": {k: {"state": "candidate", "value": v} for k, v in fields.items()},
            "problems": [],
            "stamp_hints": [],
            "dimensions": [],
        }

    monkeypatch.setattr(read_drawing, "isolate_page", lambda *a, **kw: (data, {"pages": 1}))
    monkeypatch.setattr(read_drawing, "extract", extract)
    saved, csv = await read_drawing.review_page(data, 1, sha)
    assert saved["review_required"] and saved["warnings"] == ["check_revision_suffix"]
    assert saved["candidates"] == fields and csv is None


@pytest.mark.parametrize(
    "value,method,flag",
    [("02", "ocr", True), (" 2 ", "ocr", True), ("P02", "ocr", False), ("02", "layout", False)],
)
@pytest.mark.asyncio
async def test_ocr_issue_warnings_keep_raw_digits_and_do_not_guess_a_prefix(
    monkeypatch, value, method, flag, capsys
):
    data = b"test"
    sha = hashlib.sha256(data).hexdigest()
    doc = {
        "status": "partial",
        "kind": "asset_drawing_extraction",
        "sha256": sha,
        "page_count": 1,
        "parser": "test",
        "fields": {
            "revision": {
                "state": "candidate",
                "value": value,
                "occurrences": [{"method": method}],
            }
        },
        "problems": [],
        "stamp_hints": [],
        "dimensions": [],
    }

    async def extract(sheet):
        return doc

    monkeypatch.setattr(read_drawing, "isolate_page", lambda *a, **kw: (data, {"pages": 1}))
    monkeypatch.setattr(read_drawing, "extract", extract)
    saved, csv = await read_drawing.review_page(data, 1, sha)
    assert ("check_revision_prefix" in saved["warnings"]) is flag
    assert saved["review_required"] and saved["candidates"]["revision"] == value
    assert csv is None
    read_drawing.show(doc)
    text = capsys.readouterr().out
    assert ("leading letter" in text) is flag
    assert ascii(value) in text


def test_clearance_annotation_keeps_incomplete_expression_visible(capsys):
    read_drawing.show(
        {
            "status": "partial",
            "sha256": "a" * 64,
            "fields": {},
            "stamp_hints": [],
            "dimensions": [
                {
                    "kind": "clearance",
                    "label": "Base term only (check additions)",
                    "page": 1,
                    "value_mm": "5150",
                    "method": "layout",
                    "bbox": [3, 5, 7, 15],
                }
            ],
            "problems": [],
        }
    )
    assert "5150 mm base term only" in capsys.readouterr().out


def test_print_conflict_without_returning_a_dimension(capsys):
    read_drawing.show(
        {
            "status": "partial",
            "sha256": "a" * 64,
            "fields": {},
            "stamp_hints": [],
            "disputed_figures": [
                {
                    "page": 1,
                    "bbox": [100, 200, 110, 207],
                    "wide_read": "2760",
                    "isolated_read": "2750",
                }
            ],
            "dimensions": [],
            "problems": [{"problem": "check_dimension_conflict"}],
        }
    )
    out = capsys.readouterr().out
    assert "Figure withheld" in out and "2760" in out and "2750" in out
    assert "No undisputed dimensions" in out and " mm" not in out


def test_read_one_example_offline(tmp_path):
    path = tmp_path / "review" / "figures.csv"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--sample", "layout", "--csv", str(path)],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    for expected in ["BX-7216", "C03", "as-built", "1800 mm", "24000 mm", "No approval"]:
        assert expected in result.stdout
    with path.open(encoding="utf-8-sig", newline="") as src:
        rows = list(csv.DictReader(src))
    assert len(rows) == 2
    assert {(r["kind"], r["value_mm"]) for r in rows} == {("width", "1800"), ("length", "24000")}
    assert {r["status"] for r in rows} == {"verify_on_original"}
    assert {r["source_sha256"] for r in rows} == {
        hashlib.sha256(read_drawing.source(None, "layout")).hexdigest()
    }


def test_example_rejects_oversize_empty_or_missing_file(tmp_path):
    with pytest.raises(ValueError):
        read_drawing.source(tmp_path / "missing", "faded")
    path = tmp_path / "input.pdf"
    for size in [0, read_drawing.MAX_PDF + 1]:
        path.write_bytes(b"x" * size)
        with pytest.raises(ValueError, match="non-empty"):
            read_drawing.source(path, "layout")
    path.write_bytes(b"local")
    assert read_drawing.source(path, "faded") == b"local"


def test_source_page_preserves_both_references_in_review_csv(tmp_path):
    drawing = read_drawing.source(None, "layout")
    pack = PdfWriter()
    for _ in range(12):
        pack.add_blank_page(width=100, height=100)
    pack.add_page(PdfReader(io.BytesIO(drawing)).pages[0])
    pdf, path = tmp_path / "pack.pdf", tmp_path / "page-13.csv"
    pack.write(pdf)
    sheet, original = read_drawing.isolate_page(pdf.read_bytes(), 13)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(pdf), "--source-page", "13", "--csv", str(path)],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert "Working sheet 1 is source page 13 of 13" in result.stdout
    assert original["sha256"] == hashlib.sha256(pdf.read_bytes()).hexdigest()
    assert original["sha256"] in result.stdout
    with path.open(encoding="utf-8-sig", newline="") as src:
        rows = list(csv.DictReader(src))
    assert {row["value_mm"] for row in rows} == {"1800", "24000"}
    for row in rows:
        assert row["page"] == "1" and row["source_page"] == row["source_pages"] == "13"
        assert row["source_sha256"] == hashlib.sha256(sheet).hexdigest()
        assert row["source_document_sha256"] == original["sha256"]
        assert row["status"] == "verify_on_original"


def test_source_page_allows_manual_check_on_isolated_sheet(tmp_path, monkeypatch, capsys):
    pdf = tmp_path / "layout.pdf"
    pdf.write_bytes(read_drawing.source(None, "layout"))
    sheet, _ = read_drawing.isolate_page(pdf.read_bytes(), 1)

    async def inspect(data, *, selection):
        assert data == sheet
        assert selection == {"page": 1, "bbox": [94, 360, 212, 398], "rotate": 0}
        return {
            **selection,
            "kind": "drawing_region_review",
            "status": "partial",
            "sha256": hashlib.sha256(data).hexdigest(),
            "readings": [],
            "issues": [],
        }

    args = ["example", str(pdf), "--source-page", "1", "--box", "94", "360", "212", "398"]
    monkeypatch.setattr(sys, "argv", args)
    monkeypatch.setattr(read_drawing, "extract", inspect)
    read_drawing.main()
    output = capsys.readouterr().out
    assert "source page 1 of 1" in output and "Manual check only" in output


def test_example_refuses_to_replace_a_previous_export(tmp_path, monkeypatch, capsys):
    async def stub(data):
        assert data == read_drawing.source(None, "faded")
        return {}

    path = tmp_path / "results.csv"
    path.write_bytes(b"previous review")
    monkeypatch.setattr(sys, "argv", ["read_drawing.py", "--csv", str(path)])
    monkeypatch.setattr(read_drawing, "extract", stub)
    monkeypatch.setattr(read_drawing, "show", lambda doc: None)
    monkeypatch.setattr(read_drawing, "dimensions_csv", lambda doc: b"new")
    with pytest.raises(SystemExit) as exc:
        read_drawing.main()
    assert exc.value.code != 0 and "already exists" in capsys.readouterr().err
    assert path.read_bytes() == b"previous review"


def test_export_created_during_check_is_also_protected(tmp_path, monkeypatch, capsys):
    path = tmp_path / "figures.csv"

    async def another_review_finished(data):
        path.write_bytes(b"another review")
        return {}

    monkeypatch.setattr(sys, "argv", ["example", "--csv", str(path)])
    monkeypatch.setattr(read_drawing, "extract", another_review_finished)
    monkeypatch.setattr(read_drawing, "show", lambda doc: None)
    monkeypatch.setattr(read_drawing, "dimensions_csv", lambda doc: b"new")
    with pytest.raises(SystemExit) as exc:
        read_drawing.main()
    assert exc.value.code != 0 and "already exists" in capsys.readouterr().err
    assert path.read_bytes() == b"another review"


@pytest.mark.parametrize(
    "options",
    [
        ["--rotate", "90"],
        ["--page", "2"],
        ["--source-page", "1"],
        ["--compare", "--bridge"],
        ["--archive", "--bridge"],
        ["--archive", "--compare"],
        ["--archive", "--csv", "out.csv"],
        ["--archive", "--box", "94", "360", "212", "398"],
        ["--compare", "--csv", "out.csv"],
        ["--compare", "--box", "94", "360", "212", "398"],
        ["--bridge", "--csv", "out.csv"],
        ["--bridge", "--box", "94", "360", "212", "398"],
        ["file.pdf", "--source-page", "0"],
        ["file.pdf", "--source-page", "501"],
        ["file.pdf", "--source-page", "13", "--page", "2"],
        ["--box", "0", "0", "1000", "1000"],
        ["--box", "94", "360", "212", "398", "--page", "0"],
        ["--box", "94", "360", "212", "398", "--csv", "manual.csv"],
    ],
)
def test_invalid_area_fails_before_opening_a_drawing(monkeypatch, options):
    monkeypatch.setattr(sys, "argv", ["example", *options])
    monkeypatch.setattr(read_drawing, "source", lambda *_: pytest.fail("Unexpected file read"))
    with pytest.raises(SystemExit) as exc:
        read_drawing.main()
    assert exc.value.code == 2


def test_cli_request_is_separate_from_whole_sheet_extraction(monkeypatch, capsys):
    expected = {"page": 2, "bbox": [94, 360, 212, 398], "rotate": 90}

    async def inspect(data, *, selection):
        assert data == read_drawing.source(None, "faded")
        assert selection == expected
        return {
            **expected,
            "kind": "drawing_region_review",
            "status": "partial",
            "sha256": hashlib.sha256(data).hexdigest(),
            "readings": [{"text": "\x1b[30m test", "passes": ["Contrast"]}],
            "issues": ["different_readings"],
        }

    args = ["example", "--box", "94", "360", "212", "398", "--page", "2", "--rotate", "90"]
    monkeypatch.setattr(sys, "argv", args)
    monkeypatch.setattr(read_drawing, "extract", inspect)
    read_drawing.main()
    text = capsys.readouterr().out
    assert "Manual check only" in text and "\x1b" not in text
    assert "different_readings" in text and "90 deg CW" in text


def test_archive_cli_keeps_source_context_and_escapes_page_text(tmp_path, monkeypatch, capsys):
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(read_drawing.source(None, "layout"))
    sheet, source = read_drawing.isolate_page(pdf.read_bytes(), 1)
    box = [194, 850, 516, 901]

    async def inspect(data, *, archive):
        assert data == sheet and archive
        return {
            "kind": "archive_marks",
            "status": "partial",
            "sha256": hashlib.sha256(data).hexdigest(),
            "inset": {
                "bbox": [45, 80, 970, 940],
                "source_pixels": [700, 980],
                "corners": [{"bbox": box, "rotate_ccw": 270}],
            },
            "caption": {"source_text": "TEST\x1b[30m BRIDGE", "bbox": box},
            "printed_leads": [{"source_text": "2.1m WIDE", "label_bbox": box, "rotate_ccw": 90}],
            "issues": ["stamp_not_checked"],
        }

    monkeypatch.setattr(sys, "argv", ["example", str(pdf), "--archive", "--source-page", "1"])
    monkeypatch.setattr(read_drawing, "extract", inspect)
    read_drawing.main()
    out = capsys.readouterr().out
    assert "source page 1 of 1" in out and source["sha256"] in out
    assert "Archive check only" in out and "stamp_not_checked" in out
    assert "2.1m WIDE" in out and "BRIDGE" in out and "\x1b" not in out
    assert "90 deg CW" in out and "270 deg CW" in out
    assert "No change" in out and "Saved dimension" not in out


def test_archive_cli_distinguishes_repeats_and_missing_marks(capsys):
    read_drawing.show_archive(
        {
            "number": {
                "source_text": "2/EX/31/14",
                "bbox": [900, 33, 930, 38],
                "repeat_bbox": [909, 916, 934, 925],
            },
            "issues": [],
        }
    )
    text = capsys.readouterr().out
    assert "2/EX/31/14" in text and "Repeated at  [909, 916, 934, 925]" in text
    assert "blank result" in text and "Possible stamp" not in text
    read_drawing.show_archive({"issues": ["check_render_limit"]})
    text = capsys.readouterr().out
    assert "blank result" in text and "check_render_limit" in text and "Repeated at" not in text
