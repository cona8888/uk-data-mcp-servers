"""Build the offline Groundwork drawing comparison from public receipts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from . import compare_scan_review as compare
else:
    import compare_scan_review as compare

scan = compare.scan
TEMPLATE = Path(__file__).with_name("scan_results.html")
GROUPS = ("supplement", "highways", "structures", "stamps", "transfer")
LABELS = {
    "eng-nh-0": "A46 cross sections",
    "proj-nh-0": "A585 plans",
    "proj-nh-2": "A47 plans",
    "proj-nh-3": "A47 sections",
    "proj-nh-4": "M54 to M6 link",
    "study-n-4": "Beaver Road 1",
    "study-o-1": "Beaver Road 2",
    "study-o-5": "Sheffield signs",
    "study-j-0": "Southport Drive",
    "a303": "A303 drainage",
    "a34-616": "A34 drainage",
    "a34-665": "A34 balancing pond",
    "a34-679": "A34 pond sections",
    "handy": "M40 Handy Cross",
    "dene": "A1 North Dene",
    "str-913": "Allerdene Viaduct",
    "str-914": "Allerdene Culvert",
    "str-916": "Northside Bridge",
    "str-918": "Longbank Underpass",
    "str-942": "Eighton Lodge",
}


def source_link(url, page):
    parts = urlsplit(url)
    compare.require(
        parts.scheme == "https"
        and parts.netloc in scan.HOSTS
        and not parts.fragment
        and not any(ch.isspace() or ch in "\\<>'\"" for ch in url)
        and int(page) > 0,
        "Unexpected public source",
    )
    return f"{url}#page={int(page)}"


def result(row):
    """Expose only the fields needed to score and interpret one sheet."""
    return {
        "score": row["score"],
        "stamp": bool(set(row["mark_matches"]) & {"stamp", "watermark"}),
        "hint": row["hint_only"],
        "stopped": row["status"] == "stopped",
        "challenged": bool(row["queries"]),
        "marks": row["mark_matches"],
        "methods": row["methods"],
        "targets": [t["located"] for t in row["targets"]],
        "issues": row["issues"],
    }


def collect(group, *, originals_only=False):
    prefix = "scan-" + group
    manifest = compare.GROUPS[prefix][0]
    spec = compare.read(manifest)
    owner_test = manifest == scan.HIGHWAYS
    if owner_test:
        compare.verify_highway_targets(spec)
    else:
        compare.verify_release(spec, manifest)
    audit = compare.read(compare.PUBLIC / "scan-figure-review-2026-12-26.json")
    compare.require(audit["reader"] == compare.FINAL, "Wrong visual audit version")
    pages = {}
    for key, ref in spec["targets"].items():
        file, _, page = key.partition("@")
        page = int(page or 1)
        source = spec["files"][file]
        tag = "A47 Cantley Lane" if file.startswith("cantley") else LABELS.get(file)
        pages[key] = {
            "key": key,
            "file": file,
            "label": tag or urlsplit(source["url"]).hostname.removeprefix("www."),
            "page": page,
            "format": "TIFF" if source["kind"] == "tiff" else "PDF",
            "url": source_link(source["url"], page),
            "text": ref["text_layer"],
            "prior": owner_test or bool(ref.get("prior_file")),
            "overlap": bool(ref.get("prior_number") or ref.get("related_scheme")),
            "highways": owner_test or bool(ref.get("highways")),
            "positive": ref["as_built"],
            "stamp": any(m["kind"] in ("stamp", "watermark") for m in ref["marks"]),
            "note": ref.get("note", ""),
            "marks": ref["marks"],
            "targets": ref["dimensions"],
            "titleOnly": bool(ref.get("title_only")),
            "runs": {},
        }
    for copies in [False] if originals_only else [False, True]:
        name = compare.COPY_GROUPS[prefix] if copies else prefix
        old, new = (compare.receipt(name, version) for version in ("before", compare.FINAL))
        for receipt in (old, new):
            compare.verify_panel(receipt, manifest, copies)
        for case, panel in new["sets"].items():
            before, after = old["sets"][case]["rows"], panel["rows"]
            compare.paired(before, after)
            review = audit["cases"].get(case)
            compare.require(review is not None, "Missing figure audit")
            compare.verify_figure_review(after, review)
            kind = case.partition("_")[2] or "original"
            for key, row in after.items():
                pages[key]["runs"][kind] = {
                    "before": result(before[key]),
                    "after": result(row),
                    "figures": row["readings"],
                    "outside": row["off_panel"],
                    "exceptions": review["pages"].get(key, {}).get("exceptions", {}),
                }
    return list(pages.values())


def render(data):
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")
    template = TEMPLATE.read_text(encoding="utf-8")
    compare.require(template.count("/*PUBLIC_ROWS*/") == 1, "Unexpected template")
    return template.replace("/*PUBLIC_ROWS*/", payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New .html file")
    args = parser.parse_args()
    if args.out.exists() or args.out.suffix.lower() != ".html":
        parser.error("Choose a new .html file.")
    data = {group: collect(group) for group in GROUPS}
    page = render(data)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print(f"Saved {sum(map(len, data.values()))} source sheets and their paired tests.")


if __name__ == "__main__":
    main()
