"""Replay locked bridge sets, including pinned over-limit conversions.

Check a new sheet locally with each installed reader. Each test exercises both
ordinary tools through stdio. The reserve includes 20 UK sheets and 10 US
controls. The monochrome stress test omits the one sheet already converted.
The holdout has 36 UK bridge sheets plus eight status controls. The archive
reader has 57 further UK bridge sheets and nine controls. The illustrations
form an additional dimension-only test on 21 pages. The final independent
batch includes culverts, bridge options and historic repair sheets.
The microfilm study scores UK sheets separately from imperial controls.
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
HOLDOUT = bridge.compare.PUBLIC / "bridge-holdout-2026-12-27.json"
HOLDOUT_LOCK = "801a0dbb7ac4aedc930d274288cc41a5f32641fbc18714d791d20bd681d05a91"
FINAL = ("holdout21", "holdout21_mono")
BASELINE = "45b0d93501cc2feee3660ff45d8c238df1624b045a026f7904c46cdccbfd7e7d"
PROOF_PATH = bridge.compare.PUBLIC / "bridge-proof-2026-12-28.json"
PROOF_LOCK = "5bea07382d17d788e2fdcc4e0716b8a40eddc618de2fde7f9889722c1f62c654"
PROOF = ("proof", "proof_mono")
FIGURE_PATH = bridge.compare.PUBLIC / "bridge-figures-2026-12-28.json"
FIGURE_LOCK = "1a4d0e37bd50a37c120c983d88eb2d68e85ef22fca4186ea8a2bbb83428c0084"
FIGURES = ("figures",)
LATE_PATH = bridge.compare.PUBLIC / "bridge-late-2026-12-28.json"
LATE_LOCK = "a44a1185ab0815e8713959d22e414dc5d3498c555e9322b99803565be8fd9de7"
LATE = ("late",)
TRIAL_PATH = bridge.compare.PUBLIC / "bridge-trial-2026-12-28.json"
TRIAL_LOCK = "bc1d1f19f7fb21bd5f4d8149860e4ab1d38c9195e33c2378074d860bc489392a"
TRIAL = ("trial27",)
FILM_PATH = bridge.compare.PUBLIC / "bridge-film-2026-12-28.json"
FILM_LOCK = "1f43db6303df5ca4b51c7aca4f2b28c7eb2c12ee4ab648458a32742e41c578fa"
FILM = ("film28",)
ALL = (*CASES, *FINAL, *PROOF, *FIGURES, *LATE, *TRIAL, *FILM)
FINAL_HOSTS = HOSTS | {"democracy.sholland.gov.uk", "www.northumberland.gov.uk"}
PROOF_HOSTS = FINAL_HOSTS | {
    "www.otleytowncouncil.gov.uk",
    "www.valeofglamorgan.gov.uk",
    "n-somerset.gov.uk",
}


def hosts_for(case):
    if case in FILM:
        return {
            "nsip-documents.planninginspectorate.gov.uk",
            "www.essexhighways.org",
            "dotd.la.gov",
        }
    if case in TRIAL:
        return {"nsip-documents.planninginspectorate.gov.uk", "www.transport.gov.scot"}
    if case in LATE:
        return {
            "www.essexhighways.org",
            "www.bridgend.gov.uk",
            "www.lincolnshire.gov.uk",
            "planningexplorer.barnsley.gov.uk",
            "www.calderdale.gov.uk",
            "assets.publishing.service.gov.uk",
            "www.transport.gov.scot",
            "nsip-documents.planninginspectorate.gov.uk",
        }
    if case in FIGURES:
        return {"scottwilsonscotlandhistory.co.uk", "www.trl.co.uk", "foi.theforthbridges.org"}
    if case in PROOF:
        return PROOF_HOSTS
    return FINAL_HOSTS if case in FINAL else HOSTS


def reference(case):
    require(case in ALL, "Unknown reserve case")
    if case in FILM:
        return FILM_PATH, FILM_LOCK
    if case in TRIAL:
        return TRIAL_PATH, TRIAL_LOCK
    if case in LATE:
        return LATE_PATH, LATE_LOCK
    if case in FIGURES:
        return FIGURE_PATH, FIGURE_LOCK
    if case in PROOF:
        return PROOF_PATH, PROOF_LOCK
    return (HOLDOUT, HOLDOUT_LOCK) if case in FINAL else (RESERVE, LOCK)


def manifest(case="reserve"):
    path, lock = reference(case)
    data = path.read_bytes().replace(b"\r\n", b"\n")
    require(nh.digest(data) == lock, "Changed reference sheets")
    return json.loads(data)


def targets(case):
    return {
        name: r
        for name, r in manifest(case)["targets"].items()
        if not case.endswith("_mono") or "mono_sha256" in r
    }


def samples(case, cache, fetch=False):
    spec = manifest(case)
    refs = targets(case)
    hosts = hosts_for(case)
    yield from pinned_samples(case, cache / bridge.CACHE, fetch, spec, refs, hosts)


def pinned_samples(case, cache, fetch, spec, refs, hosts):
    """Verify the source, isolated page and any predeclared raster conversion."""
    for key, original in nh.iter_inputs(spec, cache, fetch, hosts=hosts, max_bytes=48 * 1024**2):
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
                elif case.endswith("_mono"):
                    require(nh.digest(data) == expected, f"Changed sheet for {name}")
                    data, ref = scan.scanned_copy(data, ref, "mono")
                    expected = ref["mono_sha256"]
                require(len(data) <= nh.MAX_PDF and nh.digest(data) == expected, f"Changed {name}")
                yield name, data, ref


def identity():
    signature = bridge.reader_hash()
    if signature == update.SPANS_READER:
        return update.identity(spans=True)
    if signature == update.CORRIDORS_READER:
        return update.identity(corridors=True)
    if signature == update.CARRIAGEWAYS_READER:
        return update.identity(carriageways=True)
    if signature == update.OVERPRINTS_READER:
        return update.identity(overprints=True)
    if signature == update.OPENINGS_READER:
        return update.identity(openings=True)
    if signature == update.CAPTIONS_READER:
        return update.identity(captions=True)
    if signature == update.ELEVATIONS_READER:
        return update.identity(elevations=True)
    if signature == update.PROFILES_READER:
        return update.identity(profiles=True)
    if signature == update.SECTIONS_READER:
        return update.identity(sections=True)
    if signature == update.SHEETS_READER:
        return update.identity(sheets=True)
    if signature == update.MICROFILM_READER:
        return update.identity(microfilm=True)
    if signature == update.HISTORICAL_READER:
        return update.identity(historical=True)
    if signature == update.FALLBACK_READER:
        return update.identity(fallback=True)
    if signature == update.CURRENT_READER:
        return update.identity(current=True)
    if signature == update.RELEASE_READER:
        return update.identity(release=True)
    if signature == update.READER:
        return update.identity()
    require(signature in bridge.READERS, "Unexpected installed reader")
    return {"reader_sha256": signature, "reader_commit": bridge.READERS[signature]}


async def run(case, cache, fetch=False):
    bridge.check_ocr()
    version = identity()
    path, lock = reference(case)
    if case in FINAL:
        require(
            version["reader_sha256"]
            in {
                update.RELEASE_READER,
                update.CURRENT_READER,
                update.FALLBACK_READER,
                update.HISTORICAL_READER,
                update.MICROFILM_READER,
                update.SHEETS_READER,
                update.SECTIONS_READER,
                update.PROFILES_READER,
                update.ELEVATIONS_READER,
                update.SPANS_READER,
                update.CORRIDORS_READER,
                update.CARRIAGEWAYS_READER,
                update.OVERPRINTS_READER,
                update.OPENINGS_READER,
                update.CAPTIONS_READER,
                BASELINE,
            },
            "Use the pre-study, full replay or archive reader for the holdout",
        )
    if case in FILM:
        require(
            version["reader_sha256"]
            in {
                update.MICROFILM_READER,
                update.SHEETS_READER,
                update.SECTIONS_READER,
                update.PROFILES_READER,
                update.ELEVATIONS_READER,
                update.SPANS_READER,
                update.CORRIDORS_READER,
                update.CARRIAGEWAYS_READER,
                update.OVERPRINTS_READER,
                update.OPENINGS_READER,
                update.CAPTIONS_READER,
                BASELINE,
            },
            "Use the pre-study, microfilm or sheet reader for the film sample",
        )
    if case in TRIAL:
        require(
            version["reader_sha256"]
            in {
                update.HISTORICAL_READER,
                update.MICROFILM_READER,
                update.SHEETS_READER,
                update.SECTIONS_READER,
                update.PROFILES_READER,
                update.ELEVATIONS_READER,
                update.SPANS_READER,
                update.CORRIDORS_READER,
                update.CARRIAGEWAYS_READER,
                update.OVERPRINTS_READER,
                update.OPENINGS_READER,
                update.CAPTIONS_READER,
                BASELINE,
            },
            "Use the pre-study, historic drawings or microfilm reader for the trial",
        )
    if case in LATE:
        require(
            version["reader_sha256"]
            in {
                update.FALLBACK_READER,
                update.HISTORICAL_READER,
                update.MICROFILM_READER,
                update.SHEETS_READER,
                update.SECTIONS_READER,
                update.PROFILES_READER,
                update.ELEVATIONS_READER,
                update.SPANS_READER,
                update.CORRIDORS_READER,
                update.CARRIAGEWAYS_READER,
                update.OVERPRINTS_READER,
                update.OPENINGS_READER,
                update.CAPTIONS_READER,
                BASELINE,
            },
            "Use the pre-study, faint scan, historic drawings or microfilm reader for these sheets",
        )
    if case in (*PROOF, *FIGURES):
        require(
            version["reader_sha256"]
            in {
                update.CURRENT_READER,
                update.FALLBACK_READER,
                update.HISTORICAL_READER,
                update.MICROFILM_READER,
                update.SHEETS_READER,
                update.SECTIONS_READER,
                update.PROFILES_READER,
                update.ELEVATIONS_READER,
                update.SPANS_READER,
                update.CORRIDORS_READER,
                update.CARRIAGEWAYS_READER,
                update.OVERPRINTS_READER,
                update.OPENINGS_READER,
                update.CAPTIONS_READER,
                BASELINE,
            },
            "Use the pre-study or archive reader for the last sample",
        )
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
        "sources_sha256": {path.name: lock},
        "sets": {case: {"summary": scan.summary(rows), "rows": rows}},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", choices=ALL, nargs="+")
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
