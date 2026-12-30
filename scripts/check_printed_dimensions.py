"""Recheck dimensions on the original PDFs, separately from the paired MCP trials.

By default, score the saved receipts offline. --run reads the unchanged
source PDF for each page. Use the civil server over MCP stdio up to the
9 MiB decoded limit, and its isolated local function for larger files.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import sys
from collections import Counter
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

from mcp import Client, StdioServerParameters

from uk_data_mcp import (
    _bridge_layout,
    _double_plot,
    _typical_sections,
    bridge_dimensions,
    civil_server,
    printed_dimensions,
)
from uk_data_mcp.assurance import dimensions, drawing, road_sections, section_callouts

if __package__:
    from . import check_source_titles as titles
else:
    import check_source_titles as titles

study, sheets, require = titles.study, titles.sheets, titles.require
scan, page_reader = sheets.scan, titles.drawing_page
FIRST_USE = {"source-trial": sheets.SOURCE_TRIAL}
WIDTH_TRIAL = {"width-trial": sheets.WIDTH_TRIAL}
TRIALS = {name: {f"{name}-trial": cases} for name, cases in titles.TRIALS.items()}
DEVELOPMENT = {
    "further": sheets.CROSS_CHECK,
    "prospective": sheets.PROSPECTIVE,
    "regional": sheets.REGIONAL,
    "wording": sheets.WORDING,
}
OUTCOMES = {
    "uncertain_units",
    "uncertain_text",
    "ambiguous",
    "no_match",
    "check_original",
    "no_text",
    "stopped",
}
SCHEMA = {
    "value_mm",
    "kind",
    "label",
    "bbox",
    "label_bbox",
    "unit_basis",
    "text_rotation",
    "raw",
    "printed_unit",
}
OPTIONS = {"mixed_text", "translucent_text", "duplicate_print"}
LOCKED = {
    "grid-dimensions": "2f09e98c6721f79513e979d44992cb03ef06163285d9255d57c63a9facc74e1c",
    "structure-dimensions": "26261f706004d5b2d6f3f0ac74b7012e12a3d5263c96e8b42b9f77bbe5639bcb",
    "source-dimensions-width-trial": "8ce801ea794979e31a33b4fd9939db5f1261ededa4743b7b0581aebf741f3bd5",
    "source-dimensions": "36611153ba2ff11bc832270f1eba457f6ec8a7a5c980260a9257cf3ce417019c",
    "source-dimensions-fresh": "1f0dcc23fca1121445eae6a2db007e5a460dd493d9d4df25f41491bce02feefc",
}


def reader(*, archived=False, grid=False, captions=False):
    additions = (
        () if archived or grid or captions else (_typical_sections, _double_plot, road_sections)
    )
    hashes = {
        **titles.reader(archived=archived, grid=grid, captions=captions),
        **{
            module.__name__: titles.sha(Path(module.__file__).read_bytes().replace(b"\r\n", b"\n"))
            for module in (
                _bridge_layout,
                bridge_dimensions,
                civil_server,
                printed_dimensions,
                dimensions,
                drawing,
                section_callouts,
                *additions,
            )
        },
    }
    if not additions:
        hashes[bridge_dimensions.__name__] = (
            "9b07a9ce0eb1e42cdcf5ccc0a92e0d7c7138a0b5b9abb7dd47a9a76e989fbc5a"
        )
    return hashes


def box(b):
    require(
        type(b) is list
        and len(b) == 4
        and all(type(v) is int for v in b)
        and 0 <= b[0] < b[2] <= 1000
        and 0 <= b[1] < b[3] <= 1000,
        "Invalid location",
    )


def check_figure(item):
    basis, unit = item["unit_basis"], item["printed_unit"]
    fields = SCHEMA | ({"note_bbox"} if basis == "sheet_note" else set())
    require(
        fields <= item.keys() <= fields | OPTIONS
        and all(item[f] is True for f in OPTIONS.intersection(item))
        and item["kind"] in {"width", "span", "clearance"}
        and type(item["text_rotation"]) is int
        and item["text_rotation"] in (0, 90, 180, 270)
        and re.fullmatch(r"[A-Za-z0-9 ()/.-]{3,96}", item["label"])
        and basis in {"sheet_note", "value"}
        and unit in {"m", "mm"},
        "Invalid figure",
    )
    for key in ("bbox", "label_bbox"):
        box(item[key])
    if basis == "sheet_note":
        box(item["note_bbox"])
        require(not {"mixed_text", "translucent_text"}.intersection(item), "Unsupported unit note")
        if unit == "m":
            require(
                item["kind"] == "width"
                and item["text_rotation"] == 0
                and re.fullmatch(r"(Lane [1-5]|Hard strip) width", item["label"]),
                "Unsupported metre note",
            )
    if "duplicate_print" in item:
        require(unit == "m" and basis == "sheet_note", "Unexpected repeated print")
    match = re.fullmatch(r"(\d{1,6}(?:[.]\d{1,3})?)(mm|m)?", item["raw"], re.I | re.ASCII)
    require(
        match
        and (match[2] or "").lower() == (unit if basis == "value" else "")
        and re.fullmatch(r"[1-9][0-9]{0,8}(?:\.[0-9]{1,3})?|0\.[0-9]{1,3}", item["value_mm"])
        and Decimal(match[1]) * (1000 if unit == "m" else 1) == Decimal(item["value_mm"]) > 0,
        "Broken unit conversion",
    )


def reduce_figure(item):
    scan.check_trace({**item, "page": 1})
    require(item["method"] == "layout" and item["review_required"] is True, "Expected PDF text")
    receipt = {k: item[k] for k in (SCHEMA | OPTIONS).intersection(item)}
    if "unit_note" in item:
        receipt["note_bbox"] = item["unit_note"]["bbox"]
    check_figure(receipt)
    return receipt


def transport(info):
    return "stdio" if info["bytes"] <= drawing.MAX_TOTAL else "local"


async def trial(client, data, info, page):
    via = transport(info)
    failed = {"via": via, "outcome": "stopped", "figures": []}
    if via == "stdio":
        answer = await client.call_tool(
            bridge_dimensions.TOOL,
            {"page": page, "pdf_base64": base64.b64encode(data).decode("ascii")},
        )
        result = answer.structured_content
        if result.get("status") == "error":
            require(result["error"]["code"] == "source_dimensions", "Unexpected MCP error")
            return failed
    else:
        try:
            result = page_reader.check_pdf_figures(data, page, info["sha256"])
        except ValueError:
            return failed
    return reduce_row(result, info, page)


def reduce_row(result, info, page):
    """Check page provenance before retaining printed positions for scoring."""
    require(
        result["kind"] == "source_dimension_review"
        and result["review_required"] is True
        and result["status"] == "partial"
        and result["source_document"]
        == {"page": page, "pages": info["total"], "sha256": info["sha256"]}
        and not {"decision", "dimensions", "fields"}.intersection(result),
        "Unverified check",
    )
    return {
        "via": transport(info),
        "outcome": result["outcome"],
        **({"check_pdf_view": True} if result.get("check_pdf_view") else {}),
        "figures": [reduce_figure(it) for it in result["figures"]],
    }


async def run(cache, fetch, panels):
    stamp = reader()
    results = {}
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=60) as client:
        for cases in panels.values():
            for case in cases:
                spec = sheets.manifest(case)
                rows = results[case] = {}
                for key, data in sheets.nh.iter_inputs(
                    spec,
                    cache / sheets.CACHE,
                    fetch,
                    hosts=sheets.HOSTS[case],
                    max_bytes=page_reader.MAX_SOURCE,
                ):
                    info = spec["files"][key]
                    for page in info["pages"]:
                        name = f"{key}@{page}"
                        require(name in spec["targets"] and name not in rows, "Unexpected page")
                        rows[name] = await trial(client, data, info, page)
                    print(case, key, len(rows), flush=True)
    require(stamp == reader(), "Reader changed during trial")
    return {
        "reader": stamp,
        "packages": {name: version(name) for name in ("pypdf", "pypdfium2", "mcp")},
        "sets": results,
    }


def check_row(row, info):
    required = {"via", "outcome", "figures"}
    items = row["figures"]
    require(
        required <= row.keys() <= required | {"check_pdf_view"}
        and row.get("check_pdf_view", True) is True
        and row["via"] == transport(info)
        and row["outcome"] in OUTCOMES
        and type(items) is list
        and bool(items) == (row["outcome"] == "check_original")
        and len(items) <= 48,
        "Invalid source result",
    )
    for it in items:
        check_figure(it)
    require(len({tuple(it["bbox"]) for it in items}) == len(items), "Duplicate position")


def locate(items, refs):
    """Match the frozen rule. A solitary suggestion can cover only one point."""
    available = set(range(len(items)))
    for ref in refs:
        near = [i for i in sorted(available) if scan.contains(items[i]["bbox"], ref["centre"])]
        if len(near) == 1:
            available.remove(near[0])
        if not near:
            yield "unresolved", None
        elif not any(scan.same_figure(items[i], ref) for i in near):
            yield "wrong", None
        elif len(near) > 1:
            yield "ambiguous", None
        else:
            yield "correct", near[0]


def metrics(rows, refs, earlier, revised):
    require(
        rows.keys() == refs.keys() == earlier.keys() == revised.keys(), "Different page inventory"
    )
    counts = Counter()
    kinds = {}
    unmatched = {}
    exclusions = []
    extra = []
    for name, ref in refs.items():
        row = rows[name]
        items = row["figures"]
        counts["pages"] += 1
        counts["via_" + row["via"]] += 1
        counts["outcome_" + row["outcome"]] += 1
        counts["with_targets"] += bool(ref["dimensions"])
        counts["suggestions"] += len(items)
        counts["check_pdf_view"] += bool(row.get("check_pdf_view"))
        for flag in OPTIONS:
            # Sealed trials predate the repeated-print annotation. Preserve
            # their exact counters unless this reader actually flagged one.
            occurrences = sum(bool(v.get(flag)) for v in items)
            if occurrences or flag != "duplicate_print":
                counts[flag] += occurrences
        for x in ref.get("exclusions", []):
            counts["exclusions"] += 1
            for i, v in enumerate(items):
                if scan.contains(v["bbox"], x["centre"]):
                    exclusions.append([name, i, x["reason"]])
        assigned = set()
        added = 0
        for i, (p, b, r, (outcome, ix)) in enumerate(
            zip(
                ref["dimensions"],
                earlier[name]["targets"],
                revised[name]["targets"],
                locate(items, ref["dimensions"]),
                strict=True,
            )
        ):
            group = kinds.setdefault(p["kind"], Counter())
            if ix is not None:
                assigned.add(ix)
            old = b["located"] == "correct"
            main = r["located"] == "correct"
            exact = outcome == "correct"
            for c in (counts, group):
                c["targets"] += 1
                c["before"] += old
                c["revised"] += main
                c[outcome] += 1
                c["both"] += main and exact
                c["revised_only"] += main and not exact
                c["source_only"] += exact and not main
                c["neither"] += not main and not exact
            if exact and not main:
                added += 1
                extra.append([name, i, ix, r["located"]])
        counts["pages_adding_matches"] += bool(added)
        other = sorted(set(range(len(items))) - assigned)
        if other:
            unmatched[name] = other
    return {
        "counts": dict(counts),
        "by_kind": {k: dict(group) for k, group in kinds.items()},
        "additional_matches": extra,
        "suggestions_without_unique_match": unmatched,
        "excluded_positions_flagged": exclusions,
    }


def verify(record, panels=DEVELOPMENT, *, source=study.STUDY, saved=False):
    cases = [k for group in panels.values() for k in group]
    stamp = reader(
        archived=saved and panels not in TRIALS.values(), grid=saved and panels in TRIALS.values()
    )
    if saved:
        stamp["uk_data_mcp.assurance.dimensions"] = (
            "f870e9d041a4e95f4ba1056172ba3e2e4dc5bccdebb2ae4797c396d9cc173a27"
        )
        stamp["uk_data_mcp._bridge_layout"] = (
            "ffebbd6a5f911dee278cac250b156c44e266ef5f7c065d4810583aba8c8a569a"
        )
    if saved and panels in (DEVELOPMENT, FIRST_USE):
        # These two hash-locked receipts predate registration of check_printed_widths.
        # Pin both gateways. The PDF check and all shared reader hashes must still
        # match exactly. Never re-label a live run as using the earlier gateway.
        require(
            stamp["uk_data_mcp.civil_server"]
            == "750492f385279b16e8ba6f48cba295714c4e2ee988a98b81cc6181bf89d56b36",
            "Changed civil gateway",
        )
        stamp["uk_data_mcp.civil_server"] = (
            "3695f7dbcff8d88c21802a23a3a2d29601a050f966af0bf7c2640eebb3ccedbd"
        )
    require(
        record.keys() in ({"reader", "packages", "sets"}, {"reader", "packages", "sets", "summary"})
        and record["reader"] == stamp
        and record["packages"].keys() == {"pypdf", "mcp", "pypdfium2"}
        and all(re.fullmatch(r"[0-9.]+", v) for v in record["packages"].values())
        and len(cases) == len(set(cases))
        and record["sets"].keys() == set(cases),
        "Changed reader or sample",
    )
    totals = {}
    for name, group in panels.items():
        with study.checked_study(source, name) as (_, folders):
            before, after = (
                study.sheet_sets(folders[side], side, group) for side in study.OVERPRINT_PAIR
            )
            for case in group:
                spec = sheets.manifest(case)
                rows = record["sets"][case]
                for k, info in spec["files"].items():
                    for n in info["pages"]:
                        check_row(rows[f"{k}@{n}"], info)
                totals[case] = metrics(rows, spec["targets"], before[case], after[case])
    return totals


def checked_record(name="source-dimensions", panels=DEVELOPMENT, *, source=study.STUDY):
    """Return only the same bytes whose hash and scores were verified."""
    require(name in LOCKED, "No saved receipt for this panel yet")
    data = (source / (name + ".json")).read_bytes().replace(b"\r\n", b"\n")
    require(titles.sha(data) == LOCKED[name], "Changed printed-dimension receipt")
    record = json.loads(data)
    summary = verify(record, panels, source=source, saved=True)
    require(record["summary"] == summary, "Changed scores")
    return record


def checked(name="source-dimensions", panels=DEVELOPMENT, *, source=study.STUDY):
    return checked_record(name, panels, source=source)["summary"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", type=Path, help="Read original PDFs and write a new file")
    mode.add_argument("--check", type=Path)
    trials = parser.add_mutually_exclusive_group()
    trials.add_argument("--trial", choices=TRIALS, help="Check the later PDF drawings")
    trials.add_argument("--width-trial", action="store_true", help="Use the 27 later sheets")
    trials.add_argument(
        "--fresh", action="store_true", help="Use the 35 sheets reserved after both PDF checks"
    )
    parser.add_argument("--cache", type=Path, default=sheets.nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch and not args.run:
        parser.error("--fetch requires --run")
    if args.run and args.run.exists():
        parser.error("Choose a new result file")
    panels = FIRST_USE if args.fresh else DEVELOPMENT
    default = "source-dimensions-fresh" if args.fresh else "source-dimensions"
    if args.width_trial:
        panels, default = WIDTH_TRIAL, "source-dimensions-width-trial"
    if args.trial:
        panels, default = TRIALS[args.trial], f"{args.trial}-dimensions"
    sheets.check_selection()
    if args.run:
        record = asyncio.run(run(args.cache, args.fetch, panels))
        summary = verify(record, panels)
        with args.run.open("x", encoding="utf-8", newline="\n") as f:
            json.dump({**record, "summary": summary}, f, sort_keys=True, indent=2)
            f.write("\n")
    elif args.check:
        data = args.check.read_bytes().replace(b"\r\n", b"\n")
        record = json.loads(data)
        summary = verify(record, panels, saved=titles.sha(data) == LOCKED[default])
        require(record["summary"] == summary, "Changed scores")
    else:
        summary = checked(default, panels)
    for k, row in summary.items():
        print(k, row["counts"])


if __name__ == "__main__":
    main()
