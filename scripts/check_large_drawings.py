"""Exercise Groundwork's single-page inspector on every pinned oversized Highways input."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from starlette.testclient import TestClient

from uk_data_mcp.webapp import create_app

if __package__:
    from . import check_public_highways as nh
else:
    import check_public_highways as nh

BENCHMARK = nh.SAMPLE.with_name("public-highways-scan-twelfth-2026-12-25.json")


def check(cache, fetch=False):
    spec = json.loads(nh.SAMPLE.read_bytes())
    bench = json.loads(BENCHMARK.read_bytes())["rows"]
    files = {k: v for k, v in spec["files"].items() if v["bytes"] > nh.MAX_PDF}
    rows = {}
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        for key, raw in nh.iter_inputs({"files": files}, cache, fetch):
            nh.require(bench[key]["issues"] == ["size_limit"], "Unexpected whole-file result")
            for n in files[key]["pages"]:
                page = f"{key}@{n}"
                response = client.post(
                    f"/api/assurance/page/{n}/extract",
                    headers={"Content-Type": "application/pdf"},
                    content=raw,
                )
                nh.require(response.status_code == 200, f"Page inspection failed for {page}")
                doc = response.json()
                source = doc["source_document"]
                nh.require(
                    doc["kind"] == "asset_drawing_extraction"
                    and "decision" not in doc
                    and doc["page_count"] == 1
                    and doc["sha256"] == bench[page]["sha256"]
                    and source["sha256"] == files[key]["sha256"]
                    and source["page"] == n <= source["pages"]
                    and doc["status"] in ("ok", "partial"),
                    f"Wrong working sheet, source or outcome for {page}",
                )
                rows[page] = {
                    "source_document": source,
                    "sha256": doc["sha256"],
                    "status": doc["status"],
                    "issues": sorted({p["problem"] for p in doc["problems"]}),
                    "dimensions": len(doc["dimensions"]),
                    "score": nh.score(doc, spec["targets"].get(page, {})),
                }
                print(page, rows[page]["status"], rows[page]["issues"], flush=True)
    return {"transport": "loopback-asgi", "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=nh.ROOT / "data/raw/highways-20261223")
    parser.add_argument("--fetch", action="store_true", help="Retrieve missing public PDFs")
    parser.add_argument("--out", type=Path, required=True, help="New score file")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output path.")
    scores = check(args.cache, args.fetch)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(scores, stream, sort_keys=True, indent=2)
        stream.write("\n")
