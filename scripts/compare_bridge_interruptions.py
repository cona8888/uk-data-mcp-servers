"""Replay remaining interrupted bridge calls on the identical inputs, one at a time.

The 88 published diagnostics and serial drawing panels already have their own
repeats. This comparison adds first-run stops on either side that were outside
those panels. Never replace a first run with a diagnostic. Cache only by default.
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
    from . import compare_bridge_serial as serial
    from . import run_bridge_benchmark as runner
else:
    import compare_bridge_serial as serial
    import run_bridge_benchmark as runner

film, full, c, u = serial.film, serial.full, serial.c, serial.u
p, scan, read, require = c.previous, c.scan, c.read, c.require
OUTPUT = "bridge-additional-stops-2026-12-28.json"
VERSIONS = {"before": serial.BEFORE, "microfilm": film.MICROFILM}


def failed(row):
    return row["status"] == "stopped" or not row["queries"]


def selection(panels, repeated):
    """Use the union of interruptions, never only a favourable direction of change."""
    chosen = {}
    for case, (a, b) in panels.items():
        p.paired(a, b)
        if case in serial.CASES or case == "copier":
            continue
        keys = {k for k in a if (failed(a[k]) or failed(b[k])) and k not in repeated.get(case, {})}
        if keys:
            chosen[case] = tuple({k: rows[k] for k in sorted(keys)} for rows in (a, b))
    return chosen


def samples(case, old, cache, fetch):
    if case in full.HISTORY:
        yield from c.bridge.retry.inputs(case, old, cache, fetch)
        return
    if case in u.reserve.ALL:
        iterator = u.reserve.samples
    elif case in u.u.STANDARD:
        iterator = u.lines.samples
    else:
        iterator = c.bridge.samples
    for key, data, ref in iterator(case, cache, fetch):
        if key in old:
            require(scan.nh.digest(data) == old[key]["sha256"], f"Changed page for {key}")
            yield key, data, ref


async def replay(chosen, cache, fetch):
    side = runner.installed()
    require(side in VERSIONS, "Use the pre-study or final reader")
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    panels = {}
    async with Client(server, read_timeout_seconds=95) as client:
        for case, (old, _) in sorted(chosen.items()):
            panel = await scan.check.measure(
                client,
                case,
                cache,
                fetch,
                sample=samples(case, old, cache, fetch),
                extras=scan.extras,
            )
            p.paired(old, panel["rows"])
            panels[case] = panel["rows"]
    require(runner.installed() == side, "Reader changed during diagnostics")
    return {"reader": VERSIONS[side], "sets": panels}


def records(chosen, runs):
    data = {}
    for index, (side, identity) in enumerate(VERSIONS.items()):
        current = read(runs / f"{side}.json")
        require(
            current["reader"] == identity and current["sets"].keys() == chosen.keys(),
            "Wrong diagnostic panel",
        )
        data[side] = {k: c.edits(pair[index], current["sets"][k]) for k, pair in chosen.items()}
    return data


def check_rows(case, rows):
    sources = {k: (path, copies) for _, path, copies, cases in c.old_groups() for k in cases}
    if case in sources:
        path, copies = sources[case]
        for k, row in rows.items():
            ref = p.reference_for(case, k, path, copies)
            if case != "dene":
                p.verify_title(k, row, ref)
            p.verify_locations(row, ref)
            c.check_history(row, ref)
    else:
        refs = u.references(case)["targets"]
        for k, row in rows.items():
            p.verify_title(k, row, refs[k])
            p.verify_locations(row, refs[k])
            c.check_history(row, refs[k])


def matrix(chosen, data):
    """These repeats assess failures only. No extra dimension or title credit."""
    require(data.keys() == VERSIONS.keys(), "Missing diagnostics")
    first, serial_rows = ({}, {}), ({}, {})
    for i, side in enumerate(VERSIONS):
        require(data[side].keys() == chosen.keys(), "Changed interrupted cases")
        for case, pair in chosen.items():
            initial = pair[i]
            repeated = c.restore(initial, data[side][case])
            check_rows(case, repeated)
            for target, part in ((first[i], initial), (serial_rows[i], repeated)):
                target.update({case + "/" + k: row for k, row in part.items()})
    return {
        phase: {
            "calls": [dict(c.totals(rows)) for rows in panels],
            "paired": full.changes(*panels),
            "stopped": [sorted(k for k, v in rows.items() if failed(v)) for rows in panels],
        }
        for phase, panels in (("first", first), ("serial", serial_rows))
    }


def matched_repeats(panels, earlier, previous, current, repeated, extra):
    """Revisit each interrupted input once, using both versions on the same file.

    The older, preselected diagnostics take priority where the same input
    also appears in a full serial drawing panel. Never give the repeat
    credit for a newly found value or replace the first run.
    """
    total = {}
    for case, first in panels.items():
        if case == "copier":
            continue
        for key in first[0]:
            if not any(failed(rows[key]) for rows in first):
                continue
            if key in earlier.get(case, {}):
                pair = (previous[case][key], current[case][key])
                group = "earlier"
            elif case in serial.CASES:
                pair = tuple(repeated[case][side][key] for side in VERSIONS)
                group = "drawing"
            else:
                require(
                    all(key in extra[side].get(case, {}) for side in VERSIONS),
                    "Unaccounted interruption",
                )
                pair = tuple(extra[side][case][key] for side in VERSIONS)
                group = "additional"
            for initial, repeat in zip(first, pair, strict=True):
                p.paired({key: initial[key]}, {key: repeat})
            total[case + "/" + key] = (
                group,
                case in full.HISTORY,
                tuple(rows[key] for rows in first),
                pair,
            )

    def tally(rows):
        result = {}
        for index, run in ((2, "first"), (3, "serial")):
            pair = tuple({k: item[index][i] for k, item in rows.items()} for i in range(2))
            result[run] = {
                "calls": [dict(c.totals(side)) for side in pair],
                "paired": full.changes(*pair) if rows else {},
                "stopped": [sorted(k for k, row in side.items() if failed(row)) for side in pair],
            }
        result["sources"] = {
            group: sum(r[0] == group for r in rows.values())
            for group in ("earlier", "drawing", "additional")
        }
        return result

    return {
        "all": tally(total),
        "published": tally({k: row for k, row in total.items() if row[1]}),
        "extension": tally({k: row for k, row in total.items() if not row[1]}),
    }


def compare_repeats(source, data, chosen, panels, previous, review):
    """Rebuild the published retries and retain the exact version of each."""
    repeats = read(source / c.label_file("stops"))
    c.stops(None, repeats)
    earlier = {k: v for k, v, *_ in p.failed_inputs(p.FINAL)}
    original = {k: c.restore(v, repeats["before"][k]) for k, v in earlier.items()}
    updated = read(source / film.PLAN.output)["control"]["stops"]["sets"]
    _, full_groups, _ = serial.evaluate(source, panels, review, previous)
    extra = {
        side: {k: c.restore(pair[i], data[side][k]) for k, pair in chosen.items()}
        for i, side in enumerate(VERSIONS)
    }
    return matched_repeats(panels, earlier, original, updated, full_groups, extra)


def first_runs(source):
    (base, _), _, (previous, _) = film.stages(source)
    _, panels, review = full.evaluate(
        film.PLAN, source, base | previous, None, None, None, None, None, True
    )
    old = {k: group for k, group, *_ in p.failed_inputs(p.FINAL)}
    return selection(panels, old), panels, previous, review


def compute(source=c.EVIDENCE, *, runs=None, output=None):
    chosen, panels, previous, review = first_runs(source)
    first = read(source / film.PLAN.output)["sha256"]
    if runs:
        data = records(chosen, runs)
    else:
        require(output is None, "Use --runs for fresh results")
        saved = read(source / OUTPUT)
        data = saved["records"]
    report = matrix(chosen, data)
    report["interrupted"] = compare_repeats(source, data, chosen, panels, previous, review)
    receipt = {
        "first": first,
        "readers": VERSIONS,
        "records": data,
        "sha256": c.fingerprint([first, VERSIONS, data, report]),
    }
    if runs:
        if output:
            c.save(output / OUTPUT, receipt)
    else:
        require(saved == receipt, "Changed diagnostic evidence")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=c.EVIDENCE)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--out", type=Path, help="Run with the installed reader and save a new file")
    group.add_argument("--runs", type=Path, help="Read fresh before.json and microfilm.json")
    parser.add_argument("--cache", type=Path, default=scan.nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--save", type=Path, help="Save verified paired differences")
    args = parser.parse_args()
    if args.fetch and not args.out or args.save and not args.runs:
        parser.error("Use --fetch with --out or --save with --runs")
    if args.out:
        if args.out.exists():
            parser.error("Use a new output path")
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        result = asyncio.run(replay(first_runs(args.source)[0], args.cache, args.fetch))
        c.save(args.out, result)
    else:
        print(json.dumps(compute(args.source, runs=args.runs, output=args.save), indent=2))


if __name__ == "__main__":
    main()
