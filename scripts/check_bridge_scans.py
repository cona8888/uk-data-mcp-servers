"""Run the pinned bridge drawings on the installed Groundwork reader over stdio.

Only --fetch permits public downloads. See docs/validation/bridge-review.md.
Use the same scripts with both installed readers. Never send original files
outside the local benchmark. Results contain scores, not full drawing text.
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
    from . import retry_scan_stops as retry
else:
    import retry_scan_stops as retry

compare = retry.compare
scan = compare.scan
require = compare.require
MANIFEST = compare.PUBLIC / "bridge-challenge-2026-12-27.json"
CONFIRMATION = compare.PUBLIC / "bridge-confirmation-2026-12-27.json"
ARCHIVE = compare.PUBLIC / "bridge-archive-2026-12-27.json"
REFERENCES = {"challenge": MANIFEST, "confirmation": CONFIRMATION, "archive": ARCHIVE}
CACHE = "highways-bridge-check-20261227"
HOSTS = scan.HOSTS | {
    "apps.dot.illinois.gov",
    "democracy.cityoflondon.gov.uk",
    "dotd.la.gov",
    "foi.theforthbridges.org",
    "gat04-live-1517c8a4486c41609369c68f30c8-aa81074.divio-media.org",
    "lincolnshire.moderngov.co.uk",
    "www.dotd.la.gov",
    "www.eastleigh.gov.uk",
    "www.essexhighways.org",
    "www.sandiegocounty.gov",
}
CASES = tuple(
    case + suffix for case in REFERENCES for suffix in ("", *(f"_{r}" for r in scan.RENDERS))
)
READERS = {
    "45b0d93501cc2feee3660ff45d8c238df1624b045a026f7904c46cdccbfd7e7d": "67caa3066135dd037d33b037360dd5df97cb6a30",
    "8790a06bb84fe9ddca908f0d738a3eeeb6f1f2512e02af4a0d4dcbdcdaafa4b1": "af41a95df09f26be5bd7d0d07a465e4ead1f9cfc",
    "1cc00c3ef095707535ac07a2809760764dc4f5272ebbb90f63f61f8ce200233c": "21d4b232972a3af03094c731dc225c0622009503",
}


def reader_hash():
    """Fingerprint the assurance modules in the installed package, ignoring line endings."""
    import uk_data_mcp.assurance as assurance

    folder = Path(assurance.__file__).parent
    result = hashlib.sha256()
    paths = sorted(folder.glob("*.py"))
    # Opening measurements also use the shared, native-only layout reader.
    if (folder / "road_sections.py").is_file():
        paths.extend(
            folder.parent / name for name in ("_bridge_layout.py", "printed_dimensions.py")
        )
    for path in paths:
        result.update(path.name.encode() + b"\0")
        result.update(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
    return result.hexdigest()


def samples(case, cache, fetch):
    require(case in CASES, "Unknown bridge set")
    source = (REFERENCES[case.partition("_")[0]], CACHE)
    render = case.partition("_")[2]
    for name, data, target in scan.check.sheets(case, cache, fetch, source=source, hosts=HOSTS):
        require(scan.nh.digest(data) == target["sheet_sha256"], f"Changed sheet for {name}")
        if render:
            if target.get("non_drawing"):
                continue
            data, target = scan.scanned_copy(data, target, render)
        yield name, data, target


def check_ocr():
    """A virtual environment may import Tesseract but lack its language data."""
    from uk_data_mcp.assurance.recognition import Reader

    try:
        api = Reader().engine()
    except (ImportError, RuntimeError, OSError) as exc:
        raise ValueError("Install the [ocr] extra and English data in this environment.") from exc
    require(api is not None, "OCR unavailable")


async def run(case, cache, fetch=False):
    """Exercise both tools. Count every explicit worker stop on either call."""
    check_ocr()
    fingerprint = reader_hash()
    info = {
        "transport": "stdio",
        "reader_sha256": fingerprint,
        "reader_commit": READERS.get(fingerprint),
    }
    if case == "stops":
        # Select the original 88 affected inputs independent of the installed
        # reader. Do not substitute successful retries into any initial panel.
        result = await retry.retry(compare.FINAL, cache, fetch)
        result = {**info, "selection": result["reader"], "sets": result["sets"]}
    else:
        manifest = REFERENCES[case.partition("_")[0]]
        lock = scan.nh.digest(manifest.read_bytes().replace(b"\r\n", b"\n"))
        server = StdioServerParameters(
            command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
        )
        async with Client(server, read_timeout_seconds=95) as client:
            measured = await scan.check.measure(
                client,
                case,
                cache,
                fetch,
                sample=samples(case, cache, fetch),
                extras=scan.extras,
            )
        rows = measured["rows"]
        panel = {"summary": scan.summary(rows), "rows": rows}
        print(case, panel["summary"], flush=True)
        require(
            scan.nh.digest(manifest.read_bytes().replace(b"\r\n", b"\n")) == lock,
            "Reference changed during run",
        )
        result = {**info, "sources_sha256": {manifest.name: lock}, "sets": {case: panel}}
    require(reader_hash() == fingerprint, "Installed reader changed during the run")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=(*CASES, "stops"))
    parser.add_argument("--cache", type=Path, default=scan.nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true", help="Retrieve missing public PDFs")
    parser.add_argument("--out", type=Path, required=True, help="A new diagnostic receipt")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new receipt path.")
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    result = asyncio.run(run(args.case, args.cache, args.fetch))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, sort_keys=True, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
