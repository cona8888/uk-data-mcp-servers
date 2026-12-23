"""Protocol checks. All response data below are synthetic test fixtures."""

import csv
import io
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.assurance100.__main__ import digest, generate, packets
from scripts.assurance100.audit import verify, view_hash
from scripts.assurance100.protocol import HEADER, RULES
from scripts.assurance100.review import direct
from scripts.assurance100.score import metrics, parse, score

ROOT = Path(__file__).resolve().parents[1]


def test_pilot_and_manual_packet(tmp_path):
    folder = tmp_path / "pack"
    generate(folder, 231226)
    key = json.loads((folder / "key.json").read_bytes())
    ledger = key["cases"]
    assert len(ledger) == 100
    assert set(Counter(v["sector"] for v in ledger.values()).values()) == {25}
    assert len({v["sector"] for v in ledger.values()}) == 4
    assert sum(not v["expected"] for v in ledger.values()) == 20
    assert sum(len(v["expected"]) for v in ledger.values()) == 187
    assert set().union(*(v["expected"] for v in ledger.values())) == set(RULES)
    pilot = json.loads((ROOT / "docs/validation/assurance100-pilot.json").read_bytes())
    verify(key, pilot, [])
    with (
        ZipFile(ROOT / "examples/assurance100-manual.zip") as public,
        ZipFile(folder / "manual.zip") as generated,
    ):
        assert public.namelist() == generated.namelist()
        for name in public.namelist():
            assert public.read(name) == generated.read(name)
    with ZipFile(folder / "manual.zip") as z:
        assert z.testzip() is None
        assert set(n for n in z.namelist() if "/" not in n) == {
            "START.md",
            "index.txt",
            "responses.csv",
        }
        rows = list(csv.DictReader(io.StringIO(z.read("responses.csv").decode())))
        assert len(rows) == 100 and {r["case_id"] for r in rows} == set(ledger)
        assert all(not r["status"] and not r["codes"] for r in rows)
        assert sum(n.endswith(".pdf") for n in z.namelist()) == 576
    for k, files in packets(folder / "manual.zip"):
        assert digest(files) == ledger[k]["sha256"]
        if k in {"K001", "K035", "K089", "K100"}:
            assert view_hash(direct(files)) == pilot["cases"][k]["direct_view"]
    with pytest.raises(FileExistsError):
        generate(folder, 231226)
    pilot["cases"]["K001"]["direct"] = "NONE"
    with pytest.raises(ValueError):
        verify(key, pilot, [])


def test_missed_and_extra():
    res = metrics(
        {"a": {"expected": ["REG", "REV"]}, "b": {"expected": []}, "c": {"expected": ["UNIT"]}},
        {"a": "REV", "b": "CERT", "c": None},
    )
    assert res["true_positives"] == 1 and res["false_negatives"] == 2
    assert res["false_positives"] == 1 and res["clean_false_alarms"] == 1
    assert res["exact"] == 0 and res["abstentions"] == 1
    assert res["f1"] == 0.4 and res["missed_codes"] == {"UNIT": 1, "REG": 1}


@pytest.mark.parametrize("bad", ["NONE REV", "DUP DUP", "UNKNOWN", ""])
def test_invalid_code(bad):
    with pytest.raises(ValueError):
        parse(bad)


def test_human_sheet(tmp_path):
    path = tmp_path / "test.csv"
    key = {"A": {"sector": "rail", "expected": ["DATE"]}, "B": {"sector": "water", "expected": []}}
    a = ["A", "complete", "DATE", "Compare dates", 45, ""]
    b = ["B", "complete", "NONE", "No issue", 30, 2]

    def write(rows):
        with path.open("w", newline="") as f:
            csv.writer(f).writerows([HEADER, *rows])

    write([a, b])
    r = score(key, path)
    assert r["elapsed_seconds"] == 75 and r["cost_gbp"] is None and r["overall"]["exact"] == 2
    for rows in [
        [a],
        [a, a],
        [a, b, b],
        [a, b[:-1]],
        [a, b[:4] + ["NaN", 1]],
        [a, ["B", "abstain", "REV", "unsure", 20, 0]],
        [a, b[:-1] + [-2]],
    ]:
        write(rows)
        with pytest.raises(ValueError):
            score(key, path)
    write([["A", "abstain", "", "unclear", 60, 3], b])
    r = score(key, path)
    assert r["overall"]["abstentions"] == 1 and r["cost_gbp"] == 5
