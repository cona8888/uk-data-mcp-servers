"""Replay the additional single-sheet bridge cross-check and its field sample.

Use the unmodified public PDFs or TIFFs. A separate --standard run exercises
both ordinary tools on the field sample with each installed reader. An optional
cross-check is a candidate list, never a replacement for a failed ordinary run.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

if __package__:
    from . import check_bridge_scans as bridge
else:
    import check_bridge_scans as bridge

scan = bridge.scan
nh = scan.nh
require = bridge.require
SAMPLE = bridge.compare.PUBLIC / "bridge-lines-sample-2026-12-27.json"
EXTENSION = bridge.compare.PUBLIC / "bridge-extension-2026-12-27.json"
HOSTS = bridge.HOSTS | {
    "planningregister.lancashire.gov.uk",
    "www.warrington.gov.uk",
    "www.merton.gov.uk",
    "www.gloucestershire.gov.uk",
    "www.narromine.nsw.gov.au",
}
PANELS = {
    "structures": scan.STRUCTURES,
    "highways": scan.HIGHWAYS,
    "images": bridge.CONFIRMATION,
    "archive": bridge.ARCHIVE,
    "lines": SAMPLE,
    "lines_mono": SAMPLE,
}
ADDITIONAL = {
    "extension": EXTENSION,
    "extension_mono": EXTENSION,
    "digit": bridge.CONFIRMATION,
}
ALL = PANELS | ADDITIONAL
DIGIT = "TR010031-000912@50"


def crosscheck_hash():
    """Only the supplementary tool. Also record the shared assurance package."""
    import uk_data_mcp.bridge_check as module

    folder = Path(module.__file__).parent
    result = hashlib.sha256()
    for path in sorted(folder.glob("*.py")):
        result.update(path.name.encode() + b"\0")
        result.update(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
    return result.hexdigest()


def samples(case, cache, fetch=False):
    if case in ("structures", "highways"):
        yield from scan.samples(case, cache, fetch)
    elif case == "images":
        for name, data, target in bridge.samples("confirmation", cache, fetch):
            if target.get("scan") and not target["text_layer"]:
                yield name, data, target
    elif case == "archive":
        for name, data, target in bridge.samples("archive", cache, fetch):
            if not target.get("non_drawing"):
                yield name, data, target
    elif case == "digit":
        for name, data, target in bridge.samples("confirmation", cache, fetch):
            if name == DIGIT:
                copy, ref = scan.scanned_copy(data, target, "mono")
                yield name, copy, ref
                return
        raise ValueError("Missing disputed digit page")
    else:
        require(case in ALL and ALL[case] in (SAMPLE, EXTENSION), "Unknown line test")
        for name, data, target in scan.check.sheets(
            case, cache, fetch, source=(ALL[case], bridge.CACHE), hosts=HOSTS
        ):
            require(nh.digest(data) == target["sheet_sha256"], f"Changed sheet for {name}")
            if case.endswith("_mono"):
                data, target = scan.scanned_copy(data, target, "mono")
            yield name, data, target


def compact(data, result):
    """Store the numbers and boxes needed for review. Do not publish title text."""
    digest = nh.digest(data)
    require(isinstance(result, dict), "No structured bridge result")
    if result.get("status") == "error":
        error = result["error"]
        message = error["message"]
        require(error["code"] == "bridge_check", "Unexpected bridge tool error")
        if "stopped" in message:
            reason = "stopped"
        elif "render limits" in message:
            reason = "render_limit"
        elif "OCR" in message:
            raise ValueError("Check OCR installation")
        else:
            reason = "unreadable"
        return {"sha256": digest, "status": reason, "dimensions": [], "title": None, "issues": []}
    require(
        result.get("status") == "partial"
        and result.get("review_required") is True
        and result.get("sha256") == digest
        and result.get("page") == 1,
        "Unexpected disposition or wrong sheet",
    )
    title = result["title"]
    if title is not None:
        title = {
            "drawing_id_sha256": nh.digest(title["drawing_id"].encode()),
            "revision_sha256": nh.digest(title["revision"].encode()) if title["revision"] else None,
            "bbox": title["bbox"],
            "revision_bbox": title["revision_bbox"],
        }
    return {
        "sha256": digest,
        "status": "review",
        "title": title,
        "issues": result["issues"],
        "manual_checks": result["manual_checks"],
        "dimensions": result["dimensions"],
    }


async def measure(client, case, sample):
    rows = {}
    for name, data, _ref in sample:
        require(name not in rows, "Repeated drawing")
        reply = await client.call_tool("check_bridge_scan", {"pdf_base64": nh.encode(data)})
        row = compact(data, reply.structured_content)
        rows[name] = row
        print(case, name, row["status"], len(row["dimensions"]), flush=True)
    require(rows, "Empty bridge panel")
    return {"rows": rows}


async def run(case, cache, fetch=False, *, standard=False):
    require(case in ALL, "Unknown panel")
    require(
        not standard or case in ("structures", "highways") or ALL[case] in (SAMPLE, EXTENSION),
        "Use check_bridge_scans for the complete archive or confirmation set",
    )
    bridge.check_ocr()
    fingerprint = bridge.reader_hash()
    extra = None if standard else crosscheck_hash()
    spec = ALL[case]
    lock = nh.digest(spec.read_bytes().replace(b"\r\n", b"\n"))
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    sample = samples(case, cache, fetch)
    async with Client(server, read_timeout_seconds=95) as client:
        if standard:
            result = await scan.check.measure(
                client, case, cache, fetch, sample=sample, extras=scan.extras
            )
            panel = {"summary": scan.summary(result["rows"]), "rows": result["rows"]}
        else:
            panel = await measure(client, case, sample)
    require(nh.digest(spec.read_bytes().replace(b"\r\n", b"\n")) == lock, "Reference changed")
    require(bridge.reader_hash() == fingerprint, "Installed reader changed")
    require(standard or extra == crosscheck_hash(), "Installed cross-check changed")
    return {
        "transport": "stdio",
        "reader_sha256": fingerprint,
        "reader_commit": bridge.READERS.get(fingerprint),
        "crosscheck_sha256": extra,
        "sources_sha256": {spec.name: lock},
        "sets": {case: panel},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=tuple(ALL))
    parser.add_argument("--standard", action="store_true", help="Use the two ordinary tools")
    parser.add_argument("--fetch", action="store_true", help="Download missing public sources")
    parser.add_argument("--cache", type=Path, default=nh.ROOT / "data/raw")
    parser.add_argument("--out", type=Path, required=True, help="New diagnostic file")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose an unused file for each result.")
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    result = asyncio.run(run(args.case, args.cache, args.fetch, standard=args.standard))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, sort_keys=True, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
