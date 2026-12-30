"""Check two title transcription errors against the same public drawings.

Record the fields again as SHA-256 digests. The first-pass rows and frozen
reference files are never rewritten. See docs/validation/bridge-protocol.md.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

if __package__:
    from . import compare_bridge_scans as comparison
else:
    import compare_bridge_scans as comparison

bridge = comparison.bridge
require = comparison.require
digest = comparison.digest
scan = comparison.scan
CORRECTIONS = comparison.EVIDENCE / comparison.label_file("label-review")
PIN = "41730851dbd9e2dd29cd8e0b15e1bdd679d2047f39ceaabc1bf4e3adbcb05650"
SOURCES = ("challenge", "confirmation")
STAGES = {"before": SOURCES, "trial": ("challenge",), "after": SOURCES}


def changes():
    document = comparison.read(CORRECTIONS)
    require(
        digest(CORRECTIONS.read_bytes().replace(b"\r\n", b"\n")) == PIN
        and document["references"] == {k: comparison.LOCKS[k] for k in SOURCES},
        "Changed transcription review",
    )
    records = document["changes"]
    for source in SOURCES:
        refs = comparison.read(bridge.REFERENCES[source])["targets"]
        for k, item in records[source].items():
            field = item["field"]
            require(
                field in ("drawing_id", "revision")
                and refs[k][field + "_sha256"] == item["locked"]
                and item["revised"] != item["locked"],
                "Invalid title correction",
            )
    return records


def samples(source, cache, fetch, refs, copies):
    """Extract only the reviewed pages. Recreate the same mono, faded and tilted copies."""
    spec = comparison.read(bridge.REFERENCES[source])
    for name, info in spec["files"].items():
        selected = [(key, spec["targets"][key]) for key in refs if key.partition("@")[0] == name]
        if not selected:
            continue
        for _, data in scan.nh.iter_inputs(
            {"files": {name: info}},
            cache / bridge.CACHE,
            fetch,
            hosts=bridge.HOSTS,
            max_bytes=48 * 1024**2,
        ):
            for key, sheet, target in scan.check._sheets_in_file(source, info, selected, data):
                require(digest(sheet) == target["sheet_sha256"], f"Input changed for {key}")
                if copies:
                    for render in scan.RENDERS:
                        raw, _ref = scan.scanned_copy(sheet, target, render)
                        yield source + "_" + render, key, raw
                else:
                    yield source, key, sheet


async def replay(cache, fetch=False, *, copies=False):
    bridge.check_ocr()
    sha = bridge.reader_hash()
    stage = next((key for key, v in comparison.READERS.items() if v == sha), None)
    if stage is None:
        if __package__:
            from . import check_bridge_update as update
        else:
            import check_bridge_update as update

        variant = {
            "release": sha == update.RELEASE_READER,
            "current": sha == update.CURRENT_READER,
            "fallback": sha == update.FALLBACK_READER,
            "historical": sha == update.HISTORICAL_READER,
            "microfilm": sha == update.MICROFILM_READER,
            "sheets": sha == update.SHEETS_READER,
            "profiles": sha == update.PROFILES_READER,
            "elevations": sha == update.ELEVATIONS_READER,
            "spans": sha == update.SPANS_READER,
            "corridors": sha == update.CORRIDORS_READER,
            "carriageways": sha == update.CARRIAGEWAYS_READER,
            "overprints": sha == update.OVERPRINTS_READER,
            "openings": sha == update.OPENINGS_READER,
            "captions": sha == update.CAPTIONS_READER,
            "sections": sha == update.SECTIONS_READER,
        }
        version = update.identity(**variant)
        sources = SOURCES
        stage = "automatic"
    else:
        version = {"reader_sha256": sha, "reader_commit": bridge.READERS[sha]}
        sources = STAGES[stage]
    refs = changes()
    output = {
        "transport": "stdio",
        **version,
        "review_sha256": PIN,
        "sets": {},
    }
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=95) as client:
        for source in sources:
            for case, key, data in samples(source, cache, fetch, refs[source], copies):
                reply = await client.call_tool(
                    "extract_asset_drawing", {"pdf_base64": scan.nh.encode(data)}
                )
                result = reply.structured_content
                fingerprint = digest(data)
                if scan.check.interrupted(result):
                    row = {"sha256": fingerprint, "status": "stopped", "candidate": None}
                else:
                    require(
                        result.get("sha256") == fingerprint
                        and result["status"] in {"partial", "ok"},
                        f"Unexpected drawing result on {case} {key}",
                    )
                    field = refs[source][key]["field"]
                    value = scan.check.candidate(result["fields"], field)
                    row = {
                        "sha256": fingerprint,
                        "status": result["status"],
                        "candidate": digest(value.encode()) if value else None,
                    }
                output["sets"].setdefault(case, {})[key] = row
                print(stage, case, key, row["status"], flush=True)
    require(sha == bridge.reader_hash(), "Installed reader changed")
    if stage == "automatic":
        require(version == update.identity(**variant), "Changed supporting OCR modules")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=scan.nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true", help="Retrieve missing public PDF files")
    parser.add_argument(
        "--copies", action="store_true", help="Test three stresses instead of originals"
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new receipt.")
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    report = asyncio.run(replay(args.cache, args.fetch, copies=args.copies))
    comparison.save(args.out, report)


if __name__ == "__main__":
    main()
