"""Repeat stopped public drawing checks one at a time, keeping the first run intact.

Run after the other replays finish. The default reads the cached publisher files
only. Keep all receipts, including these diagnostics, separate from the sources.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

if __package__:
    from . import compare_scan_review as compare
else:
    import compare_scan_review as compare

scan = compare.scan
require = compare.require


def inputs(case, old, cache, fetch):
    """Recreate only the affected pages. Validate each hash before calling the tool."""
    if case in scan.PANEL_SOURCES and case not in {"a38", "detail"}:
        manifest, folder = scan.PANEL_SOURCES[case]
        spec = compare.read(manifest)
        selected = {}
        for key in old:
            selected.setdefault(key.partition("@")[0], []).append((key, spec["targets"][key]))
        files = {k: spec["files"][k] for k in selected}
        for name, raw in scan.nh.iter_inputs(
            {"files": files}, cache / folder, fetch, hosts=scan.HOSTS, max_bytes=48 * 1024**2
        ):
            for key, data, ref in scan.check._sheets_in_file(
                case, files[name], selected[name], raw
            ):
                render = case.split("_", 1)[-1]
                if render in scan.RENDERS:
                    data, ref = scan.scanned_copy(data, ref, render)
                require(scan.nh.digest(data) == old[key]["sha256"], f"Input changed for {key}")
                yield key, data, ref
    else:
        for key, data, ref in scan.samples(case, cache, fetch):
            if key in old:
                require(scan.nh.digest(data) == old[key]["sha256"], f"Input changed for {key}")
                yield key, data, ref


async def retry(version, cache, fetch):
    cases = list(compare.failed_inputs(version))
    result = {"transport": "stdio", "reader": version, "sets": {}}
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    if cases:
        async with Client(server, read_timeout_seconds=95) as client:
            for case, old, _, _ in cases:
                panel = await scan.check.measure(
                    client,
                    case,
                    cache,
                    fetch,
                    sample=inputs(case, old, cache, fetch),
                    extras=scan.extras,
                )
                rows = panel["rows"]
                print(case, compare.stop_counts(old, rows), flush=True)
                result["sets"][case] = rows
    compare.verify_retries(result, version)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=scan.nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true", help="Fetch missing public files")
    parser.add_argument(
        "--reader",
        choices=("before", compare.FINAL),
        default=compare.FINAL,
        help="Select receipts matching the reader installed in this environment",
    )
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--out", type=Path, help="Run the diagnostic and save a new file")
    options.add_argument("--verify", type=Path, help="Recount a saved diagnostic offline")
    args = parser.parse_args()
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    if args.verify:
        print(json.dumps(compare.verify_retries(compare.read(args.verify), args.reader), indent=2))
        return
    if args.out.exists():
        parser.error("Choose a new path for the diagnostic receipt.")
    result = asyncio.run(retry(args.reader, args.cache, args.fetch))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8", newline="\n") as f:
        json.dump(result, f, sort_keys=True, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
