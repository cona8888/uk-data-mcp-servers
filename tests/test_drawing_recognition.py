"""Offline checks on the public test design, scoring and redacted MCP receipts."""

from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import pytest

from scripts import check_drawing_recognition as check
from scripts import check_public_highways as nh

SIZES = dict(
    national=16, holdout=25, test=25, scans=11, final=41, audit=40, raster=22, raster_6k=22
)
DEVELOPMENT = {"national", "holdout", "test", "scans"}
STRESS = {"raster", "raster_6k"}
RECEIPTS = {
    "before": DEVELOPMENT | STRESS,
    "first": {"holdout"},
    "layout": DEVELOPMENT | STRESS,
    "second": DEVELOPMENT | STRESS,
    "third": DEVELOPMENT | STRESS,
    "unseen-before": {"final"},
    "unseen-third": {"final"},
    "unseen-third-layout": {"final"},
    "results": DEVELOPMENT | STRESS | {"final"},
    "results-layout": DEVELOPMENT | {"final"},
    "audit-before": {"final", "audit"},
    "audit-layout": {"audit"},
    "audit-results": {"audit"},
}


def receipt(name):
    return json.loads((check.PUBLIC / f"drawing-{name}-2026-12-24.json").read_bytes())["sets"]


def reference(name):
    return json.loads(check.CASES[name][0].read_bytes())


def candidate(value):
    return {"state": "candidate", "value": value}


def test_preserve_zeros_and_abstentions_in_scoring():
    ref = {"drawing_id": "Z-B/004", "revision": "CO1", "as_built": True}
    fields = {"drawing_id": candidate("Z-B/004"), "revision": candidate("C01")}
    assert check.score(fields, ref) == {
        "drawing_id": "correct",
        "revision": "wrong",
        "pair": "wrong",
        "as_built": "unresolved",
    }
    fields["revision"] = {"state": "ambiguous", "value": "CO1"}
    assert check.score(fields, ref)["pair"] == "unresolved"
    fields["revision"] = candidate("CO1")
    fields["document_type"] = candidate("as-built")
    assert set(check.score(fields, ref).values()) == {"correct"}
    fields["drawing_id"] = candidate("Z-B/4")
    assert check.score(fields, ref)["pair"] == "wrong"
    assert check.score(fields, dict(ref, revision=None, as_built=False)) == {
        "drawing_id": "wrong",
        "revision": "spurious",
        "as_built": "spurious",
    }


def test_exact_digest_references_and_empty_schedule():
    ref = {
        "drawing_id_sha256": nh.digest(b"B-000"),
        "revision_sha256": nh.digest(b"G"),
        "as_built": False,
    }
    assert check.score({}, ref)["pair"] == "unresolved"
    fields = {"drawing_id": candidate("B-000"), "revision": candidate("G")}
    assert check.score(fields, ref)["pair"] == "correct"
    fields["revision"] = candidate("g")
    assert check.score(fields, ref)["pair"] == "wrong"
    empty = check.score({}, dict(drawing_id=None, revision=None, as_built=False))
    assert empty == {"drawing_id": "blank", "revision": "blank", "as_built": "negative"}


def test_offline_by_default_and_reject_stale_or_untrusted_inputs(tmp_path):
    src = {
        "bytes": 3,
        "kind": "drawing",
        "url": "https://example.org/a",
        "sha256": nh.digest(b"abc"),
    }
    spec = {"files": {"one": src}}
    with pytest.raises(ValueError, match="Missing"):
        nh.inputs(spec, tmp_path, False)
    with pytest.raises(ValueError, match="Unexpected source"):
        nh.inputs(spec, tmp_path, True)
    path = tmp_path / "one.pdf"
    path.write_bytes(b"bad")
    with pytest.raises(ValueError, match="Source changed"):
        nh.inputs(spec, tmp_path, True)
    assert path.read_bytes() == b"bad"


def test_selections_precede_labels_and_use_different_files():
    fingerprints = set()
    for name in ("national", "holdout", "test", "scans", "final", "audit"):
        spec = reference(name)
        files = spec["files"]
        assert len(spec["targets"]) == SIZES[name]
        for key, item in files.items():
            assert re.fullmatch(r"[a-z0-9-]+", key)
            u = urlsplit(item["url"])
            assert u.scheme == "https" and u.netloc in check.HOSTS
            assert 0 < item["bytes"] <= 48 * 1024**2
            assert re.fullmatch("[0-9a-f]{64}", item["sha256"])
            assert item["sha256"] not in fingerprints
            fingerprints.add(item["sha256"])
        if name == "national":
            continue
        assert set(spec["targets"]) == {
            f"{key}@{p}" for key, item in files.items() for p in item["pages"]
        }
        assert all(1 <= p <= f["total"] for f in files.values() for p in f["pages"])
        # Reconstruct each original selection file without the reference readings.
        if name in {"holdout", "test"}:
            files = {
                k: {
                    **{f: v[f] for f in ("url", "bytes", "sha256", "total", "pages")},
                    "over_limit": [],
                }
                for k, v in files.items()
            }
        text = json.dumps(files, indent=2)
        text = text.replace("\n", "\r\n") if name == "holdout" else text + "\n"
        assert nh.digest(text.encode()) == spec["selection_sha256"]


def test_receipts_keep_all_rows_matched_and_no_ocr_text():
    hashes = {}
    for version, expected in RECEIPTS.items():
        path = check.PUBLIC / f"drawing-{version}-2026-12-24.json"
        report = json.loads(path.read_bytes())
        assert report["transport"] == "stdio" and report["parser"] == "7.4.2"
        assert set(report["sets"]) == expected
        for case, evidence in report["sets"].items():
            rows = evidence["rows"]
            spec = reference(case)
            keys = {
                k.removesuffix("@pdf")
                for k in spec["targets"]
                if case not in STRESS or spec["files"][k.split("@")[0]]["text_layer"]
            }
            assert set(rows) == keys and len(rows) == SIZES[case]
            assert check.summarize(rows) == evidence["summary"]
            for key, r in rows.items():
                assert set(r) == {"status", "issues", "methods", "queries", "score", "sha256"}
                assert r["queries"] and r["status"] in {"ok", "partial"}
                assert all(re.fullmatch("[a-z_]+", code) for code in r["queries"] + r["issues"])
                assert set(r["methods"]) <= {"drawing_id", "document_type", "revision"}
                assert all(set(a) <= {"text", "layout", "ocr"} for a in r["methods"].values())
                assert re.fullmatch("[0-9a-f]{64}", r["sha256"])
                assert hashes.setdefault((case, key), r["sha256"]) == r["sha256"]
                if version.endswith("layout"):
                    assert all("ocr" not in a for a in r["methods"].values())
                if version in {"results", "audit-results"} and r["methods"]:
                    assert r["status"] == "partial"
    prior = {v for (c, _), v in hashes.items() if c != "audit"}
    audit = {v for (c, _), v in hashes.items() if c == "audit"}
    # Two distinct sign applications share the same unnumbered symbol sheet.
    assert len(audit) == 39 and not prior.intersection(audit)
    assert hashes["audit", "sign-4965@25"] == hashes["audit", "sign-4967@21"]


def test_audit_denominators_and_scan_stratum():
    data = receipt("audit-results")["audit"]
    rows = data["rows"]
    files = reference("audit")["files"]
    assert data["summary"] == {
        "drawing_id": dict(correct=22, unresolved=11, blank=7),
        "revision": dict(correct=19, unresolved=13, blank=8),
        "pair": dict(correct=15, unresolved=16),
        "as_built": dict(correct=1, unresolved=2, negative=37),
    }
    scans = {k: r for k, r in rows.items() if not files[k.split("@")[0]]["text_layer"]}
    assert len(scans) == 18
    assert check.summarize(scans)["pair"] == dict(correct=2, unresolved=11)
    assert receipt("audit-layout")["audit"]["summary"]["pair"]["correct"] == 11
    assert receipt("audit-before")["audit"]["summary"]["pair"] == dict(wrong=5, unresolved=26)
    for k, row in rows.items():
        score = row["score"]
        empty = check.score({}, reference("audit")["targets"][k])
        assert set(score) == set(empty)
        for field in ("drawing_id", "revision"):
            assert (score[field] == "blank") == (empty[field] == "blank")
        assert (score["as_built"] == "negative") == (empty["as_built"] == "negative")


def test_highways_replay_preserves_originals_and_identifies_wrapper_change():
    spec = reference("national")
    outputs = {}
    for label in (
        "results-2026-12-23",
        "before-2026-12-24",
        "legacy-2026-12-24",
        "results-2026-12-24",
    ):
        data = json.loads((check.PUBLIC / f"public-highways-{label}.json").read_bytes())
        rows = data["rows"]
        assert len(rows) == 43
        assert nh.summarize(spec, rows) == data["summary"]
        assert sum(map(len, (row["queries"] for row in rows.values()))) == 64
        assert all(codes for row in rows.values() for codes in row["queries"].values())
        assert all(rows[k]["sha256"] == info["sha256"] for k, info in spec["files"].items())
        outputs[label] = {k: v["sha256"] for k, v in rows.items()}
    old, before, legacy, current = outputs.values()
    assert old == legacy and before == current
    assert {k for k, v in old.items() if before[k] != v} == {
        "a34-616@pdf",
        "a34-665@pdf",
        "a34-679@pdf",
    }
