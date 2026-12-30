"""Build a self-contained comparison from verified public Groundwork receipts.

The default page shows one released reader against one baseline. The optional
first-use page shows the frozen reader for each round, before any retesting.
No source images, extracted names or raw title text are embedded.
"""

from __future__ import annotations

import argparse
from pathlib import Path

if __package__:
    from . import bridge_results as archive
    from . import check_printed_dimensions as printed
    from . import check_printed_widths as widths
    from . import check_source_titles as titles
    from . import compare_bridge_sheets as report
    from . import scan_results as view
else:
    import bridge_results as archive
    import check_printed_dimensions as printed
    import check_printed_widths as widths
    import check_source_titles as titles
    import compare_bridge_sheets as report
    import scan_results as view

sheets = report.sheets
BASE, CURRENT = report.OVERPRINT_PAIR

# Each suite is selectable separately. Similar pages from one contract must
# never be pooled with independent projects or counted as new after a retest.
ROUNDS = (
    (
        "prospective",
        "prospective",
        CURRENT,
        (
            (
                "prospective",
                "National Highways",
                ("locklinks", "lockprofiles"),
                "A19, A66 and Lower Thames Crossing. Ten sheets carry all 13 selected figures. The six wrong revisions were on oversized pages. These are new sheets from familiar schemes.",
            ),
            (
                "links",
                "A19 and A66",
                ("locklinks",),
                "Clearances, separation widths and one ramp section. Check the printed qualifiers. Two formulae with a variable term are excluded.",
            ),
            (
                "plans",
                "Lower Thames Crossing",
                ("lockprofiles",),
                "On seven converted pages the new reader found all drawing numbers but no complete title pair. Inspect the first letter of the printed issue.",
            ),
            (
                "figures303",
                "A303 application figures",
                ("lockfigures",),
                "The application number is shared across the document. Only the revision has a reference value. Also check headrooms and the minimum cable clearance.",
            ),
            (
                "a83",
                "Transport Scotland · A83",
                ("lockviaduct",),
                "Separate transfer check on familiar Scottish schemes. Proposed sections and spans include repeated details. These are design options.",
            ),
        ),
    ),
    (
        "regional",
        "regional",
        CURRENT,
        (
            (
                "regional",
                "Four other UK projects",
                ("lockregional",),
                "No known scheme overlap. South Gloucestershire supplies most widths. Six doubtful unit labels are checked separately. No transfer to the National Highways totals.",
            ),
        ),
    ),
    (
        "wording",
        "wording",
        CURRENT,
        (
            (
                "wording",
                "Record wording and controls",
                sheets.WORDING,
                "A separate box and a dated title strip on two solar park plans. Three controls refer to a blank option, a future record or absent data. Only the separate box is a stamp target.",
            ),
        ),
    ),
    (
        "further",
        "further",
        CURRENT,
        (
            (
                "grove",
                "M25 bridges and gantries",
                ("lockgrove",),
                "All eight sheets repeat one Drawing Number. A correct transcription cannot identify a particular structure. Compare the title, sheet number and revision.",
            ),
            (
                "piffs",
                "M5 junction 10",
                ("lockpiffs",),
                "Gloucestershire County Council drawings. Check the separate ProjectWise number below the frame. The River Chelt footer is blank. The locked numbers on pages 19 and 20 each end one too low. See the separate footer review.",
            ),
            (
                "land",
                "Lower Thames land plans",
                ("lockland",),
                "Ten land plans from two volumes. The issue sits above the title. No dimensions selected.",
            ),
            (
                "arrange",
                "Other road plans and sections",
                ("lockarrange",),
                "Two Walsgrave sheets exceed the single-page limit and use monochrome copies. All selected widths are on one A428 section.",
            ),
        ),
    ),
    (
        "source-trial",
        "source-trial",
        CURRENT,
        (
            (
                "newhighways",
                "Further National Highways drawings",
                ("lockspitals", "lockjunctions"),
                "A66, A428 and A1. Five printed headrooms describe just two underpasses. The additional clearance at Marton prevents use of a single number.",
            ),
            (
                "chelt",
                "M5 headrooms and clearance",
                ("lockchelt",),
                "Gloucestershire. One clearance runs from existing ground to finished road level. Do not treat it as the available headroom under a bridge.",
            ),
            (
                "portishead",
                "Portishead branch line",
                ("lockplatforms",),
                "Rail transfer test. Two drawings carry alternative numbers. A note citing as-built drawings of another structure cannot establish the issue of this sheet.",
            ),
            (
                "inshes",
                "Transport Scotland · A9",
                ("lockinshes",),
                "The sheets have searchable text elsewhere. The width chains are graphic elements. Read the original at the Inshes overbridge.",
            ),
            (
                "nounits",
                "Carriageways without local units",
                ("locknounits",),
                "Check 19 exclusions in Gloucestershire and Nottinghamshire. No positive dimensions selected. A plausible number alone cannot establish its unit.",
            ),
        ),
    ),
    (
        "width-trial",
        "width-trial",
        CURRENT,
        (
            (
                "newplans",
                "A46, M54 and Lower Thames plans",
                ("locknewplans",),
                "National Highways. Thirteen pages use monochrome copies. The three cross sections have numbers shared with other sheets. Check the section letter and register.",
            ),
            (
                "station",
                "Portishead station",
                ("lockstation",),
                "Alternative references, two-axis clearances and a platform length repeated in two views. No selected widths.",
            ),
            (
                "details",
                "A9 profiles and two standard details",
                ("locklimits",),
                "Only Bracknell has a selected dimension. Its footway width is a minimum. The note supplies the units. The Shropshire revision is a dash.",
            ),
            (
                "open",
                "A96 cross sections",
                ("lockopen",),
                "Forty selected widths on two Transport Scotland illustrations. Do not treat report references as drawing numbers. Check the extent of each overall width.",
            ),
        ),
    ),
    (
        "heldout-overprints",
        "heldout",
        "carriageways",
        (
            (
                "thames",
                "A122, A428, A46 and A66",
                ("lockthames", "lockroutes", "locknewark"),
                "Only 14 sheets have selected widths. All are Lower Thames Crossing sections. One sheet contributes 45 of the 247 widths.",
            ),
            (
                "widths",
                "Lower Thames Crossing widths",
                ("lockthames",),
                "Lower panels on 14 of 18 sheets. Count duplicate print at the same position once. Different printed locations remain separate.",
            ),
            (
                "clearance",
                "A66 headroom",
                ("lockclearance",),
                "Additional profile check. Only seven annotated clearances are in scope.",
            ),
        ),
    ),
    (
        "unseen-overprints",
        "unseen",
        "corridors",
        (
            (
                "roads",
                "A12 and A66",
                ("lockeast", "locknorth"),
                "Two road schemes. Most width targets are on the A12. The A66 set tests minimum headroom on plans and profiles.",
            ),
            (
                "a12",
                "A12 cross-sections",
                ("lockeast",),
                "Widths in dimension chains. Values at different printed positions count separately.",
            ),
            (
                "a66",
                "A66 longitudinal profiles",
                ("locknorth",),
                "Use simple numeric clearances only. Check expressions containing a variable term in the source.",
            ),
            (
                "status",
                "London transport and controls",
                ("lockstatus",),
                "Three positive sheets and two controls. The accessible release may still show a distribution restriction. Review it at the publisher.",
            ),
        ),
    ),
    (
        "extra-overprints",
        "extra",
        "spans",
        (
            (
                "a1_widths",
                "A1 width chains",
                ("lockstrips",),
                "Road sections in one report. Repeated layouts limit generalisation.",
            ),
            (
                "uk_marks",
                "UK status controls",
                ("lockmark",),
                "Two positive sheets. A purpose option or an old revision alone is insufficient.",
            ),
        ),
    ),
    (
        "transfer-overprints",
        "transfer",
        "spans",
        (
            (
                "junctions",
                "National Highways · junctions",
                ("lockcrossing", "locktitle"),
                "Title blocks and selected profile annotations. This is a separate round from the A12 and A66 comparison.",
            ),
            (
                "detail",
                "Other UK details",
                ("lockdetail",),
                "A mix of civil drawings. Some details are repeated between sheets.",
            ),
        ),
    ),
    (
        "follow-overprints",
        "follow",
        "profiles",
        (
            (
                "routes",
                "National Highways · routes",
                sheets.SCHEMES,
                "Long sections and drawings from several schemes. Treat title-only sheets separately from dimension results.",
            ),
            (
                "civil",
                "Other UK civil works",
                ("lockcivil",),
                "Small group with different drawing conventions. Check the status selected in the title panel.",
            ),
        ),
    ),
    (
        "retests-overprints",
        "first",
        "sections",
        (
            (
                "next",
                "UK drawings",
                sheets.NEW,
                "The first run followed the 77 development sheets. Some projects were familiar. Seven sheets have qualifying record wording.",
            ),
            (
                "shared",
                "M25 shared number",
                ("shared",),
                "A single printed drawing number repeats on every sheet. Keep this test separate from distinct-number checks.",
            ),
            (
                "railway",
                "Historic Railways Estate",
                ("railway",),
                "Status controls. No modern drawing number or selected metric figure.",
            ),
            (
                "ferry",
                "US ferry drawings",
                ("ferry",),
                "Overseas status checks on a repeated layout. No modern drawing number or selected metric figure.",
            ),
            (
                "early",
                "Initial UK trial",
                sheets.DEVELOPMENT,
                "Includes a reissued Coquet drawing. These examples informed later reader changes.",
            ),
        ),
    ),
)

ROADS = {
    "locknewplans",
    "lockspitals",
    "lockjunctions",
    "lockland",
    "lockgrove",
    "lockarrange",
    *sheets.SCHEMES,
    "lockprofiles",
    "locklinks",
    "lockfigures",
    "lockeast",
    "locknorth",
    "lockroutes",
    "lockthames",
    "lockclearance",
    "locknewark",
    "lockstrips",
    "locktitle",
    "lockcrossing",
    "railway",
    "shared",
    "firstlook",
    "roadwork",
}
PROJECTS = {
    "m42",
    "simister",
    "walsgrave",
    "great_yarmouth",
    "birtley",
    "north_tuddenham",
    "coquet_reissue",
    "castle_street",
}
LABELS = {
    "inverurie": "Transport Scotland · A96",
    "ltc": "Lower Thames Crossing",
    "shropshire": "Shropshire Council",
    "bracknell": "Bracknell Forest",
    "portishead": "Portishead branch line",
    "inshes": "A9 Inshes overbridge",
    "a1": "A1 Charlton Mires",
    "land": "Lower Thames Crossing land plans",
    "m5": "M5 junction 10",
    "m25": "M25 junction 28",
    "gershwin": "A12 Gershwin Boulevard Bridge",
    "new_stone": "New Stone solar park",
    "hill_farm": "Hill Farm solar park",
    "skelton": "Skelton engineering strategy",
    "oakleigh": "Oakleigh Meadows",
    "castle_street": "A63 Castle Street",
    "sgc38": "A38 South Gloucestershire",
    "wellsway": "Wellsway",
    "shifnal": "Shifnal",
    "narrowwater": "Narrow Water Bridge",
    "a19": "A19 Downhill Lane",
    "a66issues": "A66 plans and profiles",
    "ltcprofiles": "Lower Thames Crossing",
    "a303profiles": "A303 profiles",
    "a303sections": "A303 cross-sections",
    "a83road": "A83 road sections",
    "a83purple": "A83 viaduct options",
    "a83tunnels": "A83 tunnel options",
    "a83details": "A83 structural details",
    "ltcsections": "Lower Thames Crossing",
    "ltcstructures": "Lower Thames Crossing structures",
    "a428plans": "A428 plans",
    "a66sections": "A66 cross-sections",
    "a66profile": "A66 headroom",
    "a46profiles": "A46 Newark",
    "a12": "A12 sections",
    "a66": "A66 profiles",
    "northumberland": "A1 Northumberland",
    "tfl": "Transport for London",
    "dfi": "DfI",
    "m42": "M42",
    "birtley": "A1 Birtley",
    "m54": "M54",
    "m3": "M3",
    "a428": "A428",
    "a46": "A46",
    "a13": "A13",
    "v11": "V11",
    "coquet_reissue": "River Coquet reissue",
    "wisley": "M25 Wisley",
    "estate": "Historic Railways Estate",
    "ferry": "US ferry terminal",
    "olympic": "Olympic Park",
    "carkin": "A66 Carkin Moor",
}


def run(rows, reviews, key, case, before, after):
    def exceptions(side):
        page = reviews[side].get(case, {}).get("pages", {}).get(key)
        return page["exceptions"] if page else None

    a, b = (rows[side][case][key] for side in (before, after))
    return {
        "before": view.result(a),
        "after": view.result(b),
        "earlierFigures": a["readings"],
        "earlierOutside": a["off_panel"],
        "earlierExceptions": exceptions(before),
        "figures": b["readings"],
        "outside": b["off_panel"],
        "exceptions": exceptions(after),
    }


def sheet(case, spec, key, rows, reviews, side, basis):
    code, _, page = key.partition("@")
    file, ref = spec["files"][code], spec["targets"][key]
    scheme = file["group"]
    note = ref["note"]
    if case == "lockpiffs" and page in {"19", "20"}:
        corrected = titles.m5_review()[key]["printed_suffix"]
        note += f" Reference correction after scoring. The printed number ends in {corrected}. The original grade is retained."
    return {
        "key": key,
        "file": code,
        "label": LABELS.get(scheme, scheme.replace("_", " ").title()),
        "page": int(page),
        "url": view.source_link(file["url"], page, sheets.HOSTS[case]),
        "format": "PDF",
        "text": ref["text_layer"],
        "scanned": bool(ref.get("scan")),
        "prior": False,
        "overlap": file["known_project"],
        "highways": case in ROADS or scheme in PROJECTS,
        "positive": ref["as_built"],
        "stamp": any(mark["kind"] in ("stamp", "watermark") for mark in ref["marks"]),
        "note": note,
        "exclusions": ref.get("exclusions", []),
        "marks": ref["marks"],
        "targets": ref["dimensions"],
        "basis": basis,
        "converted": ref.get("review_input") == "mono",
        "study": True,
        "runs": {"original": run(rows, reviews, key, case, BASE, side)},
    }


def short_version(side):
    return report.VERSIONS[side]["reader_commit"][:7]


def add_diagnostics(items, rotated=None):
    """Explain failed matches without changing the locked point scores."""
    for item in items:
        for mode, result in item["runs"].items():
            if mode == "degraded":
                # Faint tilted copies move each point with the image. Reuse
                # exactly the reference coordinates used to verify the score.
                if not item["targets"]:
                    continue
                targets = rotated[item["key"]]["dimensions"]
            else:
                targets = item["targets"]
            for side, key in (("before", "earlierFigures"), ("after", "figures")):
                reasons = list(report.c.nearby_reasons(result[key], targets))
                report.require(len(reasons) == len(result[side]["targets"]), "Missing points")
                result[side]["nearby"] = reasons


def field_rows(source, first, rounds=ROUNDS):
    """Check each study and rebuild rows from its receipts, never from headline counts."""
    data, labels, copies = {}, {}, {}
    for current, trial, earlier, groups in rounds:
        name = trial if first else current
        with report.checked_study(source, name) as (_, folders):
            rows, reviews = {}, {}
            for side, path in folders.items():
                cases = report.groups(side, report.STUDIES[name][0])
                (members,) = cases.values()
                names = members - {"review"}
                rows[side] = report.sheet_sets(path, side, names)
                reviews[side] = report.read(path / "review.json")
        for key, title, cases, note in groups:
            report.require(key not in data, "Duplicate drawing set in viewer")
            side = ("sheets" if key == "early" else earlier) if first else CURRENT
            stage = "First test" if first or earlier == CURRENT else "Retest"
            basis = f"{stage} · {short_version(BASE)} → {short_version(side)}. {note}"
            items = []
            for case in cases:
                spec = sheets.manifest(case)
                for code, file in spec["files"].items():
                    for n in file["pages"]:
                        items.append(sheet(case, spec, f"{code}@{n}", rows, reviews, side, basis))
            add_diagnostics(items)
            data[key], labels[key] = items, f"{stage} · {title} · {len(items)}"
        if not first and trial == "first":
            for case in sheets.COQUET:
                for key in report.locations(case):
                    copies.setdefault(key, {})[case.partition("_")[2]] = run(
                        rows, reviews, key, case, BASE, CURRENT
                    )
    return data, labels, copies


def previous_rows(source, copies):
    """Preserve the 16 owner examples, A1 panels and the earlier bridge cohorts."""
    name = "benchmark-overprints"
    with report.checked_study(source, name) as (_, folders):
        runs, audits = {}, {}
        for side, path in folders.items():
            runs[side] = {
                case: report.u.load_panel(path, case, version=report.VERSIONS[side])
                for case in report.film.DIRECT
            }
            audits[side] = report.read(path / "review.json")
    paired = {k: (runs[BASE][k], runs[CURRENT][k]) for k in report.film.DIRECT}
    review = {"before": audits[BASE], "cases": audits[CURRENT]}
    archive_rows = archive.collect(paired, review, latest=True, paired_only=True)
    rotated = {}
    for case in report.film.DIRECT:
        if case.endswith("_degraded"):
            for key, target in report.u.references(case)["targets"].items():
                report.require(
                    key not in rotated or rotated[key]["dimensions"] == target["dimensions"],
                    "Conflicting rotated points",
                )
                rotated[key] = target
    data, labels = {}, {}
    corrected = {
        "film28": (
            "UK drawings",
            "The previous release used these sheets as a first test. Three are River Coquet scans. Five are scans or embedded scans.",
        ),
        "trial27": (
            "UK bridges",
            "The 15 Coquet sheets and 31 contemporary drawings appeared in the earlier bridge study.",
        ),
        "structures": (
            "A1 historical scans",
            "Five reports. Twenty sheets share the same as-constructed amendment. Check whether it applies to the issue under review.",
        ),
    }
    for key, items in archive_rows.items():
        name, note = corrected.get(key, archive.MICROFILM[key])
        title = name.split(" · ")[0]
        labels[key] = f"Retest · {title} · {len(items)}"
        for item in items:
            item.update(study=True, prior=True, overlap=True, basis="Earlier benchmark. " + note)
        add_diagnostics(items, rotated)
        data[key] = items
    originals = {}
    for source_set in ("trial27", "film28"):
        for item in data[source_set]:
            key = item["key"]
            if key in copies:
                originals[key] = {
                    **item,
                    "runs": {**item["runs"], **copies[key]},
                    "basis": (
                        "18 sheets from one River Coquet contract, also shown in the earlier UK sets. "
                        "Compare the original and each TIFF separately. The same mark and figure positions are tested."
                    ),
                }
    report.require(len(originals) == len(copies) == 18, "Missing Coquet results")
    data["coquet"] = sorted(originals.values(), key=lambda x: x["page"])
    add_diagnostics(data["coquet"], report.locations("coquet_degraded"))
    labels["coquet"] = "Retest · River Coquet · 18"
    return data, labels


def visual_check(row, ref, fresh):
    """Only scored fields and permitted evidence. Do not expose a title or raw page."""
    title = row.get("title")
    pair = None
    keys = ("drawing_id_sha256", "revision_sha256")
    if title:
        pair = "correct" if all(title[k] == ref[k] for k in keys) else "wrong"
    elif all(ref[k] for k in keys):
        pair = "incomplete"
    items = row.get("figures", [])
    targets = [p for p in ref["dimensions"] if p["kind"] == "width"]
    return {
        "fresh": fresh,
        "outcome": row["outcome"],
        "pair": pair,
        "cells": [title[k] for k in ("bbox", "revision_bbox")] if title else [],
        "issues": row.get("issues", []),
        "figures": [{k: it[k] for k in ("label", "bbox", "printed", "value_mm")} for it in items],
        "targets": [grade for grade, _ in printed.locate(items, targets)],
    }


def add_source_results(data, source):
    """Show original-page results without filling gaps in either automatic run."""
    title_rows = {}
    number_rows = {}
    for name in titles.PUBLISHED:
        record = titles.checked_record(name, source=source)
        report.require(title_rows.keys().isdisjoint(record["sets"]), "Repeated title panel")
        title_rows.update(record["sets"])
    for name, panels in (
        ("source-dimensions", printed.DEVELOPMENT),
        ("source-dimensions-fresh", printed.FIRST_USE),
        ("source-dimensions-width-trial", printed.WIDTH_TRIAL),
    ):
        record = printed.checked_record(name, panels, source=source)
        report.require(number_rows.keys().isdisjoint(record["sets"]), "Repeated dimension panel")
        number_rows.update(record["sets"])
    report.require(number_rows.keys() == title_rows.keys(), "Different original PDF panels")
    visual = {}
    for group in (widths.KNOWN, widths.FRESH):
        record, _ = widths.checked_record(group, source)
        visual.update(record["sets"])
    report.require(visual.keys() == number_rows.keys() | {"highways"}, "Different visual panels")
    checks = {}
    for case, rows in number_rows.items():
        for key, ref in sheets.manifest(case)["targets"].items():
            report.require(key not in checks, "Duplicate page in original PDF reviews")
            text = title_rows[case][key]
            figures = rows[key]["figures"]
            checks[key] = {
                "fresh": case in (*sheets.SOURCE_TRIAL, *sheets.WIDTH_TRIAL),
                "visual": visual_check(visual[case][key], ref, case in widths.FRESH),
                "title": titles.classify(text, ref, updated=True),
                "cells": {k: v["bbox"] for k, v in text["fields"].items()},
                "titleState": text["outcome"],
                "figureState": rows[key]["outcome"],
                "checkView": bool(rows[key].get("check_pdf_view") or text.get("check_pdf_view")),
                "route": rows[key]["via"],
                "targets": [grade for grade, _ in printed.locate(figures, ref["dimensions"])],
                "figures": figures,
            }
    seen = set()
    for items in data.values():
        for item in items:
            key = item["key"]
            if key in checks:
                report.require(len(item["targets"]) == len(checks[key]["targets"]), "Lost target")
                item["originalCheck"] = checks[key]
                seen.add(key)
    report.require(seen == checks.keys(), "Missing original PDF results")


def render(source=report.STUDY, *, first=False):
    data, labels, copies = field_rows(source, first)
    add_source_results(data, source)
    if not first:
        earlier, names = previous_rows(source, copies)
        report.require(not set(earlier).intersection(data), "Duplicate result set")
        data.update(earlier)
        labels.update(names)
        order = (
            "prospective",
            "newhighways",
            "coquet",
            "highways",
            "newplans",
            "station",
            "details",
            "open",
            "structures",
            "film28",
            "links",
            "figures303",
            "a83",
            "regional",
            "wording",
            "grove",
            "piffs",
            "land",
            "arrange",
            "chelt",
            "portishead",
            "inshes",
            "nounits",
        )
        data = {key: data[key] for key in order} | data
        labels = {key: labels[key] for key in data}
    report.require(all(data.values()), "Empty drawing set")
    return view.render(
        data,
        titles=labels,
        baseline=short_version(BASE),
        bridge_reader="first test for each round" if first else short_version(CURRENT),
        guide="bridge-sheet-protocol.md",
        report="bridge-sheets.md",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New HTML file")
    parser.add_argument("--first", action="store_true", help="Show each round before tuning")
    args = parser.parse_args()
    if args.out.exists() or args.out.suffix.lower() != ".html":
        parser.error("Choose a new .html file.")
    document = render(first=args.first)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as f:
        f.write(document)
    print("Saved the offline drawing comparison.")


if __name__ == "__main__":
    main()
