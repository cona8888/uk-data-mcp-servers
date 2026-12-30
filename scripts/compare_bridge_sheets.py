"""Recheck the bridge and title results from redacted MCP receipts, entirely offline.

Use the same scoring for the previous release, the first trials and the final
reservations. Keep degraded copies, reused references, owner decisions and
targeted repeats separate. Nothing here invokes OCR or retrieves a drawing.
"""

from __future__ import annotations

import argparse
import gzip
import json
import zlib
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import check_bridge_sheets as sheets
    from . import compare_bridge_microfilm as film
else:
    import check_bridge_sheets as sheets
    import compare_bridge_microfilm as film

u, full = film.u, film.full
c, p, scan, require = u.c, u.p, u.scan, u.require
read, digest = u.read, c.digest
VERSIONS = {
    "microfilm": film.MICROFILM,
    "sheets": {
        **film.MICROFILM,
        "reader_commit": u.u.SHEETS,
        "reader_sha256": u.u.SHEETS_READER,
    },
    "sections": {
        **film.MICROFILM,
        "reader_commit": u.u.SECTIONS,
        "reader_sha256": u.u.SECTIONS_READER,
    },
    "profiles": {
        **film.MICROFILM,
        "reader_commit": u.u.PROFILES,
        "reader_sha256": u.u.PROFILES_READER,
    },
    "elevations": {
        **film.MICROFILM,
        "reader_commit": u.u.ELEVATIONS,
        "reader_sha256": u.u.ELEVATIONS_READER,
    },
    "spans": {
        **film.MICROFILM,
        "reader_commit": u.u.SPANS,
        "reader_sha256": u.u.SPANS_READER,
    },
    "corridors": {
        **film.MICROFILM,
        "reader_commit": u.u.CORRIDORS,
        "reader_sha256": u.u.CORRIDORS_READER,
    },
    "carriageways": {
        **film.MICROFILM,
        "reader_commit": u.u.CARRIAGEWAYS,
        "reader_sha256": u.u.CARRIAGEWAYS_READER,
    },
    "overprints": {
        **film.MICROFILM,
        "reader_commit": u.u.OVERPRINTS,
        "reader_sha256": u.u.OVERPRINTS_READER,
    },
    "openings": {
        **film.MICROFILM,
        "reader_commit": u.u.OPENINGS,
        "reader_sha256": u.u.OPENINGS_READER,
    },
    "captions": {
        **film.MICROFILM,
        "reader_commit": u.u.CAPTIONS,
        "reader_sha256": u.u.CAPTIONS_READER,
    },
}
STUDY = c.EVIDENCE / "bridge-sheets"
MAX_JSON = 12 * 1024 * 1024
MAX_PACK = 1024 * 1024


def pack(archive, records):
    """Write only resolved batch names. Never package a cache or a directory tree."""
    raw = c.compact(records)
    require(len(raw) <= MAX_JSON, "Split a large receipt")
    with archive.open("xb") as handle:
        # No local path or timestamp in the published stream.
        with gzip.GzipFile(fileobj=handle, filename="", mode="wb", mtime=0) as output:
            output.write(raw)
    return digest(archive.read_bytes())


def unpack(archive, expected, names):
    """Bound expansion and check the exact members. No archive paths are extracted."""
    require(archive.stat().st_size <= MAX_PACK, "Oversize receipt")
    packed = archive.read_bytes()
    require(digest(packed) == expected, f"Changed receipt {archive.name}")
    stream = zlib.decompressobj(wbits=31)
    data = stream.decompress(packed, MAX_JSON + 1)
    require(
        stream.eof and not stream.unused_data and len(data) <= MAX_JSON,
        "Incomplete, multiple or oversized receipt",
    )
    records = json.loads(data)
    require(
        type(records) is dict and records.keys() == set(names) and c.compact(records) == data,
        "Unexpected or non-canonical records",
    )
    return records


def inventory(side):
    """Use the runner's explicit list, including title and stop diagnostics."""
    require(side in VERSIONS, "Unknown installation")
    stems = {name for name, *_ in sheets.runner.jobs(side, ["final"])} | {"stops"}
    require(len(stems) == 95, "Different replay inventory")
    return stems


def panel(record, case, side):
    u.verify_version(record, VERSIONS[side])
    if case in sheets.COQUET:
        spec, expected, hashes = sheets.copies(case)
    else:
        spec = sheets.manifest(case)
        hashes = {sheets.reference(case).name: sheets.LOCKS[case]}
    require(
        record["sets"].keys() == {case} and record["sources_sha256"] == hashes,
        f"Different manifest for {case}",
    )
    data = record["sets"][case]
    c.verify_new(spec, case, data)
    rows = data["rows"]
    if case in sheets.COQUET:
        require({k: r["sha256"] for k, r in rows.items()} == expected, "Changed copy")
    return rows


def locations(case):
    if case not in sheets.COQUET:
        return sheets.manifest(case)["targets"]
    refs = sheets.copies(case)[0]["targets"]
    if case.endswith("_degraded"):
        return {k: scan.rotated_targets(t, t["size"]) for k, t in refs.items()}
    return refs


def sheet_sets(folder, side, cases):
    return {k: panel(read(folder / f"{k}.json"), k, side) for k in cases}


def replay(folder, side):
    """Verify the full National Highways replay and historical regression panels."""
    version = VERSIONS[side]
    rows = {}
    for case in film.DIRECT:
        current = u.load_panel(folder, case, version=version)
        u.verify_rows(case, current)
        rows[case] = current
    for _, manifest, copies, cases in c.old_groups():
        if cases[0] in film.DIRECT:
            continue
        group = c.read_group(folder, side, cases)
        c.check_group(group, manifest, copies)
        for k, result in group["sets"].items():
            require(k not in rows, "Duplicated replay")
            rows[k] = result["rows"]
    require(rows.keys() == set(film.DIRECT) | set(full.OLD), "Missing historical panel")
    require(sum(map(len, rows.values())) == 5693, "Changed paired inputs")

    records = read(folder / f"legacy-{side}.json")
    prior = p.receipt("drawing-scan", p.FINAL)
    require(
        records["transport"] == "stdio"
        and records["parser"] == prior["parser"]
        and records["sets"].keys() == prior["sets"].keys(),
        "Changed title test",
    )
    legacy = {}
    for k, result in records["sets"].items():
        p.verify_legacy(k, result)
        legacy.update({f"{k}/{name}": row for name, row in result["rows"].items()})
    require(len(legacy) == 202, "Missing legacy title")

    return (
        rows,
        legacy,
        {
            "owner": u.owner(u.load_owner(folder), record_link_failure=side == "corridors"),
            "repeated_stops": u.repeat_diagnostic(read(folder / "stops.json"), version),
            "reviewed_labels": u.sensitivity(
                {
                    "original": read(folder / "labels.json"),
                    "copies": read(folder / "labels_copies.json"),
                },
                {k: (r, r) for k, r in rows.items()},
                version,
            ),
        },
    )


def outcomes(a, b):
    p.paired(a, b)
    return {"calls": [dict(c.totals(rows)) for rows in (a, b)], "stops": full.changes(a, b)}


def combined(panels, keys):
    return {f"{k}/{name}": r for k in keys for name, r in panels[k].items()}


def subset(rows, keys):
    return {k: rows[k] for k in keys}


def measures(a, b, refs):
    """Keep exact matches, unlabelled values and wrong assertions distinct."""
    p.paired(a, b)
    require(a.keys() == refs.keys(), "Different labels")
    data = c.metrics(a, b, refs, checked_points=True)
    return {
        k: data[k]
        for k in (
            "sheets",
            "targets",
            "target_pages",
            "drawing_id",
            "revision",
            "pair",
            "as_built",
            "stamp_pages",
            "stamps_gained",
            "stamps_lost",
            "labelled_targets",
            "dimension_changes",
            "observations",
            "calls",
        )
    }


def fields(a, b, cases):
    """The per-file tables discourage extrapolating from one dense sheet."""
    x, y = combined(a, cases), combined(b, cases)
    refs = {f"{k}/{name}": r for k in cases for name, r in locations(k).items()}
    result = measures(x, y, refs)
    by_file = {}
    for case in cases:
        for file in {k.partition("@")[0] for k in a[case]}:
            group = f"{case}/{file}"
            keys = [k for k in x if k.partition("@")[0] == group]
            pair = p.compare(subset(x, keys), subset(y, keys))
            by_file[group] = {
                "sheets": pair["sheets"],
                "targets": pair["targets"],
                "correct": [o["dimensions"].get("correct", 0) for o in pair["observations"]],
                "ids": [pair["drawing_id"][side] for side in ("before", "after")],
                "pairs": [pair["pair"][side] for side in ("before", "after")],
            }
    result["by_file"] = by_file
    return result


def original_coquet(a, b):
    spec = sheets.copies(sheets.COQUET[0])[0]
    chosen = spec["targets"]

    def select(panels):
        return {
            k: r for case in ("film28", "trial27") for k, r in panels[case].items() if k in chosen
        }

    return measures(select(a), select(b), chosen)


def reviewed(panels, review):
    """Cover every reading, including those away from preselected points."""
    expect = {k for k, rows in panels.items() if any(r["readings"] for r in rows.values())}
    require(review.keys() == expect, "Missing or extra visual review")
    return {k: u.audit_rows(panels[k], data) for k, data in review.items()}


def verify_sets(folder, side, cases):
    rows = sheet_sets(folder, side, cases)
    audit = reviewed(rows, read(folder / "review.json"))
    return rows, audit


def first_trials(folders):
    """The 77 sheets and the next 100 each had a fixed first pass before tuning."""
    require(folders.keys() == {"microfilm", "sheets", "sections"}, "Missing installation")
    early = sheets.DEVELOPMENT
    all_cases = (*sheets.CASES, *sheets.COQUET)
    runs = {}
    reviews = {}
    for side, folder in folders.items():
        cases = early if side == "sheets" else all_cases
        runs[side], reviews[side] = verify_sets(folder, side, cases)
    a, trial, b = (runs[k] for k in ("microfilm", "sheets", "sections"))
    return {
        "first_77": fields(a, trial, early),
        "development_77": fields(a, b, early),
        "next_100": fields(a, b, sheets.NEW),
        "controls": {k: fields(a, b, [k]) for k in (*sheets.CONTROLS, *sheets.COQUET)},
        "readings": reviews,
    }


def strata(a, b, cases):
    """Check identical inputs within each group before counting gains and losses."""
    x, y = combined(a, cases), combined(b, cases)
    refs = {}
    buckets = {}
    for case in cases:
        spec = sheets.manifest(case)
        for name, target in spec["targets"].items():
            key = case + "/" + name
            refs[key] = target
            info = spec["files"][name.partition("@")[0]]
            for label in (
                "known_project" if info["known_project"] else "other_project",
                "converted" if target.get("review_input") else "pdf",
                "target_page" if target["dimensions"] else "no_targets",
            ):
                buckets.setdefault(label, []).append(key)
    p.paired(x, y)
    require(x.keys() == refs.keys(), "Missing field sheet")
    return {
        label: measures(subset(x, keys), subset(y, keys), subset(refs, keys))
        for label, keys in buckets.items()
    }


def field_comparison(folders, cases, parts):
    """Preserve the first reader assessment even if the same set was later retested."""
    baseline, *others = folders
    rows, reviews = {}, {}
    for side, folder in folders.items():
        rows[side], reviews[side] = verify_sets(folder, side, cases)
    result = {}
    for side in others:
        old, new = rows[baseline], rows[side]
        result[side] = {key: fields(old, new, cohort) for key, cohort in parts.items()}
        for key, cohort in parts.items():
            if set(cohort).isdisjoint((*sheets.CONTROLS, *sheets.COQUET)):
                result[side][key]["strata"] = strata(old, new, cohort)
    return {"comparisons": result, "readings": reviews}


def field_retests(folders):
    return field_comparison(
        folders,
        (*sheets.CASES, *sheets.COQUET),
        {
            "development_77": sheets.DEVELOPMENT,
            "next_100": sheets.NEW,
            **{key: [key] for key in (*sheets.CONTROLS, *sheets.COQUET)},
        },
    )


def follow_up(folders):
    return field_comparison(
        folders,
        sheets.FOLLOW_UP,
        {"schemes": sheets.SCHEMES, "other_uk": ["lockcivil"]},
    )


def transfer(folders):
    return field_comparison(
        folders,
        sheets.TRANSFER,
        {"schemes": ["lockcrossing", "locktitle"], "other_uk": ["lockdetail"]},
    )


def additional(folders):
    return field_comparison(
        folders,
        sheets.EXTRA,
        {"a1_widths": ["lockstrips"], "uk_status": ["lockmark"]},
    )


def exclusion_checks(rows, targets):
    """Count plausible matches at excluded positions, separately from positive labels."""
    totals = {}
    for name, ref in targets.items():
        for exclusion in ref.get("exclusions", []):
            reason = exclusion["reason"]
            require(
                reason in {"compound", "invisible", "unit_conflict", "no_unit", "unclear"},
                "Unexpected exclusion",
            )
            bucket = totals.setdefault(reason, {"positions": 0, "flagged": []})
            bucket["positions"] += 1
            for i, reading in enumerate(rows[name]["readings"]):
                if scan.contains(reading["bbox"], exclusion["centre"]):
                    bucket["flagged"].append([name, i])
    return totals


def evaluation(folders):
    """First comparison on the fresh highway series and separate UK status controls."""
    cases = sheets.EVALUATION
    result = field_comparison(
        folders,
        cases,
        {
            "highways": ["locknorth", "lockeast"],
            "a66": ["locknorth"],
            "a12": ["lockeast"],
            "other_status": ["lockstatus"],
        },
    )
    targets = sheets.manifest("locknorth")["targets"]
    result["exclusions"] = {
        side: exclusion_checks(sheet_sets(folder, side, ("locknorth",))["locknorth"], targets)
        for side, folder in folders.items()
    }
    return result


def supplemental(folders):
    """Keep the final width and title selection separate from the later headroom check."""
    return field_comparison(
        folders,
        sheets.SUPPLEMENTAL,
        {
            "highways": ["lockthames", "lockroutes", "locknewark"],
            "ltc_widths": ["lockthames"],
            "route_titles": ["lockroutes"],
            "newark_titles": ["locknewark"],
            "a66_headroom": ["lockclearance"],
        },
    )


def prospective(folders):
    """First use of the frozen reader on unseen sheets from familiar schemes."""
    return field_comparison(
        folders,
        sheets.PROSPECTIVE,
        {
            "highways": ["locklinks", "lockprofiles"],
            "profile_titles": ["lockprofiles"],
            "links": ["locklinks"],
            "application_figures": ["lockfigures"],
            "transport_scotland": ["lockviaduct"],
        },
    )


def regional(folders):
    """Look for unsafe assertions at preselected contradictory unit labels."""
    cases = sheets.REGIONAL
    (case,) = cases
    result = field_comparison(folders, cases, {"regional": cases})
    refs = sheets.manifest(case)["targets"]
    result["exclusions"] = {
        side: exclusion_checks(sheet_sets(folder, side, cases)[case], refs)
        for side, folder in folders.items()
    }
    return result


def wording(folders):
    """Two different marks and three sheets where the words are not a status."""
    return field_comparison(folders, sheets.WORDING, {"wording": sheets.WORDING})


def cross_check(folders):
    """Keep a repeated number, blank footer and individual drawing numbers distinct."""
    return field_comparison(
        folders,
        sheets.CROSS_CHECK,
        {
            "land": ["lockland"],
            "m5": ["lockpiffs"],
            "m25": ["lockgrove"],
            "other": ["lockarrange"],
        },
    )


def source_trial(folders):
    """First use after the original-page checks were fixed. Never mix owners."""
    cases = sheets.SOURCE_TRIAL
    result = field_comparison(
        folders,
        cases,
        {
            "highways": ["lockspitals", "lockjunctions"],
            "headroom": ["lockspitals"],
            "titles": ["lockjunctions"],
            "gloucestershire": ["lockchelt"],
            "rail": ["lockplatforms"],
            "scotland": ["lockinshes"],
            "no_unit": ["locknounits"],
        },
    )
    return check_exclusions(folders, cases, result)


def issue_checks(source=STUDY):
    """Two real issues of one number and an M6 section without width values."""
    raw = (source / "additional-issues.json").read_bytes().replace(b"\r\n", b"\n")
    require(
        digest(raw) == "5a4204b96ddf6cd5776fda9a7dc9a2b814ffff104ccfdd9d62a11e8903d09935",
        "Changed issue examples",
    )
    data = json.loads(raw)
    require(data["readers"] == {k: VERSIONS[k] for k in OVERPRINT_PAIR}, "Unexpected reader")
    old = sheets.manifest("lockwording")["targets"]["locked241x8@16"]
    for key, issue in (("locked241x8@16", "1"), ("locked570x1@16", "2"), ("locked570x0@3", "P02")):
        sample = data["pages"][key]
        target = sample["reference"]
        a63 = issue != "P02"
        require(
            target["revision_sha256"] == digest(issue.encode())
            and (target["drawing_id_sha256"] == old["drawing_id_sha256"]) == a63
            and (target["sheet_sha256"] == old["sheet_sha256"]) == (issue == "1")
            and not (target["dimensions"] or target["marks"] or target["as_built"]),
            "Check reference issue",
        )
        for side in OVERPRINT_PAIR:
            r = sample["checks"][side]
            outcome = "unresolved" if not a63 and side == "microfilm" else "correct"
            require(
                r["sha256"] == target["sheet_sha256"]
                and r["score"]
                == {
                    "drawing_id": "correct",
                    "revision": outcome,
                    "pair": outcome,
                    "as_built": "negative",
                }
                and not (r["readings"] or r["has_stamp"] or r["targets"])
                and "document_mismatch" in r["queries"],
                "Unexpected issue reading",
            )
    return data["pages"]


def width_trial(folders):
    """New pages for the independent visible width check and the standard readers."""
    cases = sheets.WIDTH_TRIAL
    result = field_comparison(
        folders,
        cases,
        {
            "highways": ["locknewplans"],
            "rail": ["lockstation"],
            "profiles_and_details": ["locklimits"],
            "illustrations": ["lockopen"],
        },
    )
    return check_exclusions(folders, cases, result)


def grid_trial(folders):
    """Reserved after the first labelled grid and open section replays."""
    cases = sheets.GRID_TRIAL
    result = field_comparison(
        folders,
        cases,
        {
            "highways": ["lockclass", "lockappendix"],
            "a5": ["locka5"],
            "a7": ["locka7"],
            "structures": ["locksubways"],
            "rural": ["lockrural"],
        },
    )
    return check_exclusions(folders, cases, result)


def structure_trial(folders):
    """New earlier designs for a familiar road scheme. Keep missing glyphs separate."""
    cases = sheets.STRUCTURE_TRIAL
    result = field_comparison(folders, cases, {"highways": list(cases)})
    return check_exclusions(folders, cases, result)


def opening_trial(folders):
    """Keep consultation sections without drawing numbers separate from A27 sheets."""
    cases = sheets.OPENING_TRIAL
    return field_comparison(
        folders, cases, {"arundel": ["lockarun"], "consultation": ["lockbores"]}
    )


def caption_trial(folders):
    """Keep repeated layout families separate from previously reviewed section details."""
    return field_comparison(
        folders,
        sheets.CAPTION_TRIAL,
        {"other_routes": ["lockalternatives"], "arundel_options": ["lockoptions"]},
    )


def section_trial(folders):
    """Typical sections, general arrangements and profiles share no drawing numbers."""
    return field_comparison(
        folders,
        sheets.SECTION_TRIAL,
        {
            "typical_sections": ["lockcarriageways"],
            "general_arrangements": ["lockalignments"],
            "profiles": ["lockchainage"],
        },
    )


def check_exclusions(folders, cases, result):
    refs = combined({case: sheets.manifest(case)["targets"] for case in cases}, cases)
    result["exclusions"] = {
        side: exclusion_checks(combined(sheet_sets(folder, side, cases), cases), refs)
        for side, folder in folders.items()
    }
    return result


def selected_by_mode(panels, cases):
    return {
        name: rows
        for name, rows in panels.items()
        if name in cases and name.split("_")[-1] not in (*scan.RENDERS, "copier")
    }


def project_readings(panels, review):
    """Count disagreements separately from readings lacking selected targets."""
    report = reviewed(panels, review)
    base = selected_by_mode(panels, panels)
    summary = {}
    for group, chosen in (("original", base.keys()), ("copies", panels.keys() - base.keys())):
        outcomes = Counter()
        for name in chosen:
            result = report.get(name)
            if result:
                outcomes.update({k: result[k] for k in ("readings", "supported", "off_panel")})
                outcomes.update(result["exceptions"])
        summary[group] = dict(outcomes)
    return {"summary": summary, "cases": report}


def input_groups(a, b):
    """Separate original calls, transformed copies and the copier controls."""
    result = {}
    for label in ("original", *scan.RENDERS, "copier"):
        cases = []
        for case in a:
            mode = case.split("_")[-1]
            if mode not in (*scan.RENDERS, "copier"):
                mode = "original"
            if mode == label:
                cases.append(case)
        x, y = combined(a, cases), combined(b, cases)
        result[label] = outcomes(x, y)
    return result


def benchmark(folders):
    before, after = folders
    runs = {k: replay(folder, k) for k, folder in folders.items()}
    a, la, old = runs[before]
    b, lb, new = runs[after]
    require(a.keys() == b.keys(), "Missing batch")
    stats = {}
    for case in a:
        p.paired(a[case], b[case])
        if case in film.DIRECT:
            groups = u.stats(case, a[case], b[case])["groups"]
            stats[case] = {k: groups[k] for k in ("all", "uk", "us") if k in groups}
    figures = {
        key: project_readings(subset(runs[key][0], film.AUDITED), read(folder / "review.json"))
        for key, folder in folders.items()
    }
    prior, current = [u.load_owner(folder)["national"]["rows"] for folder in folders.values()]
    owner_changes = {
        k: [prior[k]["queries"], current[k]["queries"]]
        for k in prior
        if prior[k]["queries"] != current[k]["queries"]
    }
    return {
        "all": outcomes(combined(a, a), combined(b, b)),
        "by_input": input_groups(a, b),
        "direct_originals": p.compare(
            combined(a, selected_by_mode(a, film.DIRECT)),
            combined(b, selected_by_mode(b, film.DIRECT)),
        ),
        "coquet": original_coquet(a, b),
        "panels": stats,
        "legacy": p.compare(la, lb),
        "diagnostics": {before: old, after: new},
        "changed_queries": owner_changes,
        "readings": figures,
    }


def groups(side, scope):
    """Return all allowed members of each redacted result file."""
    if scope == "benchmark":
        cases = inventory(side)
        earlier = {s for s in cases if s.endswith("-" + side)}
        return {"earlier": earlier, "main": cases - earlier, "review": {"review"}}
    panels = {
        "follow": sheets.FOLLOW_UP,
        "transfer": sheets.TRANSFER,
        "extra": sheets.EXTRA,
        "evaluation": sheets.EVALUATION,
        "supplemental": sheets.SUPPLEMENTAL,
        "prospective": sheets.PROSPECTIVE,
        "regional": sheets.REGIONAL,
        "wording": sheets.WORDING,
        "further": sheets.CROSS_CHECK,
        "source-trial": sheets.SOURCE_TRIAL,
        "width-trial": sheets.WIDTH_TRIAL,
        "grid-trial": sheets.GRID_TRIAL,
        "structure-trial": sheets.STRUCTURE_TRIAL,
        "opening-trial": sheets.OPENING_TRIAL,
        "caption-trial": sheets.CAPTION_TRIAL,
        "section-trial": sheets.SECTION_TRIAL,
    }
    if scope in panels:
        return {scope: {*panels[scope], "review"}}
    require(scope == "trials", "Unexpected study")
    cases = sheets.DEVELOPMENT if side == "sheets" else (*sheets.CASES, *sheets.COQUET)
    return {"trials": {*cases, "review"}}


def store(root, side, scope, folder):
    """Pack the explicitly listed JSON files from a fresh local run."""
    root.mkdir(exist_ok=True, parents=True)
    result = {}
    for name, stems in groups(side, scope).items():
        records = {stem: read(folder / f"{stem}.json") for stem in stems}
        path = root / f"{name}-{side}.json.gz"
        if path.exists():
            # Different comparisons can share an identical baseline. Never
            # overwrite a prior trial or silently borrow a different run.
            token = digest(path.read_bytes())
            require(
                c.compact(unpack(path, token, stems)) == c.compact(records),
                f"Different runs under {path.name}",
            )
            result[name] = token
        else:
            result[name] = pack(path, records)
    return result


def restore(root, side, scope, folder, checksums):
    layout = groups(side, scope)
    require(layout.keys() == checksums.keys(), "Unexpected receipt group")
    folder.mkdir()
    for name, stems in layout.items():
        data = unpack(root / f"{name}-{side}.json.gz", checksums[name], stems)
        for key in stems:
            # Only runner-defined names can reach the temporary directory.
            with (folder / (key + ".json")).open("xb") as output:
                output.write(c.compact(data[key]))


def run(source, name, scope, sides, evaluate, *, folders=None):
    """Recalculate a checked-in result or write a separate study from new runs."""
    require(len(set(sides)) == len(sides), "Repeated reader")
    versions = {k: VERSIONS[k] for k in sides}
    path = source / f"{name}.json"
    if folders is not None:
        sheets.check_selection()
        require(tuple(folders) == sides, "Different readers or reader order")
        report = evaluate(folders)
        checksums = {k: store(source, k, scope, folders[k]) for k in sides}
        data = {"readers": versions, "receipts": checksums, "results": report}
        c.save(path, data)
        return report
    with checked_study(source, name) as (result, _folders):
        return result


@contextmanager
def checked_study(source, name):
    """Expose a study's rows for display only after rechecking inputs and scores."""
    sheets.check_selection()
    scope, sides, evaluate = STUDIES[name]
    versions = {k: VERSIONS[k] for k in sides}
    doc = read(source / f"{name}.json")
    require(
        doc.keys() == {"readers", "receipts", "results"}
        and doc["readers"] == versions
        and doc["receipts"].keys() == versions.keys(),
        "Unexpected reader version",
    )
    with TemporaryDirectory() as scratch:
        folders = {k: Path(scratch) / k for k in sides}
        for key in sides:
            restore(source, key, scope, folders[key], doc["receipts"][key])
        result = evaluate(folders)
        require(c.compact(result) == c.compact(doc["results"]), "Different scores")
        yield result, folders


FINAL_PAIR = ("microfilm", "spans")
CORRIDOR_PAIR = ("microfilm", "corridors")
CARRIAGEWAY_PAIR = ("microfilm", "carriageways")
OVERPRINT_PAIR = ("microfilm", "overprints")
OPENING_PAIR = ("microfilm", "openings")
CAPTION_PAIR = ("microfilm", "captions")
RETESTS = ("microfilm", "profiles", "elevations", "spans")
# The reader order also determines the CLI directory order.
STUDIES = {
    "first": ("trials", ("microfilm", "sheets", "sections"), first_trials),
    "retests": ("trials", RETESTS, field_retests),
    "follow": ("follow", RETESTS, follow_up),
    "transfer": ("transfer", FINAL_PAIR, transfer),
    "extra": ("extra", FINAL_PAIR, additional),
    "benchmark": ("benchmark", FINAL_PAIR, benchmark),
    "benchmark-sections": ("benchmark", ("microfilm", "sections"), benchmark),
    "benchmark-profiles": ("benchmark", ("microfilm", "profiles"), benchmark),
    "retests-corridors": ("trials", CORRIDOR_PAIR, field_retests),
    "follow-corridors": ("follow", CORRIDOR_PAIR, follow_up),
    "transfer-corridors": ("transfer", CORRIDOR_PAIR, transfer),
    "extra-corridors": ("extra", CORRIDOR_PAIR, additional),
    "benchmark-corridors": ("benchmark", CORRIDOR_PAIR, benchmark),
    "unseen": ("evaluation", CORRIDOR_PAIR, evaluation),
    "retests-carriageways": ("trials", CARRIAGEWAY_PAIR, field_retests),
    "follow-carriageways": ("follow", CARRIAGEWAY_PAIR, follow_up),
    "transfer-carriageways": ("transfer", CARRIAGEWAY_PAIR, transfer),
    "extra-carriageways": ("extra", CARRIAGEWAY_PAIR, additional),
    "benchmark-carriageways": ("benchmark", CARRIAGEWAY_PAIR, benchmark),
    "retested-unseen": ("evaluation", CARRIAGEWAY_PAIR, evaluation),
    "heldout": ("supplemental", CARRIAGEWAY_PAIR, supplemental),
    "retests-overprints": ("trials", OVERPRINT_PAIR, field_retests),
    "follow-overprints": ("follow", OVERPRINT_PAIR, follow_up),
    "transfer-overprints": ("transfer", OVERPRINT_PAIR, transfer),
    "extra-overprints": ("extra", OVERPRINT_PAIR, additional),
    "benchmark-overprints": ("benchmark", OVERPRINT_PAIR, benchmark),
    "unseen-overprints": ("evaluation", OVERPRINT_PAIR, evaluation),
    "heldout-overprints": ("supplemental", OVERPRINT_PAIR, supplemental),
    "prospective": ("prospective", OVERPRINT_PAIR, prospective),
    "regional": ("regional", OVERPRINT_PAIR, regional),
    "wording": ("wording", OVERPRINT_PAIR, wording),
    "further": ("further", OVERPRINT_PAIR, cross_check),
    "source-trial": ("source-trial", OVERPRINT_PAIR, source_trial),
    "width-trial": ("width-trial", OVERPRINT_PAIR, width_trial),
    "grid-trial": ("grid-trial", OVERPRINT_PAIR, grid_trial),
    "structure-trial": ("structure-trial", OVERPRINT_PAIR, structure_trial),
    "retests-openings": ("trials", OPENING_PAIR, field_retests),
    "follow-openings": ("follow", OPENING_PAIR, follow_up),
    "transfer-openings": ("transfer", OPENING_PAIR, transfer),
    "extra-openings": ("extra", OPENING_PAIR, additional),
    "benchmark-openings": ("benchmark", OPENING_PAIR, benchmark),
    "unseen-openings": ("evaluation", OPENING_PAIR, evaluation),
    "heldout-openings": ("supplemental", OPENING_PAIR, supplemental),
    "prospective-openings": ("prospective", OPENING_PAIR, prospective),
    "regional-openings": ("regional", OPENING_PAIR, regional),
    "wording-openings": ("wording", OPENING_PAIR, wording),
    "further-openings": ("further", OPENING_PAIR, cross_check),
    "source-trial-openings": ("source-trial", OPENING_PAIR, source_trial),
    "width-trial-openings": ("width-trial", OPENING_PAIR, width_trial),
    "grid-trial-openings": ("grid-trial", OPENING_PAIR, grid_trial),
    "structure-trial-openings": ("structure-trial", OPENING_PAIR, structure_trial),
    "retests-captions": ("trials", CAPTION_PAIR, field_retests),
    "follow-captions": ("follow", CAPTION_PAIR, follow_up),
    "transfer-captions": ("transfer", CAPTION_PAIR, transfer),
    "extra-captions": ("extra", CAPTION_PAIR, additional),
    "benchmark-captions": ("benchmark", CAPTION_PAIR, benchmark),
    "unseen-captions": ("evaluation", CAPTION_PAIR, evaluation),
    "heldout-captions": ("supplemental", CAPTION_PAIR, supplemental),
    "prospective-captions": ("prospective", CAPTION_PAIR, prospective),
    "regional-captions": ("regional", CAPTION_PAIR, regional),
    "wording-captions": ("wording", CAPTION_PAIR, wording),
    "further-captions": ("further", CAPTION_PAIR, cross_check),
    "source-trial-captions": ("source-trial", CAPTION_PAIR, source_trial),
    "width-trial-captions": ("width-trial", CAPTION_PAIR, width_trial),
    "grid-trial-captions": ("grid-trial", CAPTION_PAIR, grid_trial),
    "structure-trial-captions": ("structure-trial", CAPTION_PAIR, structure_trial),
    "opening-trial-captions": ("opening-trial", CAPTION_PAIR, opening_trial),
    "section-trial": ("section-trial", CAPTION_PAIR, section_trial),
    "opening-trial": ("opening-trial", ("microfilm", "overprints", "openings"), opening_trial),
    "caption-trial": (
        "caption-trial",
        ("microfilm", "overprints", "openings", "captions"),
        caption_trial,
    ),
}


def compute(name, source=STUDY, *, folders=None):
    """Reproduce a single study. Keep the intermediate readers out of the final scores."""
    scope, sides, evaluate = STUDIES[name]
    return run(source, name, scope, sides, evaluate, folders=folders)


def trials(source=STUDY, folders=None):
    return compute("first", source, folders=folders)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=STUDY)
    parser.add_argument("--study", choices=list(STUDIES))
    parser.add_argument(
        "--folders",
        nargs="+",
        type=Path,
        help="Rebuild the selected study in a separate directory, in reader order",
    )
    args = parser.parse_args()
    if args.folders and (not args.study or args.source.resolve() == STUDY.resolve()):
        parser.error("Select one study and a separate output directory for new runs.")
    for name, (scope, sides, _) in STUDIES.items():
        if args.study and name != args.study:
            continue
        folders = None
        if args.folders:
            if len(args.folders) != len(sides):
                parser.error("Supply folders for " + ", ".join(sides))
            folders = dict(zip(sides, args.folders, strict=True))
        result = compute(name, args.source, folders=folders)
        if scope == "benchmark":
            tables = {"direct_originals": result["direct_originals"], "coquet": result["coquet"]}
        elif name == "first":
            tables = {k: result[k] for k in ("first_77", "development_77", "next_100")}
        else:
            tables = result["comparisons"][sides[-1]]
        for key, data in tables.items():
            a, b = (o["dimensions"].get("correct", 0) for o in data["observations"])
            print(
                f"{name} {key}   {data['sheets']} sheets   "
                f"numbers {data['drawing_id']['before']} -> {data['drawing_id']['after']} "
                f"of {data['drawing_id']['eligible']}   "
                f"stamps {data['observations'][0]['stamp_hits']} -> "
                f"{data['observations'][1]['stamp_hits']} of {data['stamp_pages']}   "
                f"dimensions {a} -> {b} of {data['targets']}"
            )


if __name__ == "__main__":
    main()
