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
CURRENT = "ad161d8fb6ce3ce57cd9a5cd4de6ba0754f0eb1a"
CURRENT_READER = "ef89b955b9680e4bee34e070ca494ad57e38eea3c061ec4b6078ff10333f9289"
CURRENT_SUPPORT = "20a51223c2993c11017d3bd74e29173cf936b33b01a429306c906078f2f62333"
FALLBACK = "1814e4fab3080ae238d24170e57c4abc7ef9728d"
FALLBACK_READER = "81e1f9ddedc35fdadf41b18f5fbf80a13b332863a16909c151546f38daf2bb01"
HISTORICAL = "32508150fb63035a4252fbdbe073e4c7c48bc1b7"
HISTORICAL_READER = "0363a648fa5f624b4cd0af79bc2ce5684740fae3022185d5e4b38dce4893cffe"
MICROFILM = "4ce27e6f24c7f517313db627ae854c059b5b951e"
MICROFILM_READER = "9671590a30bb1ae365d2fe41caa2bef73080dd64a02c578ca03313261d0c08eb"
SHEETS = "cfecfea6958a8cb2e70d83d397475804e8e448f0"
SHEETS_READER = "4830a061df0bd30a3ccb41b6bfe64e2009f96cd0d7fe5154819d3fdd60d27134"
SECTIONS = "a02cd706bf29fcf560f7eff1557ee16faad9aec8"
SECTIONS_READER = "364b9613d75afb2f1383ad532a3e764dc77e0abe355966d9d54ec4904912d160"
PROFILES = "1edb3c62ab8bc2fa8a5433503962b319f465a183"
PROFILES_READER = "9e127e53cb57f3aaf48590888c692a4992f953c50c6b94fff58d18d3b32494e4"
ELEVATIONS = "f4998c59d272747a271e6f019d78c80d35740413"
ELEVATIONS_READER = "9d63f6d41b911c81e97adc8fcbe4fa37cdfa250829ef85f5b5d49abc6a711dd9"
SPANS = "78477258e685861323681978f509b98d37d528ed"
CORRIDORS = "5b9791c8399301ca26b5537825fb1ab8212134c2"
SPANS_READER = "b43034aefd5a910541d0b6c3d83f4f9c859e832d557e00e794124e6e54063d84"
CORRIDORS_READER = "01175cc858e131117fb5dbd61de03f13bb3e829dc1e2811e520d4571ae415b1e"
CARRIAGEWAYS = "96fece8aee7417ebb9a9e88eb34ac0786812095c"
CARRIAGEWAYS_READER = "a4729ad56adad13169536f2c4de7c4cc6e2ee82da611f8a61cd9bba2e38a1dc9"
OVERPRINTS = "86bfd5a7b4de7fcbeb855c4db3a18213689c5da9"
OVERPRINTS_READER = "7ec9627d40f0a9b8b98517ea78a89b56849b66eb55457cb1fe9d4da9211776ad"
CAPTIONS = "74664ab3bb77b6d1b89555202c7c52dbffaa0090"
CAPTIONS_READER = "0d3dcbb8a273e565d45d017da32492c8360db71976f743b46f5c01e86433211c"
OPENINGS = "8a230fe203430fa9aebbffe294fa1ee593027fe6"
OPENINGS_READER = "9a3d81b9a5927b31bdd400305252b03fd251f2e4174e9221d8cf93766756cba6"
FOOTER = "6fefa05da9274ab599b72298fa3b4f6059158113bfd5371653251f005a25c55d"
STANDARD = ("lines", "lines_mono", "extension", "extension_mono")
HISTORY = (*scan.HIGHWAY_SETS, *scan.STRUCTURE_SETS, "stamps", "supplement", "transfer")
CASES = (*HISTORY, *bridge.CASES, *STANDARD, "stops")


def identity(
    *,
    release=False,
    current=False,
    fallback=False,
    historical=False,
    microfilm=False,
    sheets=False,
    sections=False,
    profiles=False,
    elevations=False,
    spans=False,
    corridors=False,
    carriageways=False,
    overprints=False,
    openings=False,
    captions=False,
):
    """The automatic path now shares the line and cell readers with the cross-check."""
    expected, revision = (RELEASE_READER, RELEASE) if release else (READER, REVISION)
    require(
        sum(
            (
                current,
                release,
                fallback,
                historical,
                microfilm,
                sheets,
                sections,
                profiles,
                elevations,
                spans,
                corridors,
                carriageways,
                overprints,
                openings,
                captions,
            )
        )
        <= 1,
        "Choose one reader",
    )
    if current:
        expected, revision = CURRENT_READER, CURRENT
    if fallback:
        expected, revision = FALLBACK_READER, FALLBACK
    if historical:
        expected, revision = HISTORICAL_READER, HISTORICAL
    if microfilm:
        expected, revision = MICROFILM_READER, MICROFILM
    if (
        sheets
        or sections
        or profiles
        or elevations
        or spans
        or corridors
        or carriageways
        or overprints
        or openings
        or captions
    ):
        from uk_data_mcp import _archive_worker

        expected, revision = (SECTIONS_READER, SECTIONS) if sections else (SHEETS_READER, SHEETS)
        if profiles:
            expected, revision = PROFILES_READER, PROFILES
        if elevations:
            expected, revision = ELEVATIONS_READER, ELEVATIONS
        if spans:
            expected, revision = SPANS_READER, SPANS
        if corridors:
            expected, revision = CORRIDORS_READER, CORRIDORS
        if carriageways:
            expected, revision = CARRIAGEWAYS_READER, CARRIAGEWAYS
        if overprints:
            expected, revision = OVERPRINTS_READER, OVERPRINTS
        if openings:
            expected, revision = OPENINGS_READER, OPENINGS
        if captions:
            expected, revision = CAPTIONS_READER, CAPTIONS
        content = Path(_archive_worker.__file__).read_bytes().replace(b"\r\n", b"\n")
        require(scan.nh.digest(content) == FOOTER, "Changed sheet footer reader")
    support = (
        CURRENT_SUPPORT
        if current
        or fallback
        or historical
        or microfilm
        or sheets
        or sections
        or profiles
        or elevations
        or spans
        or corridors
        or carriageways
        or overprints
        or openings
        or captions
        else SUPPORT
    )
    require(bridge.reader_hash() == expected, "Use the pinned automatic reader")
    require(lines.crosscheck_hash() == support, "Changed supporting OCR modules")
    return {"reader_commit": revision, "reader_sha256": expected, "support_sha256": support}


async def run(
    case,
    cache,
    fetch=False,
    *,
    release=False,
    current=False,
    fallback=False,
    historical=False,
    microfilm=False,
    sheets=False,
    sections=False,
    profiles=False,
    elevations=False,
    spans=False,
    corridors=False,
    carriageways=False,
    overprints=False,
    openings=False,
    captions=False,
):
    require(case in CASES, "Unknown reader check")
    selected = dict(
        release=release,
        current=current,
        fallback=fallback,
        historical=historical,
        microfilm=microfilm,
        sheets=sheets,
        sections=sections,
        profiles=profiles,
        elevations=elevations,
        spans=spans,
        corridors=corridors,
        carriageways=carriageways,
        overprints=overprints,
        openings=openings,
        captions=captions,
    )
    version = identity(**selected)
    if case in STANDARD:
        result = await lines.run(case, cache, fetch, standard=True)
        require(result.pop("crosscheck_sha256") is None, "Unexpected supplementary pass")
    elif case in HISTORY:
        bridge.check_ocr()
        result = await scan.run(SimpleNamespace(sets=[case], cache=cache, fetch=fetch))
    else:
        result = await bridge.run(case, cache, fetch)
    require(identity(**selected) == version, "Reader changed during replay")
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
    stage = p.add_mutually_exclusive_group()
    stage.add_argument("--release", action="store_true", help="Require the full replay reader")
    stage.add_argument("--current", action="store_true", help="Require the archive reader")
    stage.add_argument("--microfilm", action="store_true", help="Require the microfilm reader")
    stage.add_argument("--sheets", action="store_true", help="Require the sheet and section reader")
    stage.add_argument("--spans", action="store_true", help="Require the span label reader")
    stage.add_argument("--corridors", action="store_true", help="Require the road section reader")
    stage.add_argument(
        "--overprints",
        action="store_true",
        help="Require the overprinted section and component reader",
    )
    stage.add_argument(
        "--captions", action="store_true", help="Require the section captions and split grid reader"
    )
    stage.add_argument(
        "--openings", action="store_true", help="Require the opening and mixed title panel reader"
    )
    stage.add_argument(
        "--carriageways", action="store_true", help="Require the traffic and scanned section reader"
    )
    stage.add_argument("--elevations", action="store_true", help="Require the elevation reader")
    stage.add_argument("--profiles", action="store_true", help="Require the plotted profile reader")
    stage.add_argument(
        "--sections", action="store_true", help="Require the revised section and panel reader"
    )
    stage.add_argument(
        "--historical", action="store_true", help="Require the historic drawings reader"
    )
    stage.add_argument("--fallback", action="store_true", help="Require the faint scan reader")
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
        report = asyncio.run(
            run(
                case,
                options.cache,
                options.fetch,
                release=options.release,
                current=options.current,
                fallback=options.fallback,
                historical=options.historical,
                microfilm=options.microfilm,
                sheets=options.sheets,
                sections=options.sections,
                profiles=options.profiles,
                elevations=options.elevations,
                spans=options.spans,
                corridors=options.corridors,
                carriageways=options.carriageways,
                overprints=options.overprints,
                openings=options.openings,
                captions=options.captions,
            )
        )
        with (options.out / f"{case}.json").open("x", encoding="utf-8", newline="\n") as out:
            json.dump(report, out, indent=2, sort_keys=True)
            out.write("\n")


if __name__ == "__main__":
    main()
