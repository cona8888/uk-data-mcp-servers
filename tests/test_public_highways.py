"""Offline checks for the public-document benchmark. No external records required."""

from __future__ import annotations

import json
from urllib.parse import urlsplit

import httpx
import pytest

from scripts.check_public_highways import (
    HOSTS,
    SAMPLE,
    _pinned_download,
    digest,
    inputs,
    roles,
    score,
    summarize,
)


@pytest.mark.parametrize("action", ["same", "repeat", "new_path", "other_site", "size"])
def test_archive_cookie_retry_never_changes_location_or_size_limit(action):
    url = "https://example.org/release/sheet.pdf"
    info = {"bytes": 3, "url": url}
    requests = []

    def serve(request):
        requests.append(str(request.url))
        if len(requests) == 1 or action == "repeat":
            location = {"new_path": url + "?q=1", "other_site": "https://example.net/"}.get(
                action, url
            )
            return httpx.Response(
                302, headers={"location": location, "set-cookie": "sid=ok; Path=/"}
            )
        assert request.headers.get("cookie") == "sid=ok"
        return httpx.Response(200, content=b"four" if action == "size" else b"pdf")

    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        if action == "same":
            assert _pinned_download(client, info, "sheet") == b"pdf"
        elif action == "size":
            with pytest.raises(ValueError, match="Size changed"):
                _pinned_download(client, info, "sheet")
        else:
            with pytest.raises(httpx.HTTPStatusError):
                _pinned_download(client, info, "sheet")
    assert requests == [url] * (1 if action in ("new_path", "other_site") else 2)


def test_score_requires_a_unique_exact_candidate():
    result = {
        "fields": {
            "drawing_id": {"state": "candidate", "value": "SCALE"},
            "revision": {"state": "ambiguous", "value": "AB"},
            "width": {"state": "candidate", "value": "2286"},
        }
    }
    expected = {"drawing_id": "D/1", "revision": "AB", "width": "2286", "document_type": "as-built"}
    assert score(result, expected) == {
        "drawing_id": "wrong",
        "revision": "unresolved",
        "width": "correct",
        "document_type": "unresolved",
    }
    assert score({}, {"revision": None}) == {"revision": "blank"}
    assert score(result, {"drawing_id": None}) == {"drawing_id": "spurious"}


def test_manifest_keeps_originals_and_derivatives_separate():
    spec = json.loads(SAMPLE.read_bytes())
    files = spec["files"]
    assert len(files) == len({v["sha256"] for v in files.values()}) == 28
    assert {urlsplit(v["url"]).netloc for v in files.values()} == HOSTS
    keys = set(files)
    for key, info in files.items():
        if info["kind"] == "tiff":
            keys.add(key + "@pdf")
        for page in info.get("pages", []):
            assert page > 0
            keys.add(f"{key}@{page}")
    assert len(keys) == 43
    assert set(spec["targets"]) <= keys
    as_built = [k for k, v in spec["targets"].items() if v.get("document_type") == "as-built"]
    assert len(as_built) == 7
    assert sum(spec["targets"][k]["revision"] is None for k in as_built) == 3
    assert roles("swin-inspection@1", spec) == ("inspection",)
    assert roles("handy-support@12", spec) == ("test_certificate",)
    assert all(roles(k, spec) == ("issued", "returned") for k in as_built)


def test_saved_public_counts_follow_the_receipt():
    spec = json.loads(SAMPLE.read_bytes())
    record = json.loads(SAMPLE.with_name("public-highways-results-2026-12-23.json").read_bytes())
    rows = record["rows"]
    for name, info in spec["files"].items():
        assert rows[name]["sha256"] == info["sha256"]
        assert rows[name]["bytes"] == info["bytes"]
    assert record["summary"] == summarize(spec, rows)
    assert len(rows) == 43
    assert sum(len(row["queries"]) for row in rows.values()) == 64
    assert all(codes for row in rows.values() for codes in row["queries"].values())
    assert all(
        row["headings"] == {"drawing_id": "SCALE"} for row in rows.values() if row["status"] == "ok"
    )
    assert rows["handy"]["headings"] == {"revision": "STATUS"}


def test_missing_or_mismatched_files_are_never_replaced(tmp_path):
    data = b"placeholder"
    spec = {"files": {"demo": {"kind": "drawing", "bytes": len(data), "sha256": digest(data)}}}
    with pytest.raises(ValueError, match="Missing"):
        inputs(spec, tmp_path, False)
    path = tmp_path / "demo.pdf"
    path.write_bytes(data)
    assert inputs(spec, tmp_path, False) == {"demo": data}
    path.write_bytes(data[::-1])
    with pytest.raises(ValueError, match="Source changed"):
        inputs(spec, tmp_path, True)
    assert path.read_bytes() == data[::-1]
    path.unlink()
    spec["files"]["demo"]["url"] = "https://example.invalid/demo.pdf"
    with pytest.raises(ValueError, match="Unexpected source"):
        inputs(spec, tmp_path, True)
