"""Run both automatic Groundwork tools against fixed field drawings, one page at a time.

Use the checkout containing these scripts with either installed reader. Input
files stay in the local cache. Outputs retain scores, digests, located numbers
and issue codes. No document, name, title transcription or preview is saved.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path
from urllib.parse import urlsplit

from mcp import Client, StdioServerParameters

if __package__:
    from . import compare_bridge_update as scoring
    from . import run_bridge_benchmark as runner
else:
    import compare_bridge_update as scoring
    import run_bridge_benchmark as runner

reserve, scan, require = scoring.reserve, scoring.scan, scoring.require
nh = scan.nh
CACHE = "bridge-field-20261229"
SOURCE = "nsip-documents.planninginspectorate.gov.uk"
HOSTS = {
    "lockissuesheets": {"nationalhighways.citizenspace.com"},
    "lockcarriageways": {"nationalhighways.citizenspace.com"},
    "lockalignments": {"nationalhighways.citizenspace.com"},
    "lockchainage": {"nationalhighways.citizenspace.com"},
    "lockalternatives": {"nationalhighways.citizenspace.com"},
    "lockoptions": {"nationalhighways.citizenspace.com"},
    "field": {SOURCE, "councildecisions.bury.gov.uk", "planningregister.cherwell.gov.uk"},
    "works": {SOURCE},
    "redraw": {SOURCE, "www.westofengland-ca.gov.uk"},
    "plates": {
        "www.rctcbc.gov.uk",
        "councillors.herefordshire.gov.uk",
        "www.transport.gov.scot",
        "www.wolverhampton.gov.uk",
    },
    "firstlook": {SOURCE},
    "approach": {SOURCE, "www.warrington.gov.uk", "www.infrastructure-ni.gov.uk"},
    "viaduct": {"www.milton-keynes.gov.uk", "www.warrington.gov.uk"},
    "tender": {"democracy.kent.gov.uk", "planning.welhat.gov.uk"},
    "record": {"www.queenelizabetholympicpark.co.uk", "powys.moderngov.co.uk"},
    "roadwork": {SOURCE},
    "shared": {SOURCE},
    "railway": {"nationalhighways.disclosurelog.co.uk"},
    "ferry": {"dot.alaska.gov"},
    "lockeast": {SOURCE},
    "locknorth": {SOURCE},
    "lockstatus": {"foi.tfl.gov.uk", "gloucester.gov.uk", "planning.redcar-cleveland.gov.uk"},
    "lockthames": {SOURCE},
    "lockroutes": {SOURCE},
    "locknewark": {SOURCE},
    "lockclearance": {SOURCE},
    "locklinks": {SOURCE},
    "lockprofiles": {SOURCE},
    "lockfigures": {SOURCE},
    "locknewplans": {SOURCE},
    "lockstation": {SOURCE},
    "lockopen": {"www.transport.gov.scot"},
    "lockclass": {SOURCE},
    "lockappendix": {SOURCE},
    "locka5": {"www.pacni.gov.uk"},
    "locka7": {"www.transport.gov.scot"},
    "locksubways": {"www.transport.gov.scot"},
    "lockrural": {"www.transport.gov.scot"},
    "lockthick": {"nationalhighways.citizenspace.com"},
    "lockbores": {"nationalhighways.citizenspace.com"},
    "lockarun": {"nationalhighways.citizenspace.com"},
    "locklimits": {
        "next.shropshire.gov.uk",
        "www.bracknell-forest.gov.uk",
        "www.transport.gov.scot",
    },
    "lockviaduct": {"www.transport.gov.scot"},
    "lockregional": {
        "consultations.southglos.gov.uk",
        "www.bathnes.gov.uk",
        "www.daera-ni.gov.uk",
        "www.shropshire.gov.uk",
    },
    "lockwording": {
        SOURCE,
        "planning.redcar-cleveland.gov.uk",
        "planning.welhat.gov.uk",
        "planningregister.cherwell.gov.uk",
    },
    "lockland": {SOURCE},
    "lockpiffs": {SOURCE},
    "lockgrove": {SOURCE},
    "lockspitals": {SOURCE},
    "lockjunctions": {SOURCE},
    "lockchelt": {SOURCE},
    "lockplatforms": {SOURCE},
    "lockinshes": {"www.transport.gov.scot"},
    "locknounits": {SOURCE, "www.nottinghamshire.gov.uk"},
    "lockarrange": {SOURCE},
    "lockstrips": {SOURCE},
    "lockmark": {
        "www.queenelizabetholympicpark.co.uk",
        "www.north-herts.gov.uk",
        "planningregister.cherwell.gov.uk",
        "www.wandsworth.gov.uk",
    },
    "lockcrossing": {SOURCE},
    "locktitle": {SOURCE, "assets.publishing.service.gov.uk"},
    "lockdetail": {
        "www.gov.wales",
        "www.bridgend.gov.uk",
        "www.nottinghamshire.gov.uk",
        "www.southderbyshire.gov.uk",
        "www.stalbans.gov.uk",
        "planning.redcar-cleveland.gov.uk",
        "www.transport.gov.scot",
    },
    "locklong": {SOURCE},
    "lockroad": {SOURCE},
    "lockroute": {SOURCE},
    "lockcivil": {
        SOURCE,
        "planningregister.cherwell.gov.uk",
        "planning.welhat.gov.uk",
        "www.daera-ni.gov.uk",
        "www.guildford.gov.uk",
        "planning.redcar-cleveland.gov.uk",
        "www.valeofglamorgan.gov.uk",
    },
}
LOCKS = {
    "lockissuesheets": "1cb01cdf4fcf22dbd0d86747e8af14dc0d66136e068d6aabc56f77333abb0a1e",
    "lockcarriageways": "af152bf4c7a92725ef644240ea6408386de91dd8d4a21ac26efa4c52be0de6d7",
    "lockalignments": "1444067c20fe12955dd3a8a8e542c97b92f10dd6b9c9d31d6a3f7f2e2d6284ba",
    "lockchainage": "397a70144c28bbc0c09f4b785c9eb8e2a25724f47f11d18ed5e62d1d898e9c30",
    "lockalternatives": "e643f003e7032ca946cd9fee0819d8e01264db5e2f61d12bdd2ac4abe9796630",
    "lockoptions": "1badb22633927ff45bf7b15c6704fd79f64ff76ef0cb4fd0172994e5be5d72bc",
    "lockspitals": "51d16f0de0f0450c0978163c0a47e79178a94a0d44f930b905ba3c1f1030e428",
    "lockjunctions": "7ed1cb83684c8e447d406853bc9e1c0663d6c2709c06ff07c2b13f68598d0b4b",
    "lockchelt": "e4679f3d6337c2e6df9aa99d0f2c86219fc5d8f00f42f300412f68d203f14698",
    "lockplatforms": "2fe24b20f1c374f63984450f6d7a480dc2dfdf6567d11238a996ebfd3cc9bcf6",
    "lockinshes": "d812ff98076f22fec67338f6a29af4f7183ac6745c6b3a6934baa0f33e19761e",
    "lockopen": "39f94854eae499ebc8ae9aef9b85fb19b1b28f980ab0ff649499d14d5350b217",
    "locklimits": "f6cd88c33968a5ea741b08fb0e8bca3c01c124b283596ba3062c9fbb224957b9",
    "lockstation": "7daa47588992fce4ff2a361e40ef80165b2029ec06d088696d2fc7ed4faf7e4f",
    "lockclass": "29b4a95ac268ed63453a8ceeb99139ca8393f43e8616a73ba75d8d6f5d771a1d",
    "lockappendix": "d23f83686f80a78482c14e7d1ff8eba00f71a5de38d1eea1fb3162b50d6de1da",
    "locka5": "2cadd1e9c17659d1da32e71f10a57af3cf648213c40f79f35f61f490b8271164",
    "locka7": "97307050946f0081b47fdfcc1f3b6192943625261077531f28992a46b3c5a092",
    "locksubways": "28527702e9144d92827d58d444bc3750eb8997f0f40beafcd41d228040054964",
    "lockrural": "991902d483cf88fe61ceb9e6ffd327d3cd62b8833848f2448a4300c2adb838ab",
    "lockthick": "26496ba5700afa0a331d9a953e905248aec29643dc09616113fa4e722518c272",
    "lockbores": "faa555a21d6a895195d238f14d55f926f8d412a77dfbb37d635831a6cf595988",
    "lockarun": "09e3f03845732e36871427001432d7af97cdce9de827662666e8e8ccfcf9ab41",
    "locknewplans": "3f0e7c78fe3111e7de2a8702e74b1ea30efa9e42d4fa978cf8e88f5e700bea96",
    "locknounits": "f33801372ca5e0e2af87dd27d64067e1c1cbde98b59dd7a8e515ebed677b353f",
    "lockeast": "d109179f851777f71076b9f363f70a869d400b73511f5672044b0b4532f62c17",
    "locknorth": "62278a2ef829924a93ae3ac081d41350d096695096e109a500c9b51e5bd30318",
    "lockstatus": "3705292d28d3496b800f6d1b9b4423bfb9f919d97d67ed9f96616ad8d3816741",
    "lockthames": "dd91fd319b746169f1f3a3896ee51800a9702de52f56a03d4135ab952fe327e4",
    "lockroutes": "d32f687f8ef22bbc815d40f825e2817f2316642c03b9e9b53b0fafd1fabb1c10",
    "locknewark": "2289b50b4bdeb75b6f3aaec9daa3a6163a1b7aa7a8d1ce289510952121c8eb98",
    "lockclearance": "09419cf1ebd70af5059a44dd26fcc985ffffbfc8ecf4398660ad37b62c2d6bc4",
    "locklinks": "a3243bded115ea77df4b7bff0f20a0daa35a24b618ee6a30a523622b110873c8",
    "lockprofiles": "79397e9c2c1047dc7f3d08f2a6733e07993a87e38ebe29e27f0f9c4bd0a1d5ba",
    "lockfigures": "a707e4a0cf79756824bdd80b3b0a3e9a60484793b980aded75bd268f2a6a92a3",
    "lockviaduct": "f5601958e9b4c1e2335ba169873507e199fea36ebf1dead1266aa16d07e56ab6",
    "lockregional": "e808a420edab8597bef28be3b16892225ca008eeb770e327f946fb0240d642ac",
    "lockwording": "d207d1dd699a7f8f0c04cadf54e89c2f05484abe6983b504d421e2384890ef9d",
    "lockland": "a3d5d0436936490cdaa53d22067a44086ed69a44c57d967d978a65eb617f0895",
    "lockpiffs": "20eb39a9864229eda1d8fbc6eca7cf79815861bb1d02c7259bfc2d96e8227091",
    "lockgrove": "bf2fe1218e5bf4a91a2a7b36579ac94d2bd756aca88ed53e9a8c3c1c168873ac",
    "lockarrange": "2ddcc7c7b64edfe50d3cc8ede6f34549825e49261913c37dd17a49fa6a2b74c0",
    "lockstrips": "85aae0b7560b6f792f037208e550561ac8ef675261d71d702352fa99f79a4017",
    "lockmark": "809853822768b67f25cd0d25748e6eb9d5e28f4119ae847e19b632752c5e6d0d",
    "lockcrossing": "013f9895321d10eb2f3311e3f7a8be83cb68ac67c0631d0cf8316689d2a09e65",
    "locktitle": "0d258ef68e4fcae28abd391202cd5ec515d509b35b895893ddb6183f9a5d2090",
    "lockdetail": "28b8433b802f3d468bf2bbf7f4f620ea16b7a9de13dc74ade1be0dd4c370f8a7",
    "lockroute": "d899ad4aea973bf271a65a46570ce0a577b31cd4a64e35c8899465cb880c0b66",
    "lockcivil": "54e329cd5cf00feb8bf40aa838d954b89472130b7ac2a8d4088245c77004118d",
    "locklong": "5b23dbc03219cac7a55ec2f9b64a84202b11d134a51bcb0ae4ca6e69961a4cfa",
    "lockroad": "5c7c800b5d815bc5c72fc5186a7669544bc91db68081409ca480b0b3ff8d6044",
    "field": "76d340d6f11daacb5feb28f1d0ac9512a933bcd6734ae6491688f3b79e98ca7d",
    "works": "64c32f14a21c0a2905bbf534a7496b75aa62570de3b238613b400d0202ed06a1",
    "redraw": "1de213e91d5d056a572968905bdb79abd78ee88217c4d92194b1b6f4bce4ac5d",
    "plates": "76f89b8bc4b45347462da9047ec86526e6b6c4620d25b396cd5da397a2689152",
    "firstlook": "27c9f157a0e2914bbc2f08b6c74d6b199ce9379bff2f80da96dd9f6fd7b79f9e",
    "approach": "59d9e40c450999117212cedeca29afa18b425d40d46f66b746989cf65b19ecc7",
    "viaduct": "8cf4107a48d7dc0209b4d5b19c1785ff64b1d43dc7188d18bb2e32ac373eae8e",
    "tender": "f339e74c433b49356e294c299eb57c306cde0cbf94b5ad4d23612bc6793dadab",
    "record": "dcb3dcc606e9de6b49ad4030941b39f2bb6a159a88d61cbc7b3be9171e78f517",
    "roadwork": "60e1f6d1b76d01c0fc70e4f67d6253dbf46fcaeec9e4ba2a09cf6629ee106bf3",
    "shared": "f75165158141ba500d65495286ba4f7e0191fe862a1541ae7be46719c3ef3663",
    "railway": "733bf8f137cc6d5f0613cdd185cabd790c1df6ef03f5847a4887e506506c0bb3",
    "ferry": "421ed5c43c23b0fe04feaa10f8cc1c5003cc7154621fe83fe3457dffce23bfdb",
}
DEVELOPMENT = ("field", "works", "redraw", "plates")
NEW = ("firstlook", "approach", "viaduct", "tender", "record", "roadwork")
CONTROLS = ("shared", "railway", "ferry")
CASES = (*DEVELOPMENT, *NEW, *CONTROLS)
SCHEMES = ("locklong", "lockroad", "lockroute")
FOLLOW_UP = (*SCHEMES, "lockcivil")
TRANSFER = ("lockcrossing", "locktitle", "lockdetail")
EXTRA = ("lockstrips", "lockmark")
EVALUATION = (
    "lockstatus",
    "locknorth",
    "lockeast",
)
SUPPLEMENTAL = (
    "lockclearance",
    "locknewark",
    "lockroutes",
    "lockthames",
)
PROSPECTIVE = (
    "lockviaduct",
    "lockfigures",
    "lockprofiles",
    "locklinks",
)
REGIONAL = ("lockregional",)
WORDING = ("lockwording",)
CROSS_CHECK = ("lockland", "lockpiffs", "lockgrove", "lockarrange")
SOURCE_TRIAL = (
    "lockspitals",
    "lockjunctions",
    "lockchelt",
    "lockplatforms",
    "lockinshes",
    "locknounits",
)
WIDTH_TRIAL = ("locknewplans", "lockstation", "locklimits", "lockopen")
GRID_TRIAL = ("lockclass", "lockappendix", "locka5", "locka7", "locksubways", "lockrural")
STRUCTURE_TRIAL = ("lockthick",)
OPENING_TRIAL = ("lockarun", "lockbores")
CAPTION_TRIAL = ("lockalternatives", "lockoptions")
SECTION_TRIAL = ("lockcarriageways", "lockalignments", "lockchainage")
SOURCE_CONTROLS = ("lockissuesheets",)
RESERVED = (
    *FOLLOW_UP,
    *TRANSFER,
    *EXTRA,
    *EVALUATION,
    *SUPPLEMENTAL,
    *PROSPECTIVE,
    *REGIONAL,
    *WORDING,
    *CROSS_CHECK,
    *SOURCE_TRIAL,
    *WIDTH_TRIAL,
    *GRID_TRIAL,
    *STRUCTURE_TRIAL,
    *OPENING_TRIAL,
    *CAPTION_TRIAL,
    *SECTION_TRIAL,
)
COQUET = tuple(f"coquet_{mode}" for mode in scan.RENDERS)
COPIES = reserve.bridge.compare.PUBLIC / "bridge-coquet-2026-12-29.json"
COPY_SHA = "dd81ec5c08cbf1ad6d7ad8cb77d2bfb3b9bd3f2272d768222a74155d43b9dbae"


def copies(case):
    """Re-use the original Coquet readings, including the original mark positions."""
    raw = COPIES.read_bytes().replace(b"\r\n", b"\n")
    require(case in COQUET and nh.digest(raw) == COPY_SHA, "Changed Coquet inventory")
    mode = case.partition("_")[2]
    expected = json.loads(raw)[mode]
    sources = {COPIES.name: COPY_SHA}
    refs = {}
    files = {}
    for original in ("trial27", "film28"):
        path, digest = reserve.reference(original)
        sources[path.name] = digest
        spec = reserve.manifest(original)
        for name, target in spec["targets"].items():
            if name not in expected:
                continue
            require(
                name not in refs and target.get("as_built") and target["marks"],
                "Unexpected stamp reference",
            )
            refs[name] = target
            key, num = name.split("@")
            info = spec["files"][key]
            entry = files.setdefault(key, {**info, "pages": []})
            require(entry["sha256"] == info["sha256"], "Changed archive")
            entry["pages"].append(int(num))
    require(refs.keys() == expected.keys() and len(refs) == 18, "Missing Coquet sheets")
    return {"files": files, "targets": refs}, expected, sources


def reference(case):
    require(case in LOCKS, "Unknown sheet set")
    date = (
        "2026-12-30"
        if case
        in (
            *EVALUATION,
            *SUPPLEMENTAL,
            *PROSPECTIVE,
            *REGIONAL,
            *WORDING,
            *CROSS_CHECK,
            *SOURCE_TRIAL,
            *WIDTH_TRIAL,
            *GRID_TRIAL,
            *STRUCTURE_TRIAL,
            *OPENING_TRIAL,
            *CAPTION_TRIAL,
            *SECTION_TRIAL,
            *SOURCE_CONTROLS,
        )
        else "2026-12-29"
    )
    return reserve.bridge.compare.PUBLIC / f"bridge-{case}-{date}.json"


def manifest(case):
    raw = reference(case).read_bytes().replace(b"\r\n", b"\n")
    require(nh.digest(raw) == LOCKS[case], f"Reference changed for {case}")
    return json.loads(raw)


def check_selection():
    """Check original files and pages. Keep known or absent numbers in separate controls."""
    require(
        set(CASES + RESERVED + SOURCE_CONTROLS) == LOCKS.keys() == HOSTS.keys(),
        "Incomplete manifest lock",
    )
    seen = set()
    past = {
        *(m for m, _ in scoring.p.GROUPS.values()),
        *(m for m, _ in scan.check.CASES.values()),
        *reserve.bridge.REFERENCES.values(),
        scoring.lines.SAMPLE,
        scoring.lines.EXTENSION,
        *(reserve.reference(k)[0] for k in reserve.ALL),
    }
    for path in past:
        spec = scoring.read(path)
        seen.update(info["sha256"] for info in spec["files"].values())
        for t in spec["targets"].values():
            seen.update(
                t.get(k)
                for k in ("sheet_sha256", "drawing_id_sha256", "pdf_sha256", "render_sha256")
            )
            if t.get("drawing_id"):
                seen.add(nh.digest(t["drawing_id"].encode()))
    inventory = set()
    for case in (*CASES, *RESERVED, *SOURCE_CONTROLS):
        spec = manifest(case)
        names = set()
        for k, info in spec["files"].items():
            url = urlsplit(info["url"])
            require(
                url.scheme == "https"
                and url.netloc in HOSTS[case]
                and not url.fragment
                and info["sha256"] not in seen
                and bool(info.get("shared_id")) == (case in {"shared", "lockgrove"}),
                f"Repeated or unexpected source for {k}",
            )
            seen.add(info["sha256"])
            for n in info["pages"]:
                key = f"{k}@{n}"
                require(
                    1 <= n <= info["total"] and key not in inventory, "Repeated or invalid page"
                )
                inventory.add(key)
                names.add(key)
                t = spec["targets"][key]
                values = [t["render_sha256"]]
                drawing = t["drawing_id_sha256"]
                if case in SOURCE_CONTROLS:
                    # This control is checked inside the original document. It
                    # deliberately repeats a number, with a different issue.
                    known = manifest("lockoptions")["targets"][t["matched_page"]]
                    require(
                        info.get("repeat") is True
                        and drawing == known["drawing_id_sha256"]
                        and drawing in seen
                        and t["revision_sha256"] == nh.digest(b"P05")
                        and known["revision_sha256"] == nh.digest(b"C01")
                        and t["render_sha256"] not in seen
                        and t["render_sha256"]
                        and "sheet_sha256" not in t,
                        "Unexpected A27 revision control",
                    )
                    seen.add(t["render_sha256"])
                    continue
                if case == "shared":
                    require(
                        drawing == nh.digest(b"TR010030/APP/2.9") and drawing in seen,
                        "Expected the same printed M25 reference on every sheet",
                    )
                elif case == "lockgrove":
                    # This is printed in the Drawing Number cell on all eight
                    # sections. It cannot uniquely identify an asset or issue.
                    require(
                        drawing == nh.digest(b"TR10029/APP/2.8")
                        and t["revision_sha256"] == nh.digest(b"0"),
                        "Changed M25 drawing field",
                    )
                    seen.add(drawing)
                elif case == "lockpiffs" and drawing is None:
                    require(
                        key == "TR010063-001118@18" and t["revision_sha256"] == nh.digest(b"C01"),
                        "Unexpected blank ProjectWise identifier",
                    )
                elif case in ("railway", "ferry"):
                    require(
                        drawing is None and t["revision_sha256"] is None and not t["dimensions"],
                        "Status controls have no modern title or metric targets",
                    )
                elif case in {"lockopen", "lockrural"}:
                    require(
                        drawing is None
                        and t["revision_sha256"] is None
                        and len(t["dimensions"]) == (20 if case == "lockopen" else 11),
                        "A96 illustration with report fields only",
                    )
                elif case == "lockbores":
                    require(
                        drawing is None
                        and t["revision_sha256"] is None
                        and len(t["dimensions"])
                        == {26: 22, 27: 11, 28: 2, 29: 9, 30: 19, 31: 34}.get(n),
                        "Consultation illustrations have titles only",
                    )
                elif case == "lockfigures":
                    require(
                        drawing is None and t["revision_sha256"] == nh.digest(b"P02"),
                        "Shared A303 application references are not drawing numbers",
                    )
                else:
                    values.append(drawing)
                if info["total"] != 1 or t["sheet_sha256"] != info["sha256"]:
                    values.append(t["sheet_sha256"])
                if t.get("pdf_sha256") and info["total"] != 1:
                    values.append(t["pdf_sha256"])
                require(
                    not seen.intersection(values) and all(values),
                    f"Previously seen sheet, drawing number or render on {key}",
                )
                seen.update(values)
        require(names == spec["targets"].keys(), f"Changed inventory for {case}")


def samples(case, cache, fetch=False):
    if case in COQUET:
        spec, expected, _ = copies(case)
        for name, data, ref in reserve.pinned_samples(
            "coquet", cache / reserve.bridge.CACHE, fetch, spec, spec["targets"], {SOURCE}
        ):
            image, target = scan.scanned_copy(data, ref, case.partition("_")[2])
            require(nh.digest(image) == expected[name], f"Different raster for {name}")
            yield name, image, target
        return
    spec = manifest(case)
    yield from reserve.pinned_samples(
        case, cache / CACHE, fetch, spec, spec["targets"], HOSTS[case]
    )


async def run(case, cache, fetch=False):
    check_selection()
    require(
        runner.installed()
        in {
            "microfilm",
            "sheets",
            "sections",
            "profiles",
            "elevations",
            "spans",
            "corridors",
            "carriageways",
            "overprints",
            "openings",
            "captions",
        },
        "Use one of the paired readers",
    )
    version = reserve.identity()
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=95) as client:
        data = await scan.check.measure(
            client, case, cache, fetch, sample=samples(case, cache, fetch), extras=scan.extras
        )
    panel = scoring.c.panel(data["rows"])
    if case in COQUET:
        spec, expected, sources = copies(case)
        require(
            {k: row["sha256"] for k, row in panel["rows"].items()} == expected,
            "Unexpected Coquet render",
        )
    else:
        spec = manifest(case)
        sources = {reference(case).name: LOCKS[case]}
    scoring.c.verify_new(spec, case, panel)
    require(reserve.identity() == version, "Reader changed during replay")
    return {
        **version,
        "transport": "stdio",
        "sources_sha256": sources,
        "sets": {case: panel},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=(*CASES, *COQUET, *RESERVED), nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=nh.ROOT / "data/raw")
    parser.add_argument(
        "--fetch", action="store_true", help="Download missing, pinned public sources"
    )
    args = parser.parse_args()
    if len(set(args.case)) != len(args.case) or any(
        (args.out / f"{case}.json").exists() for case in args.case
    ):
        parser.error("Choose unused names for the results")
    args.out.mkdir(exist_ok=True, parents=True)
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    for case in args.case:
        data = asyncio.run(run(case, args.cache, args.fetch))
        with (args.out / f"{case}.json").open("x", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, sort_keys=True, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
