"""Score the optional source-PDF title check separately from the frozen MCP trials.

Default to offline verification. Use --run PATH for a fresh pass over the
original files. Keep the first-run scores for the TIFFs and PDFs unchanged.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from uk_data_mcp import _page_worker, drawing_page, title_review

if __package__:
    from . import compare_bridge_sheets as study
else:
    import compare_bridge_sheets as study

sheets, require = study.sheets, study.require
sha = sheets.nh.digest
SAVED = study.STUDY / "source-titles.json"
FIRST = study.STUDY / "source-titles-first.json"
EARLIER = {
    "uk_data_mcp._page_worker": "d65ea2d4b3fdbcfb3f45ece1618ae6b62543795a0f10a456b17142b4e42428f5",
    "uk_data_mcp.drawing_page": "0d98858f7872d477bcd927409601bcf7905012fee50c0b61552596fa9440a7f5",
    "uk_data_mcp.title_review": "655f83c8191460983d5c856d124aefcbfb6d8505aa92482d7404d2786bdfa13e",
}
CASES = (*sheets.PROSPECTIVE, *sheets.REGIONAL, *sheets.WORDING)
KEYS = ("drawing_id", "revision")


def reader():
    return {
        module.__name__: sha(Path(module.__file__).read_bytes().replace(b"\r\n", b"\n"))
        for module in (_page_worker, drawing_page, title_review)
    }


def trial(data, info, page):
    try:
        result = drawing_page.check_pdf_title(data, page, info["sha256"])
    except ValueError:
        return {"outcome": "stopped", "fields": {}}
    require(
        result["kind"] == "source_title_review"
        and result["review_required"] is True
        and result["source_document"]
        == {"page": page, "pages": info["total"], "sha256": info["sha256"]},
        "Unverified page",
    )
    return {
        "outcome": result["outcome"],
        **({"check_pdf_view": True} if result.get("check_pdf_view") else {}),
        "fields": {
            key: {"sha256": sha(item["value"].encode("utf-8")), "bbox": item["bbox"]}
            for key, item in result["fields"].items()
        },
    }


def run(cache, fetch, *, cases=CASES):
    version = reader()
    results = {}
    for case in cases:
        spec = sheets.manifest(case)
        rows = results[case] = {}
        for key, data in sheets.nh.iter_inputs(
            spec,
            cache / sheets.CACHE,
            fetch,
            hosts=sheets.HOSTS[case],
            max_bytes=drawing_page.MAX_SOURCE,
        ):
            info = spec["files"][key]
            for page in info["pages"]:
                name = f"{key}@{page}"
                require(name in spec["targets"] and name not in rows, "Unexpected source page")
                rows[name] = trial(data, info, page)
            print(case, key, len(rows), flush=True)
    require(reader() == version, "Source title check changed during run")
    return {"reader": version, "sets": results}


def classify(row, ref):
    fields = row["fields"]
    require(
        (
            set(row) == {"fields", "outcome"}
            or (
                set(row) == {"fields", "outcome", "check_pdf_view"}
                and row["check_pdf_view"] is True
                and row["outcome"] != "stopped"
            )
        )
        and set(fields) <= set(KEYS)
        and (
            row["outcome"] == "check_original"
            if fields
            else row["outcome"] in ("uncertain_text", "no_clear_cells", "stopped")
        ),
        "Invalid title outcome",
    )
    scores = {}
    for key in KEYS:
        target = ref[f"{key}_sha256"]
        if key not in fields:
            scores[key] = "unresolved" if target else "blank"
            continue
        item = fields[key]
        x, y, r, b = item["bbox"]
        require(
            set(item) == {"bbox", "sha256"}
            and re.fullmatch("[0-9a-f]{64}", item["sha256"])
            and all(type(v) is int for v in item["bbox"])
            and 600 <= x < r <= 1000
            and 740 <= y < b <= 1000,
            "Invalid located title",
        )
        scores[key] = "correct" if item["sha256"] == target else "wrong" if target else "spurious"
    if all(ref[f"{k}_sha256"] is not None for k in KEYS):
        scores["pair"] = (
            "incomplete"
            if len(fields) < 2
            else "wrong"
            if "wrong" in scores.values()
            else "correct"
        )
    return scores


def verify(record, *, earlier=False, cases=CASES):
    require(
        record["reader"] == (EARLIER if earlier else reader())
        and set(record["sets"]) == set(cases),
        "Wrong trial",
    )
    results = {}
    for case in cases:
        targets = sheets.manifest(case)["targets"]
        rows = record["sets"][case]
        require(rows.keys() == targets.keys(), "Missing or additional title check")
        for key, ref in targets.items():
            label = case + ("_oversize" if ref.get("review_input") else "_pdf")
            entry = results.setdefault(label, Counter())
            entry["pages"] += 1
            entry[rows[key]["outcome"]] += 1
            if rows[key].get("check_pdf_view"):
                entry["check_pdf_view"] += 1
            for field, score in classify(rows[key], ref).items():
                entry[f"{field}_{score}"] += 1
    return {k: dict(v) for k, v in sorted(results.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", type=Path, help="Read the original PDFs into a new result file")
    action.add_argument("--check", type=Path)
    parser.add_argument(
        "--further", action="store_true", help="Use the 28 further sheets reserved after both fixes"
    )
    parser.add_argument("--cache", type=Path, default=Path("data/raw"))
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch and not args.run:
        parser.error("--fetch requires --run")
    if args.run and args.run.exists():
        parser.error("Choose a new output file")
    cases = sheets.CROSS_CHECK if args.further else CASES
    path = args.check or (study.STUDY / "source-titles-further.json" if args.further else SAVED)
    record = run(args.cache, args.fetch, cases=cases) if args.run else study.read(path)
    summary = verify(
        record, earlier=not args.run and path.resolve() == FIRST.resolve(), cases=cases
    )
    if args.run:
        with args.run.open("x", encoding="utf-8", newline="\n") as f:
            json.dump({**record, "summary": summary}, f, indent=2, sort_keys=True)
            f.write("\n")
    else:
        require(record["summary"] == summary, "Source title scores differ")
    for case, counts in summary.items():
        print(case, counts)


if __name__ == "__main__":
    main()
