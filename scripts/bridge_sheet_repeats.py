"""Repeat selected National Highways checks with one fresh MCP process per input.

By default, verify the saved repeats offline. For a new run, use --run once
under each pinned installation with the first-run archives available. Finish
all other benchmark jobs first. A repeat never replaces a first attempt.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections import Counter
from pathlib import Path

from mcp import Client, StdioServerParameters

if __package__:
    from . import compare_bridge_interruptions as stops
    from . import compare_bridge_sheets as study
else:
    import compare_bridge_interruptions as stops
    import compare_bridge_sheets as study

sheets, c, p = study.sheets, study.c, study.p
require, read, scan = study.require, study.read, study.scan
SIDES = study.OVERPRINT_PAIR
VERSIONS = {key: study.VERSIONS[key] for key in SIDES}
OUTPUT = "isolated-repeats.json"
FRESH = {
    "prospective": sheets.PROSPECTIVE,
    "regional": sheets.REGIONAL,
    "wording": sheets.WORDING,
    "further": sheets.CROSS_CHECK,
}
FIELD = {case for cases in FRESH.values() for case in cases}
LIMITS = {"highways", "structures", "trial27", "film28", *FIELD}
# A stop on an intermediate version merits an extra stress check. Keep it
# separate if neither reader stopped here in the current comparison.
EXTRA = ("independent", "ext-s10-4@11")


def first_runs(source):
    """Load the 5,693 paired inputs and four first-use trials of the release."""
    panels = {}
    with study.checked_study(source, "benchmark-overprints") as (_, folders):
        batches = [study.replay(folders[k], k)[0] for k in SIDES]
        earlier, later = batches
        require(earlier.keys() == later.keys(), "Incomplete benchmark")
        panels.update({k: (earlier[k], later[k]) for k in earlier})
    for name, cases in FRESH.items():
        with study.checked_study(source, name) as (_, folders):
            for case in cases:
                require(case not in panels, "Duplicate set")
                panels[case] = tuple(study.sheet_sets(folders[k], k, [case])[case] for k in SIDES)
    require(
        EXTRA[1] in panels[EXTRA[0]][0]
        and LIMITS <= panels.keys()
        and sum(len(pair[0]) for pair in panels.values()) == 5693 + 177 + 5 + 28,
        "Incomplete selection frame",
    )
    return panels


def selection(panels):
    """Use the union on both sides. Time limits use the specified panels only."""
    chosen, reasons = {}, {}
    for case, pair in sorted(panels.items()):
        p.paired(*pair)
        names = []
        for key in sorted(pair[0]):
            both = [rows[key] for rows in pair]
            why = []
            if any(stops.failed(row) for row in both):
                why.append("stop")
            if case in LIMITS and any(c.totals({key: row})["time_limited"] for row in both):
                why.append("limit")
            if (case, key) == EXTRA:
                why.append("intermediate")
            if why:
                names.append(key)
                reasons[f"{case}/{key}"] = why
        if names:
            chosen[case] = tuple(study.subset(rows, names) for rows in pair)
    require(chosen, "Nothing to repeat")
    return chosen, reasons


def inputs(case, old, cache, fetch):
    """Check all digests and skip the unselected pages of the larger reports."""
    reserve = sheets.reserve
    if case in FIELD or case in reserve.ALL:
        if case in FIELD:
            spec = sheets.manifest(case)
            folder, hosts = sheets.CACHE, sheets.HOSTS[case]
        else:
            spec = reserve.manifest(case)
            folder, hosts = reserve.bridge.CACHE, reserve.hosts_for(case)
        names = {k.partition("@")[0] for k in old}
        files = study.subset(spec["files"], sorted(names))
        refs = study.subset(spec["targets"], old)
        samples = reserve.pinned_samples(
            case, cache / folder, fetch, {**spec, "files": files}, refs, hosts
        )
    else:
        samples = stops.samples(case, old, cache, fetch)
    remaining = set(old)
    for key, data, ref in samples:
        require(
            key in remaining and scan.nh.digest(data) == old[key]["sha256"],
            f"Unexpected, repeated or changed input for {case}/{key}",
        )
        remaining.remove(key)
        yield key, data, ref
    require(not remaining, f"Missing inputs for {case}")


def verify_rows(case, rows):
    if case in FIELD:
        refs = study.subset(sheets.manifest(case)["targets"], rows)
        c.verify_new({"targets": refs}, case, c.panel(rows))
    elif case == "copier":
        for key, row in rows.items():
            ref = {"drawing_id": "BX-7216", "revision": "C03", "as_built": True}
            p.verify_title(key, row, ref)
            p.verify_locations(row, scan.copier_targets(key))
    else:
        stops.check_rows(case, rows)


async def replay(side, chosen, cache, fetch):
    def check_reader():
        identity = {**sheets.reserve.identity(), "transport": "stdio"}
        require(identity == VERSIONS[side], "Different reader or support package")

    check_reader()
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    sets = {}
    for case, pair in sorted(chosen.items()):
        old = pair[SIDES.index(side)]
        rows = {}
        for sample in inputs(case, old, cache, fetch):
            async with Client(server, read_timeout_seconds=95) as client:
                result = await scan.check.measure(
                    client, case, cache, fetch, sample=[sample], extras=scan.extras
                )
                rows.update(result["rows"])
        p.paired(old, rows)
        verify_rows(case, rows)
        sets[case] = rows
    check_reader()
    return {"reader": VERSIONS[side], "sets": sets}


def records(chosen, directory):
    """The review must cover every reading, including unselected ones."""
    records = {}
    for i, side in enumerate(SIDES):
        raw = read(directory / f"{side}.json")
        require(
            raw["reader"] == VERSIONS[side] and raw["sets"].keys() == chosen.keys(),
            "Repeat has different reader or sheets",
        )
        records[side] = {
            "reader": raw["reader"],
            "edits": {case: c.edits(pair[i], raw["sets"][case]) for case, pair in chosen.items()},
            "review": read(directory / f"{side}-review.json"),
        }
    return records


def describe(rows):
    return {
        "calls": dict(c.totals(rows)),
        "dimensions": dict(
            Counter(point["located"] for row in rows.values() for point in row["targets"])
        ),
        "title_pairs": dict(
            Counter(row["score"]["pair"] for row in rows.values() if row["score"].get("pair"))
        ),
        "stopped": sorted(k for k, row in rows.items() if stops.failed(row)),
        "time_limited": sorted(k for k, row in rows.items() if c.totals({k: row})["time_limited"]),
    }


def inspect(chosen, reasons, data):
    """Rebuild each repeat from its own original. Count changes in both directions."""
    require(data.keys() == VERSIONS.keys(), "Incomplete paired repeat")
    results = {"selection": reasons, "readers": {}}
    for i, side in enumerate(SIDES):
        receipt = data[side]
        require(
            receipt.keys() == {"reader", "edits", "review"}
            and receipt["reader"] == VERSIONS[side]
            and receipt["edits"].keys() == chosen.keys(),
            "Different repeat cases or reader",
        )
        first = {case: pair[i] for case, pair in chosen.items()}
        again = {}
        for case, old in first.items():
            edits = receipt["edits"][case]
            new = c.restore(old, edits)
            require(c.edits(old, new) == edits, "Inconsistent repeat changes")
            verify_rows(case, new)
            again[case] = new
        a, b = (study.combined(panels, chosen) for panels in (first, again))
        require(a.keys() == reasons.keys(), "Mismatched repeat labels")
        results["readers"][side] = {
            "first": describe(a),
            "repeat": describe(b),
            "review": study.reviewed(again, receipt["review"]),
            "outcomes": study.outcomes(a, b),
            "by_page": {
                k: {
                    "changed": sorted(
                        field
                        for field in a[k].keys() | b[k].keys()
                        if field not in a[k] or field not in b[k] or a[k][field] != b[k][field]
                    ),
                    "targets": len(a[k]["targets"]),
                    "correct": [
                        sum(t["located"] == "correct" for t in r["targets"]) for r in (a[k], b[k])
                    ],
                    "pair": [r["score"].get("pair") for r in (a[k], b[k])],
                }
                for k in sorted(a)
            },
        }
    return results


def compute(source=study.STUDY, *, directory=None, output=None):
    chosen, reasons = selection(first_runs(source))
    if directory is not None:
        require(output is not None, "Choose a new output path")
        receipt = records(chosen, directory)
        results = inspect(chosen, reasons, receipt)
        c.save(output, {"receipts": receipt, "results": results})
        return results
    saved = read(output if output is not None else source / OUTPUT)
    require(saved.keys() == {"receipts", "results"}, "Unexpected repeat file")
    result = inspect(chosen, reasons, saved["receipts"])
    require(c.compact(result) == c.compact(saved["results"]), "Different repeat result")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=study.STUDY)
    parser.add_argument("--cache", type=Path, default=scan.nh.ROOT / "data/raw")
    parser.add_argument(
        "--fetch", action="store_true", help="Allow missing public source downloads"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", type=Path, help="Save one pinned reader's new run in this folder")
    mode.add_argument("--compare", type=Path, help="New paired runs and matching visual reviews")
    mode.add_argument("--list", action="store_true", help="Show required pages only")
    parser.add_argument("--out", type=Path, help="Write a new comparison or verify an existing one")
    args = parser.parse_args()
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    if args.fetch and args.run is None:
        parser.error("--fetch requires --run")
    if args.list or args.run is not None:
        if args.out is not None:
            parser.error("--out is for comparisons")
        chosen, reasons = selection(first_runs(args.source))
        if args.list:
            for k, why in reasons.items():
                print(k, ", ".join(why))
            return
        side = sheets.runner.installed()
        if side not in VERSIONS:
            parser.error("Use the pinned baseline or revised installation")
        file = args.run / f"{side}.json"
        if file.exists():
            parser.error("Choose a fresh result directory")
        c.save(file, asyncio.run(replay(side, chosen, args.cache, args.fetch)))
        return
    if args.compare is not None and (args.out is None or args.out.exists()):
        parser.error("--compare needs a new --out file")
    result = compute(args.source, directory=args.compare, output=args.out)
    print("Only the selected repeats are shown here. Keep the original scores.")
    for side, details in result["readers"].items():
        for stage in ("first", "repeat"):
            item = details[stage]
            calls = item["calls"]
            print(
                side,
                stage,
                calls["inputs"],
                "inputs,",
                calls["affected_inputs"],
                "stops,",
                calls["time_limited"],
                "with time limits,",
                item["dimensions"].get("correct", 0),
                "matching points",
            )


if __name__ == "__main__":
    main()
