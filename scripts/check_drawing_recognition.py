"""Score pinned public sheets through the installed civil MCP. No network without --fetch.

See docs/validation/title-blocks.md for annotation rules, local cache and reproduction.
Use the same script, page bytes and dependency versions with each installed reader.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import sys
from collections import Counter
from pathlib import Path

import pypdf
import pypdfium2 as pdfium
from mcp import Client, StdioServerParameters
from PIL import Image

if __package__:
    from . import check_public_highways as nh
else:
    import check_public_highways as nh

PUBLIC = nh.SAMPLE.parent
HOSTS = nh.HOSTS | {
    "foi.tfl.gov.uk",
    "moderngov.rotherham.gov.uk",
    "www.monmouthshire.gov.uk",
    "www.gov.wales",
    "www.hull.gov.uk",
    "planningexplorer.barnsley.gov.uk",
    "planningdocs.exeter.gov.uk",
    "clipstonparishcouncil.gov.uk",
    "planningregister.cherwell.gov.uk",
}
CASES = {
    "national": (nh.SAMPLE, "highways-20261223"),
    "scans": (PUBLIC / "drawing-scans-2026-12-24.json", "highways-scans-20261224"),
    "holdout": (PUBLIC / "drawing-holdout-2026-12-24.json", "highways-holdout-20261224"),
    "test": (PUBLIC / "drawing-test-2026-12-24.json", "highways-test-20261224"),
    "final": (PUBLIC / "drawing-final-2026-12-24.json", "highways-final-20261224"),
    "audit": (PUBLIC / "drawing-audit-2026-12-24.json", "highways-audit-20261224"),
}
CASES["raster"] = CASES["test"]
CASES["raster_6k"] = CASES["test"]
SCAN_EDGES = {"raster": 3000, "raster_6k": 6000}
FIELDS = ("drawing_id", "revision", "as_built", "pair")


def render_scan(data, edge=3000):
    """An artificial image-only stress test of the same sheet, never a new observation."""
    with pdfium.PdfDocument(data) as doc:
        nh.require(len(doc) == 1, "Expected exactly one page")
        page = doc[0]
        bitmap = page.render(scale=edge / max(page.get_size()), grayscale=True, draw_annots=True)
        try:
            mono = bitmap.to_pil().convert("1", dither=Image.Dither.NONE)
            nh.require(mono.getextrema() == (0, 255), "Empty scan fixture")
        finally:
            bitmap.close()
    out = io.BytesIO()
    mono.save(out, "TIFF", dpi=(200, 200), compression="tiff_deflate")
    return nh.tiff_pdf(out.getvalue())


def sheets(case, root, fetch, *, source=None, hosts=HOSTS):
    path, folder = source or CASES[case]
    spec = json.loads(path.read_bytes())
    # Only fetch originals used by this split. The full 43-input replay is separate.
    pages = {}
    for name, ref in spec["targets"].items():
        key = name.partition("@")[0]
        if case not in SCAN_EDGES or spec["files"][key]["text_layer"]:
            pages.setdefault(key, []).append((name, ref))
    files = {k: spec["files"][k] for k in pages}
    for key, source_bytes in nh.iter_inputs(
        {"files": files}, root / folder, fetch, hosts=hosts, max_bytes=48 * 1024**2
    ):
        yield from _sheets_in_file(case, files[key], pages[key], source_bytes)
        del source_bytes


def _sheets_in_file(case, info, targets, source_bytes):
    reader = None
    for name, ref in targets:
        part = name.partition("@")[2]
        data = source_bytes
        if case == "national":
            # Retain the old label key. Test TIFF bytes directly, without any PDF wrapper.
            ref = {**ref, "as_built": ref.get("document_type") == "as-built"}
            name = name.removesuffix("@pdf")
        if part.isdigit() and info.get("total") != 1:
            if reader is None:
                reader = pypdf.PdfReader(io.BytesIO(data))
            writer = pypdf.PdfWriter()
            writer.add_page(reader.pages[int(part) - 1])
            data = nh.write_pdf(writer)
            del writer
        if case != "national":
            with pdfium.PdfDocument(data) as doc:
                nh.require(len(doc) == 1, f"Unexpected page count in {name}")
                page = doc[0]
                has_text = page.get_textpage().count_chars() > 0
                expected = ref.get("text_layer", info["text_layer"])
                nh.require(has_text == expected, f"Text-layer flag changed in {name}")
        if case in SCAN_EDGES:
            data = render_scan(data, SCAN_EDGES[case])
        nh.require(len(data) <= nh.MAX_PDF, f"Oversized sheet {name}")
        yield name, data, ref
    if reader is not None:
        reader.close()


def candidate(fields, key):
    field = fields.get(key, {})
    return field.get("value") if field.get("state") == "candidate" else None


def score(fields, ref):
    """An exact comparison, with absent reference values kept outside the positive denominator."""
    outcomes = {}
    for key in ("drawing_id", "revision"):
        value = candidate(fields, key)
        if key + "_sha256" in ref:
            expected = ref[key + "_sha256"]
            value = nh.digest(value.encode("utf-8")) if value is not None else None
        else:
            expected = ref[key]
        if expected is None:
            outcomes[key] = "spurious" if value is not None else "blank"
        elif value is None:
            outcomes[key] = "unresolved"
        else:
            outcomes[key] = "correct" if value == expected else "wrong"
    positive = candidate(fields, "document_type") == "as-built"
    if ref["as_built"]:
        outcomes["as_built"] = "correct" if positive else "unresolved"
    else:
        outcomes["as_built"] = "spurious" if positive else "negative"
    pair = {outcomes["drawing_id"], outcomes["revision"]}
    if not pair & {"spurious", "blank"}:
        outcomes["pair"] = (
            "wrong" if "wrong" in pair else ("correct" if pair == {"correct"} else "unresolved")
        )
    return outcomes


def summarize(rows):
    return {
        k: dict(Counter(r["score"][k] for r in rows.values() if k in r["score"])) for k in FIELDS
    }


def interrupted(result):
    """Only the worker's explicit stop response is a measurable abstention."""
    return (
        result
        and result.get("status") == "error"
        and result.get("error", {}).get("code") == "invalid_assurance_input"
        and result["error"]["message"]
        == "Document extraction stopped. Check the documents and try a smaller pack."
    )


async def measure(client, case, root, fetch, *, sample=None, extras=None):
    pack = nh.example("highways", "revised")
    rows = {}
    for name, data, ref in sample if sample is not None else sheets(case, root, fetch):
        encoded = nh.encode(data)
        reply = await client.call_tool("extract_asset_drawing", {"pdf_base64": encoded})
        result = reply.structured_content
        sha = nh.digest(data)
        if interrupted(result):
            # All panels count worker stops in the denominator.
            # Do not invent a reader-side hash, a successful read or a query.
            result = {
                "status": "stopped",
                "fields": {},
                "problems": [{"problem": "worker_stopped"}],
            }
        else:
            nh.require(
                result and result.get("sha256") == sha and result["status"] in {"ok", "partial"},
                f"Unexpected extraction for {name}",
            )
        args = {**pack, "documents": {**pack["documents"], "issued": encoded}}
        check = (await client.call_tool("asset_assurance", args)).structured_content
        if interrupted(check):
            queries = []
        else:
            nh.require(
                check
                and check.get("decision") == "resolve_queries"
                and check["queries"]
                and check["technical_acceptance"] is None
                and check["register_updated"] is False
                and all(c["proposed_edit"] is None for c in check["comparisons"])
                and check["documents"]["issued"]["sha256"] == sha,
                f"Unexpected decision for {name}",
            )
            queries = sorted({q["code"] for q in check["queries"]})
        fields = result["fields"]
        # Retain diagnostic codes, never arbitrary OCR text or copies of the pages.
        rows[name] = {
            "sha256": sha,
            "status": result["status"],
            "score": score(fields, ref),
            "methods": {
                k: sorted({o.get("method", "text") for o in fields[k]["occurrences"]})
                for k in ("drawing_id", "revision", "document_type")
                if candidate(fields, k) is not None
            },
            "issues": sorted({p["problem"] for p in result["problems"]}),
            "queries": queries,
            **({"assurance_stopped": True} if not queries and extras is None else {}),
        }
        if extras is not None:
            rows[name].update(extras(result, ref))
        print(case, name, rows[name]["score"], flush=True)
    nh.require(rows, f"No rows in {case}")
    summary = summarize(rows)
    print(case, len(rows), summary, flush=True)
    return {"summary": summary, "rows": rows}


async def run(args):
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    results = {}
    async with Client(server, read_timeout_seconds=95) as client:
        for case in args.sets or CASES:
            results[case] = await measure(client, case, args.cache, args.fetch)
    return {"transport": "stdio", "parser": pypdf.__version__, "sets": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true", help="Download missing public documents")
    parser.add_argument("--sets", nargs="+", choices=CASES, help="Defaults to all sets")
    parser.add_argument("--out", type=Path, help="Create a new receipt")
    parser.add_argument("--check", type=Path, help="Compare with a saved receipt")
    args = parser.parse_args()
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    report = asyncio.run(run(args))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(report, out, indent=2, sort_keys=True)
            out.write("\n")
    if args.check:
        nh.require(report == json.loads(args.check.read_bytes()), "Receipt differs. Investigate.")
        print("Matches the previous receipt.")


if __name__ == "__main__":
    main()
