"""Paired check for small drawings in public reports. No downloads by default."""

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
    from . import check_bridge_reserve as reserve
else:
    import check_bridge_reserve as reserve

nh, scan = reserve.nh, reserve.scan
REFERENCE = reserve.bridge.compare.PUBLIC / "bridge-insets-2026-12-28.json"
LOCK = "93514a8c1c5deecab89accb42d4852684f82f398ec8b50846ded2dc7b505c589"
RAIL = reserve.bridge.compare.PUBLIC / "bridge-rail-2026-12-28.json"
RAIL_LOCK = "1916f348c57f12ccc2a1aaa33dfb4a0415be587989f8d7bf4eb96ee8df6f5df2"
FIGURES = reserve.bridge.compare.PUBLIC / "bridge-rail-figures-2026-12-28.json"
FIGURES_LOCK = "8f7b5de35ac17d50bdf2c1f007bc98d2263f064e72a0a11d7d111e2b8f01804a"
RECORDS = reserve.bridge.compare.PUBLIC / "bridge-records-2026-12-28.json"
RECORDS_LOCK = "1b7802cdc2c5de32335b325dabdd4990995626cc1d616cb09f03c8cee9e9b67a"
ADDENDUM = reserve.bridge.compare.PUBLIC / "bridge-addendum-2026-12-28.json"
ADDENDUM_LOCK = "cdbf461511961426740336a36cfd0361c1838f88510c14a391a86dc781188932"
PLOTS = reserve.bridge.compare.PUBLIC / "bridge-plots-2026-12-28.json"
PLOTS_LOCK = "4b2986b4433679a615a4ccbdc410ce314e5afccb236f596e5814cf51b8ca9b05"
HOSTS = {
    "www.transport.gov.scot",
    "www.valeofglamorgan.gov.uk",
    "assets.publishing.service.gov.uk",
    "planning.warwickshire.gov.uk",
    "www.gloucestershire.gov.uk",
    "eastcambs.gov.uk",
    "www.gov.scot",
    "www.hie.co.uk",
    "nationalhighways.disclosurelog.co.uk",
    "aberdeenshire.moderngov.co.uk",
    "her.york.gov.uk",
    "www.nelincs.gov.uk",
    "nzta.govt.nz",
    "www.nzta.govt.nz",
}


def source(rail=False, figures=False, records=False, addendum=False, plots=False):
    nh.require(sum((rail, figures, records, addendum, plots)) <= 1, "Select one sample")
    if plots:
        return PLOTS, PLOTS_LOCK
    if addendum:
        return ADDENDUM, ADDENDUM_LOCK
    if records:
        return RECORDS, RECORDS_LOCK
    if figures:
        return FIGURES, FIGURES_LOCK
    return (RAIL, RAIL_LOCK) if rail else (REFERENCE, LOCK)


def manifest(rail=False, figures=False, records=False, addendum=False, plots=False):
    path, lock = source(rail, figures, records, addendum, plots)
    data = path.read_bytes().replace(b"\r\n", b"\n")
    nh.require(nh.digest(data) == lock, "Different reference drawings")
    return json.loads(data)


def samples(spec, root, fetch):
    for key, original in nh.iter_inputs(
        spec, root / reserve.bridge.CACHE, fetch, hosts=HOSTS, max_bytes=48 * 1024**2
    ):
        info = spec["files"][key]
        with pypdf.PdfReader(io.BytesIO(original)) as reader:
            nh.require(len(reader.pages) == info["total"], "Different page count")
            for number in info["pages"]:
                name = f"{key}@{number}"
                ref = spec["targets"][name]
                writer = pypdf.PdfWriter()
                writer.add_page(reader.pages[number - 1])
                data = nh.write_pdf(writer)
                nh.require(
                    len(data) <= nh.MAX_PDF and nh.digest(data) == ref["sheet_sha256"],
                    f"Different sheet for {name}",
                )
                yield name, data, ref


def grade(rows, spec):
    """A blurred ID or unclear status cannot earn either a correct or a wrong label."""
    nh.require(rows.keys() == spec["targets"].keys(), "Incomplete trial")
    for name, row in rows.items():
        ref = spec["targets"][name]
        nh.require(row["sha256"] == ref["sheet_sha256"], "Mismatched sheet")
        score = row["score"]
        skipped = ref.get("ungraded", ())
        if skipped:
            score.pop("pair", None)
            # Keep candidate presence for later review. Never publish raw OCR.
            row["ungraded_candidates"] = [
                key for key in skipped if score.pop(key) not in ("unresolved", "blank", "negative")
            ]
    return {
        "pages": len(rows),
        "stopped": sum(r["status"] == "stopped" for r in rows.values()),
        "queries_returned": sum(bool(r["queries"]) for r in rows.values()),
        "titles": scan.check.summarize(rows),
        "positions": sum(len(r["targets"]) for r in rows.values()),
        "matched": sum(t["located"] == "correct" for r in rows.values() for t in r["targets"]),
        "readings": sum(len(r["readings"]) for r in rows.values()),
        "history_located": sum(bool(r.get("history_matches")) for r in rows.values()),
    }


async def run(
    root, fetch=False, rail=False, figures=False, records=False, addendum=False, plots=False
):
    reserve.bridge.check_ocr()
    version = reserve.identity()
    nh.require(
        version["reader_sha256"] in (reserve.BASELINE, reserve.update.MICROFILM_READER),
        "Use the pre-study or microfilm reader",
    )
    path, lock = source(rail, figures, records, addendum, plots)
    spec = manifest(rail, figures, records, addendum, plots)
    name = (
        "plots"
        if plots
        else "addendum"
        if addendum
        else "records"
        if records
        else ("diagrams" if figures else "rail" if rail else "insets")
    )
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=95) as client:
        panel = await scan.check.measure(
            client,
            name,
            root,
            fetch,
            sample=samples(spec, root, fetch),
            extras=scan.extras,
        )
    nh.require(reserve.identity() == version, "Reader changed")
    rows = panel["rows"]
    return {
        **version,
        "sources_sha256": {path.name: lock},
        "transport": "stdio",
        "summary": grade(rows, spec),
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--rail", action="store_true", help="Use the second, railway sample")
    choice.add_argument("--records", action="store_true", help="Use UK and NZ archive controls")
    choice.add_argument("--addendum", action="store_true", help="Use the 28 further drawing pages")
    choice.add_argument(
        "--plots", action="store_true", help="Use all 27 scheme assessment drawings"
    )
    choice.add_argument(
        "--diagrams", action="store_true", help="Use the 22 further survey drawings"
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Supply an unused output path.")
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    results = asyncio.run(
        run(
            args.cache,
            args.fetch,
            args.rail,
            args.diagrams,
            args.records,
            args.addendum,
            args.plots,
        )
    )
    print("After excluding ungraded fields", results["summary"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(results, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
