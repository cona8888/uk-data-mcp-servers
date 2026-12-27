"""Replay the last unseen bridge set, including a pinned over-limit sheet conversion.

Check a new sheet locally with each installed reader. Each test exercises both
ordinary tools through stdio. The reserve includes 20 UK sheets and 10 US
controls. The monochrome stress test omits the one sheet already converted.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import sys
from pathlib import Path

import pypdf
from mcp import Client, StdioServerParameters

if __package__:
    from . import check_bridge_update as update
else:
    import check_bridge_update as update

bridge, scan, require = update.bridge, update.scan, update.require
nh = scan.nh
RESERVE = bridge.compare.PUBLIC / "bridge-reserve-2026-12-27.json"
LOCK = "e054011cec3de01390de905cbc416bfaa0f8ece4cff1529f25eb3e01d095ce38"
HOSTS = update.lines.HOSTS | {
    "www.northernireland.gov.uk",
    "ia.cpuc.ca.gov",
    "docs.cpuc.ca.gov",
    "marine.gov.scot",
    "www.gov.scot",
}
CASES = ("reserve", "reserve_mono")


def manifest():
    data = RESERVE.read_bytes().replace(b"\r\n", b"\n")
    require(nh.digest(data) == LOCK, "Changed reference sheets")
    return json.loads(data)


def targets(case):
    require(case in CASES, "Unknown reserve case")
    return {
        name: r
        for name, r in manifest()["targets"].items()
        if case == "reserve" or "mono_sha256" in r
    }


def samples(case, cache, fetch=False):
    spec = manifest()
    refs = targets(case)
    for key, original in nh.iter_inputs(
        spec, cache / bridge.CACHE, fetch, hosts=HOSTS, max_bytes=48 * 1024**2
    ):
        info = spec["files"][key]
        with pypdf.PdfReader(io.BytesIO(original)) as reader:
            require(len(reader.pages) == info["total"], f"Page count changed for {key}")
            for page in info["pages"]:
                name = f"{key}@{page}"
                if name not in refs:
                    continue
                ref = refs[name]
                data = original
                if info["total"] > 1:
                    writer = pypdf.PdfWriter()
                    writer.add_page(reader.pages[page - 1])
                    data = nh.write_pdf(writer)
                expected = ref["sheet_sha256"]
                if ref.get("review_input") == "mono":
                    require(
                        len(data) == ref["page_bytes"] > nh.MAX_PDF
                        and nh.digest(data) == ref["pdf_sha256"],
                        "Unexpected over-limit PDF",
                    )
                    data, ref = scan.scanned_copy(data, ref, "mono")
                elif case == "reserve_mono":
                    require(nh.digest(data) == expected, f"Changed sheet for {name}")
                    data, ref = scan.scanned_copy(data, ref, "mono")
                    expected = ref["mono_sha256"]
                require(len(data) <= nh.MAX_PDF and nh.digest(data) == expected, f"Changed {name}")
                yield name, data, ref


def identity():
    signature = bridge.reader_hash()
    if signature == update.RELEASE_READER:
        return update.identity(release=True)
    if signature == update.READER:
        return update.identity()
    require(signature in bridge.READERS, "Unexpected installed reader")
    return {"reader_sha256": signature, "reader_commit": bridge.READERS[signature]}


async def run(case, cache, fetch=False):
    bridge.check_ocr()
    version = identity()
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=95) as client:
        result = await scan.check.measure(
            client, case, cache, fetch, sample=samples(case, cache, fetch), extras=scan.extras
        )
    rows = result["rows"]
    require(rows.keys() == targets(case).keys(), "Incomplete reserve")
    require(identity() == version, "Reader changed during replay")
    return {
        **version,
        "transport": "stdio",
        "sources_sha256": {RESERVE.name: LOCK},
        "sets": {case: {"summary": scan.summary(rows), "rows": rows}},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", choices=CASES, nargs="+")
    p.add_argument("--cache", type=Path, default=nh.ROOT / "data/raw")
    p.add_argument("--fetch", action="store_true", help="Retrieve missing public PDFs")
    p.add_argument("--out", type=Path, required=True, help="New results directory")
    args = p.parse_args()
    if len(set(args.case)) != len(args.case) or any(
        (args.out / f"{name}.json").exists() for name in args.case
    ):
        p.error("Choose unused names for the results")
    args.out.mkdir(exist_ok=True, parents=True)
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    for name in args.case:
        receipt = asyncio.run(run(name, args.cache, args.fetch))
        with (args.out / f"{name}.json").open("x", encoding="utf-8", newline="\n") as f:
            json.dump(receipt, f, sort_keys=True, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
