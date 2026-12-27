"""Replay the automatic bridge reader on published and separately selected sheets.

Runs both standard MCP calls. The label and optional-tool experiments
have separate commands. See docs/validation/bridge-protocol.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from pathlib import Path
from types import SimpleNamespace

if __package__:
    from . import check_bridge_lines as lines
else:
    import check_bridge_lines as lines

bridge, scan, require = lines.bridge, lines.scan, lines.require
REVISION = "4412818bf4859f391fbe0066cbd00ab9c4ec4db0"
READER = "7e1ba3568b759e32979c91ecb50ad5f8bd71550adff641f6575ba30e43348b90"
SUPPORT = "0da38be67252e1ea437c412696b94df74ce9d8d899976f28b950814444043a14"
RELEASE = "0fc12985891d2e7094955e575056b43c7696ecdc"
RELEASE_READER = "c28e5f5fffaf55ddece4557ce1bedaf222bee808ecd0c81be6399db46a28f0d0"
STANDARD = ("lines", "lines_mono", "extension", "extension_mono")
HISTORY = (*scan.HIGHWAY_SETS, *scan.STRUCTURE_SETS, "stamps", "supplement", "transfer")
CASES = (*HISTORY, *bridge.CASES, *STANDARD, "stops")


def identity(*, release=False):
    """The automatic path now shares the line and cell readers with the cross-check."""
    expected, revision = (RELEASE_READER, RELEASE) if release else (READER, REVISION)
    require(bridge.reader_hash() == expected, "Use the pinned automatic reader")
    require(lines.crosscheck_hash() == SUPPORT, "Changed supporting OCR modules")
    return {"reader_commit": revision, "reader_sha256": expected, "support_sha256": SUPPORT}


async def run(case, cache, fetch=False, *, release=False):
    require(case in CASES, "Unknown reader check")
    version = identity(release=release)
    if case in STANDARD:
        result = await lines.run(case, cache, fetch, standard=True)
        require(result.pop("crosscheck_sha256") is None, "Unexpected supplementary pass")
    elif case in HISTORY:
        bridge.check_ocr()
        result = await scan.run(SimpleNamespace(sets=[case], cache=cache, fetch=fetch))
    else:
        result = await bridge.run(case, cache, fetch)
    require(identity(release=release) == version, "Reader changed during replay")
    signature = version["reader_sha256"]
    require(
        result.get("reader_sha256", signature) == signature and result["transport"] == "stdio",
        "Unexpected reader",
    )
    return {**result, **version}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", choices=CASES, nargs="+")
    p.add_argument("--cache", type=Path, default=lines.nh.ROOT / "data/raw")
    p.add_argument("--fetch", action="store_true", help="Retrieve missing public PDFs")
    p.add_argument("--release", action="store_true", help="Require the final bridge reader")
    p.add_argument(
        "--out", required=True, type=Path, help="Local directory for new diagnostic receipts"
    )
    options = p.parse_args()
    if len(set(options.case)) != len(options.case) or any(
        (options.out / f"{k}.json").exists() for k in options.case
    ):
        p.error("Choose a new path for each run")
    if "stops" in options.case and len(options.case) != 1:
        p.error("Run the serial diagnostic separately")
    options.out.mkdir(exist_ok=True, parents=True)
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    for case in options.case:
        report = asyncio.run(run(case, options.cache, options.fetch, release=options.release))
        with (options.out / f"{case}.json").open("x", encoding="utf-8", newline="\n") as out:
            json.dump(report, out, indent=2, sort_keys=True)
            out.write("\n")


if __name__ == "__main__":
    main()
