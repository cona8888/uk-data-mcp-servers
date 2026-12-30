"""Rebuild the offline historical bridge comparison from checked, public score files."""

from __future__ import annotations

import argparse
from pathlib import Path

if __package__:
    from . import compare_bridge_current as current
    from . import compare_bridge_fallback as final
    from . import compare_bridge_historical as historical
    from . import compare_bridge_microfilm as film
    from . import compare_bridge_release as release
    from . import compare_bridge_scans as compare
    from . import compare_bridge_serial as serial
    from . import compare_bridge_update as automatic
    from . import scan_results as view
else:
    import compare_bridge_current as current
    import compare_bridge_fallback as final
    import compare_bridge_historical as historical
    import compare_bridge_microfilm as film
    import compare_bridge_release as release
    import compare_bridge_scans as compare
    import compare_bridge_serial as serial
    import compare_bridge_update as automatic
    import scan_results as view

SUITES = {
    "structures": (
        "A1 historical scans · 32",
        "Repeat test on five reports. Twenty sheets share one amendment. A revision history hint earns no credit for as-built status.",
    ),
    "new": (
        "New UK sheets · 104",
        "First test of the intermediate reader. Four repeated identifiers are separate. Several pages come from the same projects. No UK sheet here has qualifying as-built wording.",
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
ADDITIONAL = {
    "reserve": (
        "UK development retest · 20",
        "First seen by the earlier automatic reader. Twelve sheets come from familiar schemes. The Guardbridge sheet was converted to TIFF before either test. The copy test omits this sheet.",
    ),
    "reserve_us": (
        "Earlier US controls · 10",
        "Imperial sheets. Six repeat a margin stamp. One has wording in revision history only. Kept outside the UK figures.",
    ),
    "lines": (
        "Additional UK drawings · 24",
        "Retest includes the Thickthorn sections and Finchingfield scans. Only the original and monochrome inputs were tested.",
    ),
    "extension": (
        "Further UK drawings · 27",
        "Retest of 22 UK drawings and five inspection sketches. The Warrington options reuse cross-sections.",
    ),
    "extension_other": (
        "Further overseas controls · 10",
        "Two Australian and eight US controls in a separate comparison.",
    ),
}
CURRENT = {
    "structures": SUITES["structures"],
    "highways": SUITES["highways"],
    "proof": (
        "Unseen UK bridges · 57",
        "First test on these sheets. Choose No known scheme overlap for the 28 from other projects. A428 options contribute 136 of 268 points. Check minimum and approximate dimensions on the originals.",
    ),
    "proof_tfl": (
        "Unseen TfL controls · 4",
        "Additional sheets from familiar files. Inspect the status in the title block. An as-built label does not establish approval.",
    ),
    "proof_us": (
        "Unseen Illinois controls · 5",
        "One US contract with the same as-built note on five sheets, for information only. Excluded from UK scores.",
    ),
    "technical": (
        "Historical technical figures · 14",
        "Scans from technical papers. The 45 selected points include decimal metre labels, printed millimetres and mixed units. Seven pages have no metric targets. No title or issue expected.",
    ),
    "inspection": (
        "Forth inspection sketches · 5",
        "Five new pages from a familiar inspection series. Includes internal and external spring diameters. Readings from one joint are correlated.",
    ),
    "digital": (
        "River Tame illustrations · 2",
        "Two digital comparison pages. Figures, sketches and illustrations are scored separately from issued drawings.",
    ),
    "holdout21": (
        "UK bridge retest · 36",
        "Previously used during development. Thirteen sheets have no text layer. No as-built mark is expected.",
    ),
    "holdout_tfl": (
        "TfL retest · 4",
        "Different drawings in a previously sampled file. The same small title status appears four times. No selected dimension points.",
    ),
    "holdout_us": (
        "Illinois retest · 4",
        "Four US sheets from one contract with a repeated as-built notice. Imperial units. Excluded from UK results.",
    ),
    **ADDITIONAL,
    **{k: v for k, v in SUITES.items() if k not in {"trial", "new", "structures", "highways"}},
    "new": (
        "UK confirmation retest · 104",
        "These 104 sheets were new to the intermediate reader. The later readers have a separate test on previously unseen drawings.",
    ),
    **{
        f"serial_{name}": (
            SUITES.get(name, ADDITIONAL.get(name))[0] + " · serial",
            "Original sheets replayed under lower load. The earlier reader is the same baseline as in the first comparison. This repeat never replaces a first pass.",
        )
        for name in automatic.SERIAL
    },
}
FINAL = {
    "structures": SUITES["structures"],
    "highways": SUITES["highways"],
    "late": (
        "New UK bridge sheets · 50",
        "First use for reader 1814e4f. The two Grantham CAD drawings have outlined text and 20 selected points. The ten Station Way paper scans have one metric point.",
    ),
    "drainage": (
        "New A83 culvert sheets · 17",
        "New drawings from a familiar scheme. Two selected dimensions per section. These repeated details are excluded from the bridge results.",
    ),
    **{k: v for k, v in CURRENT.items() if k not in {"structures", "highways"}},
    "proof": (
        "Earlier UK bridges · 57",
        "Retest of the archive reader’s first 57 bridge sheets. A428 options supply 136 of 268 points. Check qualifiers on the drawing, including minimum and approximate values.",
    ),
    "proof_tfl": ("Earlier TfL controls · 4", CURRENT["proof_tfl"][1]),
    "proof_us": ("Earlier Illinois controls · 5", CURRENT["proof_us"][1]),
    "inspection": (
        "Forth inspection retest · 5",
        "Development retest of SW3 inspection sketches on a familiar set of forms. Several repeat an earlier inspection in a different orientation.",
    ),
}
HISTORICAL = {
    "structures": SUITES["structures"],
    "highways": SUITES["highways"],
    "trial27": (
        "New UK bridge sheets · 46",
        "First use for reader 3250815. The 15 River Coquet scans are one contract. Select Identified scans to inspect them, or No known scheme overlap for 17 Scottish drawings. The other drawings come from familiar schemes.",
    ),
    **{k: v for k, v in FINAL.items() if k not in {"structures", "highways"}},
    "late": ("Earlier UK bridges · 50", "Development retest. " + FINAL["late"][1]),
    "drainage": (
        "A83 culvert retest · 17",
        "Development retest. Each section has an overall length and a pipe diameter. Do not combine these results with bridges.",
    ),
}
MICROFILM = {
    "structures": SUITES["structures"],
    "highways": SUITES["highways"],
    "film28": (
        "New UK sheets · 74",
        "First test after the reader was frozen. Three River Coquet microfilm scans are from one bridge. Select Identified scans for those three and two Essex traffic sheets. Four sheets come from two schemes with no known overlap. The rest are new drawings on familiar schemes.",
    ),
    "film_us": (
        "US imperial controls · 32",
        "Three Louisiana bridge archives. Check for invented metric readings or record marks. Drawing numbers and issues are outside this test.",
    ),
    **{k: v for k, v in HISTORICAL.items() if k not in {"structures", "highways"}},
    "trial27": (
        "UK retest · 46",
        "Development retest. Choose the previous reader for the first results on the 15 River Coquet scans and the 31 contemporary sheets.",
    ),
    **{
        "serial_" + key: (
            title + " · serial",
            "Both readers ran one at a time on the same files. Compare the first runs separately. "
            + note,
        )
        for key, (title, note) in {
            "structures": (
                SUITES["structures"][0],
                "Five A1 reports. The majority of title panels belong to one project.",
            ),
            "highways": (SUITES["highways"][0], SUITES["highways"][1]),
            "lines": (
                ADDITIONAL["lines"][0],
                "The 24 original UK drawings, including Finchingfield and Thickthorn.",
            ),
            "trial27": ("UK retest · 46", "The 15 River Coquet sheets come from one archive."),
            "film28": (
                "New UK sheets · 74",
                "Three additional River Coquet scans. Only four of the 74 drawings come from projects without known overlap.",
            ),
            "film_us": (
                "US imperial controls · 32",
                "These Louisiana plans have no eligible metric dimensions.",
            ),
        }.items()
    },
}
NAMES = {
    "pdf20e2": "Charenton",
    "pdf20e4": "Bayou Teche",
    "pdf20e5": "Abbeville",
    "f24d2": "Buttsbury Bridge",
    "TR010040-000594": "A47 Blofield",
    "TR010054-000759": "M54 to M6 link",
    "TR010063-000448": "M5 junction 10",
    "m3-structure": "M3 junction 9",
    "z27j0": "River Coquet Bridge",
    "z27h0": "A19 Downhill Lane",
    "z27h1": "Lower Thames Crossing",
    "z27na": "River Nairn Bridge",
    "z27o1": "A9 Birnam to Tay",
    "r26h0": "Station Way",
    "r26h1": "Wick footbridge",
    "q26o1": "Pyle",
    "q26o4": "A607 Grantham Road",
    "r26b3": "A61 Old Mill",
    "r26b5": "Elland",
    "r26f5": "Colne Valley",
    "q26k1": "A720 Sheriffhall",
    "q26k4": "A720 Sheriffhall",
    "q26p1": "Avon",
    "q26n0": "Sizewell C",
    "r26a1": "A83 culvert",
    **view.LABELS,
    "f24a0": "Leckwith",
    "f24b0": "A9 options",
    "f24b2": "A9 structure sketches",
    "f24c0": "A303 Hazlegrove",
    "f24c1": "Sizewell C",
    "f24c4": "A5025 Anglesey",
    "f24e2": "Govan to Partick",
    "f24e3": "Cherwell",
    "f24s5": "Darley Abbey",
    "f24aa0": "Illinois record plans",
    "f24ab0": "Winterstoke Road",
    "f24ab1": "Otley",
    "fn24f1056": "Forth archive",
    "fn24f103": "Forth component sketch",
    "fn24f903": "Forth joint sketches",
    "fn24f905": "Forth joint sketches",
    "rochester": "A2 Rochester Way",
    "tfl-cycle": "TfL cycle scheme",
    "w25D1": "Adur and Marlow–Bisham",
    "w25H304": "Portrack Viaduct",
    "w25H38": "Float Viaduct",
    "w25B0": "Arch reinforcement",
    "w25H35": "Hermiston Aqueduct",
    "w25G2": "Glasgow bridges",
    "w25y3": "Kingston Bridge",
    "w25H339": "River Tame",
    "sc21f1054": "Forth SW3 inspection",
    "s21l2": "A428 bridge options",
    "s21l3": "Morpeth bypass",
    "s21l4": "River Witham",
    "s21k0": "A303 Hazlegrove",
    "s21r0": "Sheriffhall M10",
    "s21s0": "Sheriffhall M20",
    "s21r1": "A83 Rest and Be Thankful",
    "s21l0": "Steppingstone footbridge",
    "s21m0": "River Colne",
    "tfl-roundabout": "Elephant and Castle",
    "s21u3": "McLean County",
    **{
        f"sc21f{i}": "Forth Road Bridge"
        for i in (204, 670, 843, 846, 847, 848, 849, 851, 852, 854, 857)
    },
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
    "study-h-2": "North Dene footbridge",
    "k18": "Western Link options",
    "ma19c": "Connel Bridge",
    "ma19f": "Guardbridge",
    "ni19": "Moylin East footbridge",
    "pdf20b0": "Friarton Bridge",
    "pdf20b5": "Kishorn dry dock",
    "ca19b": "California bridge plans",
    "ca19c": "Cedar Avenue",
    "pdf20e3": "Calcasieu River Bridge",
    "opt10": "Finchingfield Bridge",
    "opt59": "Essex options",
    "thick": "A47 Thickthorn",
    "clm07": "Cottam",
    "TR010025-000169": "Bored tunnel",
    "nr-7-0": "Railway controls",
    "warr8": "Western Link options",
    "warr6": "Western Link options",
    "bish18": "Bishopsford Bridge",
    "rs-z12-2": "Lydbrook",
    "forth35x1": "Forth inspection sketches",
    "nrw18": "Australian controls",
    "us39": "US record sheets",
    "us40": "US controls",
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
    if group == "film28":
        return "film_us" if file["group"] in automatic.US else group
    if group == "late":
        return "drainage" if file["group"] == "omr_culvert" else "late"
    if group == "proof":
        return {"illinois": "proof_us", "tfl": "proof_tfl"}.get(file["group"], group)
    if group == "figures":
        return {"tame": "digital", "forth": "inspection"}.get(file["group"], "technical")
    if group == "holdout21":
        return {"illinois": "holdout_us", "tfl": "holdout_tfl"}.get(file["group"], group)
    if group == "reserve":
        return "reserve_us" if file["group"] in automatic.US else "reserve"
    if group == "extension":
        return "extension" if file["country"] == "UK" else "extension_other"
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


def collect(rows, reviews, *, latest=False, paired_only=False):
    """Keep overlapping material separate. Expose only the actual tested input types."""
    titles = (
        MICROFILM
        if "film28" in rows
        else HISTORICAL
        if "trial27" in rows
        else FINAL
        if "late" in rows
        else CURRENT
        if latest
        else SUITES
    )
    if paired_only:
        titles = {key: item for key, item in titles.items() if not key.startswith("serial_")}
    data = {k: [] for k in titles}
    extra = ("lines", "extension", "reserve", "holdout21", "proof", "figures")
    if "late" in rows:
        extra += ("late",)
    if "trial27" in rows:
        extra += ("trial27",)
    if "film28" in rows:
        extra += ("film28",)
    groups = (*GROUPS, *extra) if latest else GROUPS
    for group in groups:
        if group in compare.bridge.REFERENCES:
            spec = compare.check_manifest(group)
        elif group in extra:
            spec = automatic.references(group)
        else:
            spec = compare.read(compare.previous.GROUPS["scan-" + group][0])
        for k, ref in spec["targets"].items():
            if ref.get("non_drawing"):
                continue
            f, _, page = k.partition("@")
            file = spec["files"][f]
            section = suite(group, file, ref)
            labels = [section]
            if section == "development" and not latest:
                labels.append("trial")
            if latest and "serial_" + section in titles:
                labels.append("serial_" + section)
            scheme = file.get("group")
            prior = (
                group not in {*compare.bridge.REFERENCES, *extra}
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
                    "url": view.source_link(
                        file["url"],
                        page or 1,
                        automatic.reserve.hosts_for(group)
                        if group in automatic.reserve.ALL
                        else automatic.reserve.FINAL_HOSTS,
                    ),
                    "format": "TIFF" if file["kind"] == "tiff" else "PDF",
                    "text": ref["text_layer"],
                    "scanned": bool(
                        group
                        in {
                            "proof",
                            "holdout21",
                            "figures",
                            "structures",
                            "late",
                            "trial27",
                            "film28",
                        }
                        and automatic.is_bridge_scan(scheme, ref)
                    ),
                    "figureOnly": group == "figures",
                    "prior": prior,
                    "overlap": bool(
                        file.get("known_project")
                        or ref.get("known_identifier")
                        or scheme in ("newark", "smithy")
                        or scheme in ("forth_inspection", "north_dene", "warrington", "foveran")
                    ),
                    "highways": bool(
                        group == "highways"
                        or ref.get("highways")
                        or scheme in compare.HIGHWAYS
                        or scheme in ("third_avenue", "a1_culvert", "north_dene", "thickthorn")
                        or scheme in ("a428", "hazlegrove", "coquet", "lower_thames", "downhill")
                        or scheme
                        in {"coquet_new", "m3_junction", "m54_link", "blofield", "lower_thames_new"}
                        or (group == "proof" and scheme == "a1")
                        or f == "TR010031-000941"
                    ),
                    "positive": ref["as_built"],
                    "stamp": any(mark["kind"] in ("stamp", "watermark") for mark in ref["marks"]),
                    "history": bool(ref.get("revision_history")),
                    "note": note,
                    "marks": ref["marks"],
                    "targets": ref["dimensions"],
                    "titleOnly": bool(ref.get("title_only")),
                    "basis": titles[name][1],
                    "converted": ref.get("review_input") == "mono",
                    "runs": {},
                }
                if k == "tr059@33":
                    item["dispute"] = (
                        "Check the issue cell. The locked reference reads 0. The drawing appears to show 1. "
                        "The original scoring is preserved."
                    )
                if k.startswith("blackthorn@") and 86 <= item["page"] <= 96:
                    item["dispute"] = (
                        "The reference has an extra zero in the project number. The original score is preserved. See the separate transcription review."
                    )
                for render in ("original", *compare.scan.RENDERS):
                    case = group if render == "original" else f"{group}_{render}"
                    if name == "trial":
                        case = "trial_" + case
                    if name.startswith("serial_"):
                        case = case + ":serial"
                    if case not in rows or k not in rows[case][0]:
                        compare.require(latest and render != "original", "Missing original result")
                        continue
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


def comparison_html(release_data, archive_data, earlier_data, previous_data):
    return view.render(
        release_data,
        titles={k: v[0] for k, v in MICROFILM.items()},
        bridge_reader=film.MICROFILM["reader_commit"][:7],
        previous=previous_data,
        previous_reader=historical.HISTORICAL["reader_commit"][:7],
        previous_titles={k: v[0] for k, v in HISTORICAL.items()},
        earlier=earlier_data,
        earlier_reader=final.FALLBACK["reader_commit"][:7],
        earlier_titles={k: v[0] for k, v in FINAL.items()},
        archive=archive_data,
        archive_reader=current.CURRENT["reader_commit"][:7],
        archive_titles={k: v[0] for k, v in CURRENT.items()},
    )


def render(source=compare.EVIDENCE, *, intermediate=False):
    if not intermediate:
        (rows, review), (final_rows, final_review), (new_rows, new_review) = film.stages(source)
        _, latest_rows, latest_review = release.evaluate(
            film.PLAN, source, rows | new_rows, None, None, None, None, None, True
        )
        _, repeat, reviews = serial.evaluate(source, latest_rows, latest_review, new_rows)
        baseline = compare.read(source / compare.label_file("figure-review"))["before"]
        first = compare.read(source / automatic.q.OUTPUT)["review"]
        further = compare.read(source / automatic.extension.OUTPUT)["review"]
        for case in automatic.q.FIELD:
            baseline[case] = first[case + "-before"]
        for case in automatic.extension.FIELD:
            baseline[case] = further[case + "-before"]
        earlier = compare.read(source / automatic.OUTPUT)["review"]
        for case in automatic.reserve.CASES:
            baseline[case] = earlier[case + ":old"]
        holdout = compare.read(source / release.REVIEW)
        for case in release.HOLDOUT:
            baseline[case] = holdout[case + ":old"]
        for case in current.PROOF:
            baseline[case] = review[case + ":old"]
        for case in final.PLAN.fresh:
            baseline[case] = final_review[case + ":old"]
        for case in historical.PLAN.fresh:
            baseline[case] = new_review[case + ":old"]
        for case in film.PLAN.fresh:
            baseline[case] = latest_review[case + ":old"]
        for case in automatic.SERIAL:
            key = case + ":serial"
            baseline[key] = baseline[case]
            for plan, stage in (
                (current.PLAN, rows),
                (final.PLAN, final_rows),
                (historical.PLAN, new_rows),
            ):
                record = compare.read(source / plan.details[case])
                a, b = stage[case]
                stage[key] = (a, compare.restore(b, record["serial"]))
        low_load = baseline.copy()
        for case, repeated in repeat.items():
            key = case + ":serial"
            latest_rows[key] = repeated["before"], repeated["microfilm"]
            low_load[key] = reviews[case]["before"]
            latest_review[key] = reviews[case]["microfilm"]
        return comparison_html(
            collect(latest_rows, {"before": low_load, "cases": latest_review}, latest=True),
            collect(rows, {"before": baseline, "cases": review}, latest=True),
            collect(final_rows, {"before": baseline, "cases": final_review}, latest=True),
            collect(new_rows, {"before": baseline, "cases": new_review}, latest=True),
        )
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
    parser.add_argument(
        "--intermediate",
        action="store_true",
        help="Show the previous trial and intermediate reader instead",
    )
    args = parser.parse_args()
    if args.out.exists() or args.out.suffix.lower() != ".html":
        parser.error("Choose a new .html file.")
    document = render(args.source, intermediate=args.intermediate)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as f:
        f.write(document)
    print("Saved the offline bridge comparison.")
