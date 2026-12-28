"""Re-run the separate archive check on previously used sheets. Scores only."""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import logging
import sys
from collections import Counter
from pathlib import Path

from mcp import Client, StdioServerParameters

if __package__:
    from . import check_bridge_reserve as reserve
else:
    import check_bridge_reserve as reserve

require = reserve.require
PANELS = {"film28": 106, "trial27": 46, "highways": 16}


def score(result, target, digest):
    if result.get("status") == "error":
        return {"stopped": True, "sha256": digest}
    require(
        result.get("status") == "partial"
        and result["sha256"] == digest
        and result["kind"] == "archive_marks"
        and result["review_required"] is True
        and not ("fields" in result or "decision" in result),
        "Unverified archive reply",
    )
    row = {"sha256": digest, "issues": result["issues"]}
    if hit := result.get("footer"):
        actual = hashlib.sha256(hit["source_text"].encode("ascii")).hexdigest()
        expect = target.get("drawing_id_sha256")
        if not expect and target.get("drawing_id"):
            expect = hashlib.sha256(target["drawing_id"].encode("ascii")).hexdigest()
        row.update(footer=actual == expect, number_sha256=actual, bbox=hit["bbox"])
    if hit := result.get("stamp"):
        a, b, r, z = hit["bbox"]
        match = any(
            a <= mark["centre"][0] <= r and b <= mark["centre"][1] <= z
            for mark in target.get("marks", [])
            if mark["kind"] == "stamp"
        )
        row.update(stamp=match and target["as_built"] is True, bbox=hit["bbox"])
    return row


def summary(rows):
    return dict(
        Counter(
            "stopped"
            if row.get("stopped")
            else "correct_footer"
            if row.get("footer")
            else "other_footer"
            if "footer" in row
            else "stamp_hit"
            if row.get("stamp")
            else "other_mark"
            if "stamp" in row
            else "blank"
            for row in rows.values()
        )
    )


async def run(cache, fetch):
    reserve.bridge.check_ocr()
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    sets = {}
    async with Client(server, read_timeout_seconds=50) as client:
        for panel, count in PANELS.items():
            rows = {}
            sample = reserve.scan.samples if panel == "highways" else reserve.samples
            for name, data, target in sample(panel, cache, fetch):
                encoded = base64.b64encode(data).decode("ascii")
                reply = await client.call_tool("check_archive_marks", {"pdf_base64": encoded})
                require(name not in rows, "Duplicate sheet")
                result = reply.structured_content
                rows[name] = score(result, target, reserve.nh.digest(data))
                print(panel, name, summary({name: rows[name]}), flush=True)
            require(len(rows) == count, "Missing sheets")
            sets[panel] = {"rows": rows, "summary": summary(rows)}
    return {"scope": "post-review retest", "transport": "stdio", "sets": sets}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=reserve.nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true", help="Retrieve missing public PDFs")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose an unused output path")
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    out = asyncio.run(run(args.cache, args.fetch))
    with args.out.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(out, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
