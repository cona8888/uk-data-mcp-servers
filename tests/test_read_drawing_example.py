"""End-to-end check of the short local MCP example on the fictional source sheet."""

import csv
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

from examples import read_drawing

SCRIPT = Path(read_drawing.__file__)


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
