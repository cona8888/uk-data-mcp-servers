"""Score the optional visual width check separately. Replays need [ocr] and the public sheets."""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import sys
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path

from mcp import Client, StdioServerParameters

from uk_data_mcp import (
    _divided_sections,
    _label_worker,
    _open_sections,
    _width_cells,
    _width_render,
    civil_server,
    visible_labels,
)

if __package__:
    from . import check_printed_dimensions as ps
else:
    import check_printed_dimensions as ps

sheets, sha, require = ps.sheets, ps.titles.sha, ps.require
KNOWN = (*sheets.SOURCE_TRIAL, "highways", *(k for g in ps.DEVELOPMENT.values() for k in g))
FRESH = sheets.WIDTH_TRIAL
PACKAGES = ("pypdf", "pypdfium2", "Pillow", "mcp", "tesserocr", "tessdata-fast-eng")
SAVED = {
    sheets.GRID_TRIAL: (
        "grid-widths-first",
        "9deb9dac15f6441f288ee83a46b534f0aa40c779fc4a2f2656cfc917c7e9b3fb",
    ),
    sheets.STRUCTURE_TRIAL: (
        "structure-widths-first",
        "15f49a656d14f2e814d480ff78a58099a4adc2c4399a0ccadb9c2031a594f990",
    ),
    FRESH: (
        "printed-widths-fresh",
        "5b3784217f49b5080ff36fd58a34e27a51415906e74438609a20f9f60f4334d1",
    ),
    KNOWN: ("printed-widths", "a62c20582dc961f3f75dfe438fc38fbe408e518add2b7055312c994d3f0046d1"),
}
HIGHWAY_SHEETS = "4d79457da69522bc241fb111831da07cf9ed8bff0745cde0add1494d31a95e0f"
RETESTS = {
    sheets.GRID_TRIAL: (
        "grid-widths",
        "a27691942565cbcf5b2048131f56cf59dd719ab1080bc62bc8ce30b555abea63",
    ),
    sheets.STRUCTURE_TRIAL: (
        "structure-widths",
        "24607dea82d12e9d4bb526aa651fa468eb000ed5db620e6fcc1d6a0b22db4779",
    ),
    KNOWN: (
        "open-sections-known",
        "3754653b427f62617faf9a391ccbdabc5d3ce968e0064876dd938097f68ef252",
    ),
    FRESH: ("open-sections", "562494f114231c16d1f8c81e3960b3a4fda1fe2ab7eb4f10a20dd0d1a2c66067"),
}
ISSUES = {
    "check_title_manually",
    "check_dimensions_manually",
    "check_pdf_view",
    "check_frame_limit",
    "check_revision_prefix",
    "check_reduced_scan",
    "check_variable_width",
    "check_dimension_sum",
    "check_partial_extent",
    "ocr_time_limit",
    "check_cad_strips",
    "check_reduced_mask",
    "check_dense_title",
}
FIELDS = ("drawing_id", "revision")


def identity(*, original=False, saved=False):
    hashes = {
        **(
            {k: v for k, v in ps.study.VERSIONS["overprints"].items() if k != "transport"}
            if original or saved
            else sheets.reserve.identity()
        ),
        **{
            m.__name__: sha(Path(m.__file__).read_bytes().replace(b"\r\n", b"\n"))
            for m in (
                _width_cells,
                _label_worker,
                _width_render,
                _open_sections,
                _divided_sections,
                visible_labels,
                civil_server,
            )
        },
    }
    if original:
        # First runs were sealed before adding RGB strips and open sections.
        for module in (_width_render, _open_sections, _divided_sections):
            del hashes[module.__name__]
        hashes[visible_labels.__name__] = (
            "6245916b10fcc169cdfcd75c970ff56b8bd7ca9f73eeb938577f68be731fbea4"
        )
        hashes[_label_worker.__name__] = (
            "2ddabec2ff8e0cc87e84b75ce10c0c760173b3c291a3b3d6f129e664cd505607"
        )
    return hashes


def reduce_row(sheet, res):
    """Keep process outcomes and source locations. Exclude identifiers and page images."""
    digest = sha(sheet)
    if res.get("status") == "error":
        msg = res["error"]["message"]
        outcomes = {
            visible_labels.MESSAGES["check_render_limit"]: "render_limit",
            visible_labels.MESSAGES["unreadable_document"]: "unreadable",
            "Printed width check stopped. Review the original and retry one sheet.": "stopped",
        }
        require(msg in outcomes, "Unexpected error. Check installation of [ocr].")
        return {"sha256": digest, "outcome": outcomes[msg]}
    require(
        res["sha256"] == digest
        and res["review_required"] is True
        and res["status"] == "partial"
        and res["kind"] == visible_labels.KIND,
        "Wrong page or result",
    )
    title = res["title"]
    if title:
        title = {
            **{k + "_sha256": sha(title[k].encode()) for k in FIELDS},
            **{k: title[k] for k in ("bbox", "revision_bbox")},
        }
    return {
        "sha256": digest,
        "outcome": "partial",
        "issues": res["issues"],
        "title": title,
        "figures": res["dimensions"],
        "engine": res["engine"],
    }


async def run(cache, fetch, cases):
    stamp = identity()
    out = {"reader": stamp, "packages": {p: version(p) for p in PACKAGES}, "sets": {}}
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=60) as client:
        for case in cases:
            rows = out["sets"][case] = {}
            samples = ps.scan.samples if case == "highways" else sheets.samples
            for key, sheet, _ in samples(case, cache, fetch):
                reply = await client.call_tool(
                    visible_labels.TOOL, {"pdf_base64": base64.b64encode(sheet).decode("ascii")}
                )
                require(key not in rows, "Duplicate page")
                row = rows[key] = reduce_row(sheet, reply.structured_content)
                print(case, key, row["outcome"], len(row.get("figures", [])), flush=True)
    require(identity() == stamp, "Reader changed during replay")
    return out


def check_figures(items):
    require(type(items) is list and len(items) <= _width_cells.MAX_TILES, "Too many figures")
    fields = {
        "kind",
        "label",
        "value_mm",
        "printed",
        "method",
        "unit_basis",
        "bbox",
        "context_bbox",
    }
    chains = defaultdict(list)
    extents = defaultdict(list)
    for it in items:
        chain = "chain_bbox" in it
        partial = "extent_bbox" in it
        extra = {"chain_bbox", "variable"} if chain else {"extent_bbox"} if partial else set()
        require(
            it.keys() == fields | extra
            and it["kind"] == "width"
            and it["method"] == "ocr"
            and it["unit_basis"] == "value"
            and isinstance(it["value_mm"], str)
            and it["value_mm"] == _width_cells.mm(it["printed"], None),
            "Check printed width or unit",
        )
        ps.box(it["bbox"])
        ps.box(it["context_bbox"])
        a, b, c, d = it["bbox"]
        x, y, r, z = it["context_bbox"]
        require(x - 1 <= a < c <= r + 1 and y - 1 <= b < d <= z + 1, "Figure outside its cell")
        if chain:
            ps.box(it["chain_bbox"])
            require(type(it["variable"]) is bool, "Variable section flag required")
            chains[tuple(it["chain_bbox"])].append(it)
        elif partial:
            ps.box(it["extent_bbox"])
            extents[tuple(it["extent_bbox"])].append(it)
        else:
            require(
                _width_cells.LABEL.fullmatch(it["label"].upper())
                or (
                    it["label"] == "Width outside boundary fences"
                    and any(i["label"] == _open_sections.AVAILABLE for i in items)
                ),
                "Unknown width label",
            )
    require(len({tuple(it["bbox"]) for it in items}) == len(items), "Duplicated position")
    for group in chains.values():
        total, *parts = group
        v = total["variable"]
        a, b = int(total["value_mm"]), sum(int(p["value_mm"]) for p in parts)
        require(
            (
                total["label"] == "Overall width"
                or (not v and total["label"] in {_open_sections.MINIMUM, _open_sections.AVAILABLE})
            )
            and len(parts) >= 3
            and all(p["label"] == "Section width" and p["variable"] == v for p in parts)
            and (b < a if v else b == a),
            "Unverified dimension chain",
        )
    for group in extents.values():
        total, *parts = group
        require(
            total["label"] == "Overall width"
            and len(parts) >= 11
            and len(parts) % 2
            and all(
                p["label"] == "Section width" and _open_sections.PART.fullmatch(p["printed"])
                for p in parts
            )
            and _divided_sections._mirror(parts)
            and sum(int(p["value_mm"]) for p in parts) < int(total["value_mm"]),
            "Unverified partial extent",
        )


def check_row(row):
    keys = {"sha256", "outcome"}
    if row["outcome"] != "partial":
        require(
            row["outcome"] in {"render_limit", "unreadable", "stopped"} and row.keys() == keys,
            "Invalid failure",
        )
        return
    require(
        row.keys() == keys | {"engine", "title", "figures", "issues"}
        and re.fullmatch(r"tesseract [0-9.]+", row["engine"]),
        "Changed OCR receipt",
    )
    title = row["title"]
    if title is not None:
        require(
            title.keys() == {"drawing_id_sha256", "revision_sha256", "bbox", "revision_bbox"}
            and all(re.fullmatch("[0-9a-f]{64}", title[k + "_sha256"]) for k in FIELDS),
            "Incomplete title",
        )
        ps.box(title["bbox"])
        ps.box(title["revision_bbox"])
    check_figures(row["figures"])
    flags = row["issues"]
    require(
        type(flags) is list
        and set(flags) <= ISSUES
        and ("check_dimensions_manually" in flags) == (not row["figures"])
        and ("check_title_manually" in flags) == (title is None)
        and ("check_partial_extent" in flags) == any("extent_bbox" in it for it in row["figures"])
        and ("check_variable_width" in flags) == any(it.get("variable") for it in row["figures"]),
        "Missing or invalid review flag",
    )


def metrics(case, rows):
    road = case == "highways"
    refs = (json.loads(ps.scan.HIGHWAYS.read_bytes()) if road else sheets.manifest(case))["targets"]
    require(rows.keys() == refs.keys(), "Changed sheet inventory")
    if road:
        digest = sha(json.dumps({k: r["sha256"] for k, r in rows.items()}, sort_keys=True).encode())
        require(digest == HIGHWAY_SHEETS, "Changed National Highways input")
    totals = Counter()
    for key, ref in refs.items():
        row = rows[key]
        require(road or row["sha256"] == ref["sheet_sha256"], "Sheet digest changed")
        check_row(row)
        totals["sheets"] += 1
        totals[row["outcome"]] += 1
        totals.update(set(row.get("issues", [])))
        expected = [
            sha(ref[k].encode()) if road and ref[k] else ref.get(k + "_sha256") for k in FIELDS
        ]
        title = row.get("title")
        totals["pairs"] += int(all(expected))
        if title:
            got = [title[k + "_sha256"] for k in FIELDS]
            totals["correct_pair" if got == expected else "wrong_pair"] += 1
        items = row.get("figures", [])
        widths = [d for d in ref["dimensions"] if d["kind"] == "width"]
        totals["widths"] += len(widths)
        totals["reported"] += len(items)
        for outcome, _ in ps.locate(items, widths):
            totals[outcome] += 1
        for it in items:
            if not any(ps.scan.contains(it["bbox"], r["centre"]) for r in widths):
                totals["outside"] += 1
    return dict(+totals)


def verify(record, cases=KNOWN, *, original=False, saved=False):
    require(
        record.keys() == {"reader", "packages", "sets"}
        and record["reader"] == identity(original=original, saved=saved)
        and record["packages"].keys() == set(PACKAGES)
        and all(re.fullmatch(r"[0-9.]+", v) for v in record["packages"].values())
        and record["sets"].keys() == set(cases)
        and len(cases) == len(set(cases)),
        "Changed reader or inventory",
    )
    return {k: metrics(k, record["sets"][k]) for k in cases}


def checked_record(cases=KNOWN, source=ps.study.STUDY, *, retest=False):
    archive = RETESTS if retest else SAVED
    require(cases in archive, "Panel has not been replayed yet")
    name, digest = archive[cases]
    data = (source / (name + ".json")).read_bytes().replace(b"\r\n", b"\n")
    require(sha(data) == digest, "Changed visual receipt")
    record = json.loads(data)
    return record, verify(record, cases, original=not retest, saved=True)


def checked(cases=KNOWN, source=ps.study.STUDY):
    return checked_record(cases, source)[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", type=Path, help="Run local MCP and write a new receipt")
    mode.add_argument("--check", type=Path, help="Score a local result with the installed reader")
    mode.add_argument("--retest", action="store_true", help="Score the saved open section reader")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--fresh", action="store_true", help="Use the 27 later sheets")
    group.add_argument("--trial", choices=ps.titles.TRIALS, help="New drawings for both readers")
    parser.add_argument("--cache", type=Path, default=sheets.nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch and not args.run:
        parser.error("--fetch requires --run")
    cases = FRESH if args.fresh else KNOWN
    if args.trial:
        cases = ps.titles.TRIALS[args.trial]
    sheets.check_selection()
    if args.run:
        if args.run.exists():
            parser.error("Choose a new file")
        record = asyncio.run(run(args.cache, args.fetch, cases))
        scores = verify(record, cases)
        with args.run.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(record, f, sort_keys=True, indent=2)
            f.write("\n")
    elif args.check:
        scores = verify(json.loads(args.check.read_bytes()), cases)
    else:
        scores = checked_record(cases, retest=args.retest)[1]
    for key, counts in scores.items():
        print(key, counts)


if __name__ == "__main__":
    main()
