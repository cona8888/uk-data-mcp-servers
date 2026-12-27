"""Rebuild the offline historical bridge comparison from checked, public score files."""

from __future__ import annotations

import argparse
from pathlib import Path

if __package__:
    from . import compare_bridge_scans as compare
    from . import scan_results as view
else:
    import compare_bridge_scans as compare
    import scan_results as view

SUITES = {
    "structures": (
        "A1 historical scans · 32",
        "Repeat test on five reports. Twenty sheets share one amendment. A revision history hint earns no credit for as-built status.",
    ),
    "new": (
        "New UK sheets · 104",
        "First test after the final code freeze. Four repeated identifiers are separate. Several pages come from the same projects. No UK sheet here has qualifying as-built wording.",
    ),
    "highways": (
        "National Highways · 16",
        "Repeat test of the original owner sheets. Six have visible record wording. The original benchmark also counts one drawing with only an AB suffix.",
    ),
    "forth_only": (
        "Forth Road Bridge · 14",
        "Separate archive check. Four sheets warn that the original records are not as built. No positive status is expected on any of these sheets.",
    ),
    "next_a1": (
        "More A1 scans · 13",
        "Extra sheets from two familiar reports. Twelve have imperial measurements. No separate issue is expected on any of the thirteen sheets.",
    ),
    "next_scotland": (
        "More Scottish records · 7",
        "Additional pages from two familiar files. Six boxed marks and one status entry. One kerb detail has appeared before under the same number.",
    ),
    "known": (
        "Repeated UK numbers · 4",
        "Separate confirmation sheets with previously seen identifiers. Excluded from the 104 new UK sheets.",
    ),
    "archive": (
        "Louisiana historic scans · 34",
        "Two archive files. The 25 as-built marks repeat on one contract. Test of imperial drawings outside UK scoring.",
    ),
    "trial": (
        "First UK trial · 73",
        "Earlier reader af41a95 on its first exposure to these files. One disputed issue on sheet tr059@33 remains as originally scored.",
    ),
    "development": (
        "UK trial retest · 73",
        "The same trial files after development. These are repeat results. One disputed issue on tr059@33 remains as originally scored.",
    ),
    "smithy": (
        "Smithy Lane · 11",
        "New pages from a previously used report, seen during development. Revision history does not establish current status.",
    ),
    "trial_us": (
        "US trial retest · 16",
        "Additional US drawings seen during development. Excluded from the UK results.",
    ),
    "supplement": (
        "Earlier UK set · 122",
        "Repeat of the earlier UK set. The highway subset consists of designs with no qualifying as-built wording.",
    ),
    "stamps": (
        "Earlier UK stamps · 42",
        "Repeat test selected for UK stamping conventions. One sheet is scored for title and marks only.",
    ),
    "transfer": (
        "Earlier overseas set · 32",
        "Repeat test of Canadian and US drawing conventions. These scores are separate from the UK comparison.",
    ),
}
NAMES = {
    **view.LABELS,
    "tr059": "A1 Morpeth to Ellingham",
    "TR010065-000122": "A46 Newark",
    "TR010031-000941": "Allerdene steelwork",
    "TR010031-000912": "Kingsway Viaduct",
    "TR010056-001592": "A417 Missing Link",
    "TR010060-002626": "A12 Chelmsford to A120",
    "TR010034-001085": "A57 Link Roads",
    "a38extra": "A38 Derby Junctions",
    "A1wall": "A1 retaining walls",
    "tollgate": "Tollgate Farm",
    "blackthorn": "Blackthorn and Piddington",
    "hoemill": "Hoe Mill Bridge",
    "essex": "Essex proposed bridge",
    "essexext": "Essex existing bridge",
    "la38": "Pass Manchac",
    "la27": "Louisiana overpass",
    "x21-1": "Smithy Lane",
    "overbridge": "Newton’s overbridge",
    "blackfriars": "Blackfriars Bridge",
    "leeds1": "Crawshaw Woods",
    "itchen": "Allbrook Bridge",
    "forth": "Forth Road Bridge",
    "frb-end": "Forth Road Bridge · end link",
    "frb-study": "Forth Road Bridge · feasibility study",
    "frb-joint": "Forth Road Bridge · joint replacement",
    "s5-a2": "M8, M73 and M74",
    "s5-b3": "Foveran drainage",
    "lea": "Lea Joyner Bridge",
    "record17": "Illinois structures",
    "horseranch": "California drainage",
}
GROUPS = (
    "structures",
    "confirmation",
    "highways",
    "challenge",
    "archive",
    "supplement",
    "stamps",
    "transfer",
)


def suite(group, file, ref):
    if group == "archive":
        return file["group"]
    if group in ("confirmation", "challenge"):
        if file["group"] in compare.NEW_UK:
            if group == "confirmation":
                return "known" if ref.get("known_identifier") else "new"
            return "development"
        if group == "confirmation":
            return "archive"
        return "smithy" if file["group"] == "smithy" else "trial_us"
    return group


def collect(rows, reviews):
    """Only drawing inputs with four paired runs. Keep overlapping material separate."""
    data = {k: [] for k in SUITES}
    for group in GROUPS:
        if group in compare.bridge.REFERENCES:
            spec = compare.check_manifest(group)
        else:
            spec = compare.read(compare.previous.GROUPS["scan-" + group][0])
        for k, ref in spec["targets"].items():
            if ref.get("non_drawing"):
                continue
            f, _, page = k.partition("@")
            file = spec["files"][f]
            section = suite(group, file, ref)
            labels = [section] + (["trial"] if section == "development" else [])
            scheme = file.get("group")
            prior = (
                group not in compare.bridge.REFERENCES
                or scheme == "smithy"
                or bool(file.get("continuation"))
            )
            note = ref.get("note") or file.get("note", "")
            for name in labels:
                item = {
                    "key": k,
                    "file": f,
                    "label": NAMES.get(f, "A47 Cantley Lane" if f.startswith("cantley") else f),
                    "page": int(page or 1),
                    "url": view.source_link(file["url"], page or 1, compare.bridge.HOSTS),
                    "format": "TIFF" if file["kind"] == "tiff" else "PDF",
                    "text": ref["text_layer"],
                    "prior": prior,
                    "overlap": bool(
                        file.get("known_project")
                        or ref.get("known_identifier")
                        or scheme in ("newark", "smithy")
                    ),
                    "highways": bool(
                        group == "highways"
                        or ref.get("highways")
                        or scheme in compare.HIGHWAYS
                        or f == "TR010031-000941"
                    ),
                    "positive": ref["as_built"],
                    "stamp": any(mark["kind"] in ("stamp", "watermark") for mark in ref["marks"]),
                    "history": bool(ref.get("revision_history")),
                    "note": note,
                    "marks": ref["marks"],
                    "targets": ref["dimensions"],
                    "titleOnly": bool(ref.get("title_only")),
                    "basis": SUITES[name][1],
                    "runs": {},
                }
                if k == "tr059@33":
                    item["dispute"] = (
                        "Check the issue cell. The locked reference reads 0. The drawing appears to show 1. "
                        "The original scoring is preserved."
                    )
                for render in ("original", *compare.scan.RENDERS):
                    case = group if render == "original" else f"{group}_{render}"
                    if name == "trial":
                        case = "trial_" + case
                    a, b = rows[case]
                    after = reviews.get("cases", {}).get(case, {}).get("pages", {}).get(k)
                    first = case.removeprefix("trial_")
                    before = reviews.get("before", {}).get(first, {}).get("pages", {}).get(k)
                    item["runs"][render] = {
                        "before": view.result(a[k]),
                        "after": view.result(b[k]),
                        "earlierFigures": a[k]["readings"],
                        "earlierOutside": a[k]["off_panel"],
                        "earlierExceptions": before["exceptions"] if before else None,
                        "figures": b[k]["readings"],
                        "outside": b[k]["off_panel"],
                        "exceptions": after["exceptions"] if after else None,
                    }
                data[name].append(item)
    return data


def render(source=compare.EVIDENCE):
    report, rows = compare.compute(include_rows=True, source=source)
    reviews = {}
    if "visual_audit" in report:
        reviews = compare.read(source / compare.label_file("figure-review"))
    return view.render(
        collect(rows, reviews), titles={k: title for k, (title, _) in SUITES.items()}
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Choose a new HTML file")
    parser.add_argument("--source", type=Path, default=compare.EVIDENCE)
    args = parser.parse_args()
    if args.out.exists() or args.out.suffix.lower() != ".html":
        parser.error("Choose a new .html file.")
    document = render(args.source)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as f:
        f.write(document)
    print("Saved the offline bridge comparison.")
