"""Reproduce optional PDF title and width checks without sharing drawings.

A run over the original files and a run over extracted pages exercise
different transports. Never substitute one result for the other.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import gzip
import io
import json
import re
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path

from mcp import Client, StdioServerParameters
from pypdf import PdfReader, PdfWriter

if __package__:
    from . import check_printed_dimensions as dims
else:
    import check_printed_dimensions as dims

sheets, titles, require = dims.sheets, dims.titles, dims.require
STUDY = dims.study.STUDY
ORIGINAL = sheets.CAPTION_TRIAL
HOLDOUT = sheets.SECTION_TRIAL
REVISIONS = sheets.SOURCE_CONTROLS
EARLIER = (
    *sheets.OPENING_TRIAL,
    *sheets.STRUCTURE_TRIAL,
    *sheets.GRID_TRIAL,
    *sheets.WIDTH_TRIAL,
    *sheets.SOURCE_TRIAL,
    *sheets.CROSS_CHECK,
    *titles.CASES,
)
HASHES = {
    "before": (
        "d6a0003d6c0c91c5f439ff2347ea19fbb5668d402b43e63de0c3c8cb1b13b75e",
        "e4f49c55c66e4f7bf810f56d3a49cc47fb15b8d26e0b220dc0072bec7b60ae67",
    ),
    "after": (
        "e70255d27e42a6a137bb8e26e2ec89361227205c33a3b7700641af5f2607cdf7",
        "d399900a71c0ede62f58cfd04cf36f6cb1e322e62c63355d80f530c4c09a12d3",
    ),
}
LOCKS = {
    "section-repeats": (
        "91f3a51b8ff1b994ae30d00cd53ff4714c01c3923398fcdde213dc878d82ef40",
        EARLIER,
        False,
    ),
    "section-sources": (
        "29c09916612e4f7e75e8100c0c56b3a6937994a3d6daf14d6463e40aae1559c8",
        ORIGINAL,
        True,
    ),
}


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def fingerprints():
    return {
        "dimensions": dims.reader(),
        "title": titles.reader(),
        "packages": {k: version(k) for k in ("pypdf", "mcp", "pypdfium2")},
    }


def reader(details, side):
    require(
        set(details) == {"dimensions", "title", "packages"}
        and set(details["packages"]) == {"pypdf", "mcp", "pypdfium2"}
        and all(
            isinstance(v, str) and v and v.replace(".", "").isdigit()
            for v in details["packages"].values()
        ),
        "Invalid PDF reader",
    )
    require(
        tuple(titles.sha(encode(details[v]).rstrip(b"\n")) for v in ("dimensions", "title"))
        == HASHES[side],
        "Unexpected source check version",
    )


def single(data, page, ref):
    """Write an isolated PDF, including when the standard OCR input was a TIFF."""
    with PdfReader(io.BytesIO(data)) as pdf, PdfWriter() as writer:
        writer.add_page(pdf.pages[page - 1])
        raw = sheets.nh.write_pdf(writer)
    expected = ref.get("pdf_sha256", ref["sheet_sha256"])
    require(
        titles.sha(raw) == expected and 0 < len(raw) <= dims.drawing.MAX_TOTAL,
        "Different or oversized page",
    )
    return raw


async def combined(client, raw):
    """Exercise both checks over civil MCP stdio with a single input."""
    info = {"sha256": titles.sha(raw), "bytes": len(raw), "total": 1}
    result = (
        await client.call_tool(
            dims.bridge_dimensions.TOOL,
            {"page": 1, "pdf_base64": base64.b64encode(raw).decode("ascii"), "include_title": True},
        )
    ).structured_content
    if result.get("status") == "error":
        require(result["error"]["code"] == "source_dimensions", "Unexpected error")
        title = {"outcome": "stopped", "fields": {}}
        figures = {"via": "stdio", "outcome": "stopped", "figures": []}
    else:
        review = result["title_review"]
        title = (
            {"outcome": "stopped", "fields": {}}
            if review["outcome"] == "unavailable"
            else titles.reduce_title(review, info, 1)
        )
        figures = dims.reduce_row(result, info, 1)
    return {"sha256": info["sha256"], "bytes": len(raw), "title": title, "dimensions": figures}


async def run_pages(cache, fetch=False, cases=ORIGINAL):
    start = fingerprints()
    reader(start, "after")
    sets = {}
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=75) as client:
        for case in cases:
            spec = sheets.manifest(case)
            rows = sets[case] = {}
            for key, doc in sheets.nh.iter_inputs(
                spec,
                cache / sheets.CACHE,
                fetch,
                hosts=sheets.HOSTS[case],
                max_bytes=dims.page_reader.MAX_SOURCE,
            ):
                for n in spec["files"][key]["pages"]:
                    page = f"{key}@{n}"
                    ref = spec["targets"][page]
                    if oversized(ref):
                        print(case, page, "over MCP size limit", flush=True)
                        continue
                    raw = single(doc, n, ref) if spec["files"][key]["total"] > 1 else doc
                    rows[page] = await combined(client, raw)
                    print(
                        case,
                        page,
                        rows[page]["title"]["outcome"],
                        len(rows[page]["dimensions"]["figures"]),
                        flush=True,
                    )
    require(fingerprints() == start, "Reader changed during run")
    return {"reader": start, "sets": sets}


async def run_originals(cache, fetch=False, cases=ORIGINAL):
    start = fingerprints()
    reader(start, "after")
    figures = await dims.run(cache, fetch, {"pages": cases})
    labels = titles.run(cache, fetch, cases=cases)
    require(fingerprints() == start, "Reader changed during run")
    return combine(figures, labels)


def combine(figures, labels):
    require(figures["sets"].keys() == labels["sets"].keys(), "Different source trials")
    sets = {}
    for case, rows in figures["sets"].items():
        spec = sheets.manifest(case)
        title = labels["sets"][case]
        require(rows.keys() == title.keys(), "Different pages")
        sets[case] = {}
        for k, measurements in rows.items():
            doc = spec["files"][k.split("@")[0]]
            sets[case][k] = {
                "bytes": doc["bytes"],
                "sha256": doc["sha256"],
                "title": title[k],
                "dimensions": measurements,
            }
    return {
        "reader": {
            "title": labels["reader"],
            "dimensions": figures["reader"],
            "packages": figures["packages"],
        },
        "sets": sets,
    }


def grades(row, ref, doc, *, page_only=False):
    require(
        row.keys() == {"bytes", "sha256", "title", "dimensions"} and type(row["bytes"]) is int,
        "Bad fields",
    )
    if page_only:
        require(
            0 < row["bytes"] <= dims.drawing.MAX_TOTAL
            and row["sha256"] == ref.get("pdf_sha256", ref["sheet_sha256"])
            and (not ref.get("review_input") or row["bytes"] == ref["page_bytes"]),
            "Unverified isolated page",
        )
    else:
        require(
            row["sha256"] == doc["sha256"] and row["bytes"] == doc["bytes"], "Unverified original"
        )
    title = titles.classify(row["title"], ref, updated=True)
    measured = row["dimensions"]
    dims.check_row(measured, row)
    calls = list(dims.locate(measured["figures"], ref["dimensions"]))
    return title, calls


def oversized(ref):
    """A TIFF surrogate is never silently substituted for a native PDF."""
    return ref.get("page_bytes", 0) > dims.drawing.MAX_TOTAL


def context_grade(ref, figure):
    """In addition to the fixed point test, require the named feature and its constraint."""
    if figure is None:
        return "unresolved"
    text = re.sub(r"[^a-z0-9]+", " ", figure["label"].lower()).strip()
    text = text.replace("hard strip", "hardstrip")
    if not re.search(rf"\b{re.escape(ref['feature'])}\b", text):
        return "other_feature"
    if ref["feature"] == "verge" and "hard verge" in text:
        return "other_feature"
    qualification = ref.get("qualifier")
    constraints = {
        "minimum": r"\bmin(?:imum)?\b",
        "if applicable": r"\bif applicable\b",
        "where applicable": r"\bwhere applicable\b",
    }
    present = {name for name, pattern in constraints.items() if re.search(pattern, text)}
    if present != ({qualification} if qualification else set()):
        return "wrong_constraint"
    return "correct"


def scores(record, side, cases, *, page_only=False):
    require(
        set(record) == {"reader", "sets"}
        and record["sets"].keys() == set(cases)
        and len(set(cases)) == len(cases),
        "Different trial",
    )
    reader(record["reader"], side)
    counts = Counter()
    outcomes = {}
    for case in cases:
        spec = sheets.manifest(case)
        rows = record["sets"][case]
        excluded = {k for k, ref in spec["targets"].items() if page_only and oversized(ref)}
        require(rows.keys() == spec["targets"].keys() - excluded, "Changed sample")
        if excluded:
            counts["over_limit"] += len(excluded)
        for k, ref in spec["targets"].items():
            if k in excluded:
                continue
            doc = spec["files"][k.split("@")[0]]
            row = rows[k]
            title, calls = grades(row, ref, doc, page_only=page_only)
            require(k not in outcomes, "Repeated page")
            outcomes[k] = title, [g for g, _ in calls]
            entries = row["dimensions"]["figures"]
            counts.update(
                {
                    "pages": 1,
                    "pair_eligible": int("pair" in title),
                    "dimension_pages": int(bool(calls)),
                    "selected": len(calls),
                    "suggestions": len(entries),
                    "unmatched_suggestions": len(entries) - sum(i is not None for _, i in calls),
                    "duplicate_print": sum(bool(it.get("duplicate_print")) for it in entries),
                    "title_stopped": int(row["title"]["outcome"] == "stopped"),
                    "dimensions_stopped": int(row["dimensions"]["outcome"] == "stopped"),
                    "via_" + row["dimensions"]["via"]: 1,
                }
            )
            for key, grade in title.items():
                counts[key + "_" + grade] += 1
            for grade, _ in calls:
                counts["dimension_" + grade] += 1
            for point, (_, index) in zip(ref["dimensions"], calls, strict=True):
                if "feature" in point:
                    grade = context_grade(point, entries[index] if index is not None else None)
                    prefix = "qualified" if point.get("qualifier") else "fixed"
                    counts[prefix + "_" + grade] += 1
    return dict(counts), outcomes


def compare(records, cases, *, with_pages=False):
    roles = {"before", "after", "individual"} if with_pages else {"before", "after"}
    require(records.keys() == roles, "Missing run")
    summaries, grades_by_run = {}, {}
    for name in sorted(roles):
        key = "before" if name == "before" else "after"
        require(
            records[name]["reader"]["packages"] == records["after"]["reader"]["packages"],
            "Different packages",
        )
        summaries[name], grades_by_run[name] = scores(
            records[name], key, cases, page_only=name == "individual"
        )
    changes = Counter()
    for case in cases:
        for k, after in records["after"]["sets"][case].items():
            original = records["before"]["sets"][case][k]
            if with_pages and k in records["individual"]["sets"][case]:
                single = records["individual"]["sets"][case][k]
                changes["different_titles"] += single["title"] != after["title"]
                # A split page can legitimately lose original opening preferences.
                # The check below compares every suggestion and the extraction outcome.
                changes["different_dimensions"] += any(
                    single["dimensions"][f] != after["dimensions"][f]
                    for f in ("outcome", "figures")
                )
                changes["different_view_warning"] += any(
                    single[f].get("check_pdf_view") != after[f].get("check_pdf_view")
                    for f in ("dimensions", "title")
                )
            for f in ("title", "dimensions"):
                changes["changed_" + f + "_pages"] += original[f] != after[f]
            old, old_dims = grades_by_run["before"][k]
            new, new_dims = grades_by_run["after"][k]
            checks = [(field, old[field], new[field]) for field in old]
            checks.extend(("dimension", a, b) for a, b in zip(old_dims, new_dims, strict=True))
            for name, before, now in checks:
                changes[name + "_gained"] += before != "correct" and now == "correct"
                changes[name + "_lost"] += before == "correct" and now != "correct"
    return {**summaries, "changes": dict(changes)}


def pack(records, filename, cases, *, with_pages=False):
    result = compare(records, cases, with_pages=with_pages)
    payload = gzip.compress(encode(records), mtime=0)
    summary = {"receipts_sha256": titles.sha(payload), "scores": result}
    with filename.with_suffix(".json.gz").open("xb") as out:
        out.write(payload)
    with filename.open("xb") as out:
        out.write(encode(summary))
    return summary


def checked(name, source=STUDY):
    locked, cases, with_pages = LOCKS[name]
    path = source / (name + ".json")
    data = path.read_bytes().replace(b"\r\n", b"\n")
    require(titles.sha(data) == locked, "Changed source comparison")
    summary = json.loads(data)
    payload = path.with_suffix(".json.gz").read_bytes()
    require(titles.sha(payload) == summary["receipts_sha256"], "Changed source receipts")
    records = json.loads(gzip.decompress(payload))
    scores = compare(records, cases, with_pages=with_pages)
    require(scores == summary["scores"], "Different source scores")
    return records, scores


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path, help="Replay the installed reader into a new JSON file")
    samples = p.add_mutually_exclusive_group()
    samples.add_argument("--earlier", action="store_true", help="Use the 322 previous pages")
    samples.add_argument("--holdout", action="store_true", help="Use the 72 new road sheets")
    samples.add_argument("--revisions", action="store_true", help="Use two A27 revision controls")
    p.add_argument(
        "--individual", action="store_true", help="Use single-page PDFs and include_title"
    )
    p.add_argument("--cache", type=Path, default=Path("data/raw"))
    p.add_argument(
        "--fetch", action="store_true", help="Allow retrieval of missing primary sources"
    )
    args = p.parse_args()
    if args.run:
        if (args.individual and (args.earlier or args.revisions)) or args.run.exists():
            p.error("Use a new destination. Single-page tests cover the plans and holdout.")
        cases = EARLIER if args.earlier else ORIGINAL
        if args.holdout:
            cases = HOLDOUT
        if args.revisions:
            cases = REVISIONS
        runner = run_pages if args.individual else run_originals
        result = asyncio.run(runner(args.cache, args.fetch, cases))
        print(scores(result, "after", cases, page_only=args.individual)[0])
        with args.run.open("xb") as out:
            out.write(encode(result))
    else:
        if args.fetch or args.individual or args.earlier or args.holdout or args.revisions:
            p.error("Supply --run for a live trial")
        for name in LOCKS:
            print(name, checked(name)[1])


if __name__ == "__main__":
    main()
