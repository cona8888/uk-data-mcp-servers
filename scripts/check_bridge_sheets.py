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
    "field": {SOURCE, "councildecisions.bury.gov.uk", "planningregister.cherwell.gov.uk"},
    "works": {SOURCE},
    "redraw": {SOURCE, "www.westofengland-ca.gov.uk"},
    "plates": {
        "www.rctcbc.gov.uk",
        "councillors.herefordshire.gov.uk",
        "www.transport.gov.scot",
        "www.wolverhampton.gov.uk",
    },
}
LOCKS = {
    "field": "76d340d6f11daacb5feb28f1d0ac9512a933bcd6734ae6491688f3b79e98ca7d",
    "works": "64c32f14a21c0a2905bbf534a7496b75aa62570de3b238613b400d0202ed06a1",
    "redraw": "1de213e91d5d056a572968905bdb79abd78ee88217c4d92194b1b6f4bce4ac5d",
    "plates": "76f89b8bc4b45347462da9047ec86526e6b6c4620d25b396cd5da397a2689152",
}
CASES = tuple(LOCKS)


def reference(case):
    require(case in LOCKS, "Unknown sheet set")
    return reserve.bridge.compare.PUBLIC / f"bridge-{case}-2026-12-29.json"


def manifest(case):
    raw = reference(case).read_bytes().replace(b"\r\n", b"\n")
    require(nh.digest(raw) == LOCKS[case], f"Reference changed for {case}")
    return json.loads(raw)


def check_selection():
    """Reject reuse of an earlier original, selected page or labelled identifier."""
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
            seen.update(t.get(k) for k in ("sheet_sha256", "drawing_id_sha256", "pdf_sha256"))
            if t.get("drawing_id"):
                seen.add(nh.digest(t["drawing_id"].encode()))
    for case in CASES:
        spec = manifest(case)
        names = set()
        for k, info in spec["files"].items():
            url = urlsplit(info["url"])
            require(
                url.scheme == "https"
                and url.netloc in HOSTS[case]
                and not url.fragment
                and info["sha256"] not in seen,
                f"Repeated or unexpected source for {k}",
            )
            seen.add(info["sha256"])
            for n in info["pages"]:
                key = f"{k}@{n}"
                require(1 <= n <= info["total"] and key not in names, "Repeated or invalid page")
                names.add(key)
                t = spec["targets"][key]
                values = [t["render_sha256"], t["drawing_id_sha256"]]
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
    spec = manifest(case)
    yield from reserve.pinned_samples(
        case, cache / CACHE, fetch, spec, spec["targets"], HOSTS[case]
    )


async def run(case, cache, fetch=False):
    check_selection()
    require(runner.installed() in {"microfilm", "sheets"}, "Use one of the paired readers")
    version = reserve.identity()
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=95) as client:
        data = await scan.check.measure(
            client, case, cache, fetch, sample=samples(case, cache, fetch), extras=scan.extras
        )
    panel = scoring.c.panel(data["rows"])
    scoring.c.verify_new(manifest(case), case, panel)
    require(reserve.identity() == version, "Reader changed during replay")
    return {
        **version,
        "transport": "stdio",
        "sources_sha256": {reference(case).name: LOCKS[case]},
        "sets": {case: panel},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES, nargs="+")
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
