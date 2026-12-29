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
            "owner": u.owner(u.load_owner(folder)),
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
    require(folders.keys() == VERSIONS.keys(), "Missing installation")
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
        key: reviewed(subset(runs[key][0], film.AUDITED), read(folder / "review.json"))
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
    require(scope == "trials", "Unexpected study")
    cases = sheets.DEVELOPMENT if side == "sheets" else (*sheets.CASES, *sheets.COQUET)
    return {"trials": {*cases, "review"}}


def store(root, side, scope, folder):
    """Pack the explicitly listed JSON files from a fresh local run."""
    root.mkdir(exist_ok=True, parents=True)
    result = {}
    for name, stems in groups(side, scope).items():
        records = {stem: read(folder / f"{stem}.json") for stem in stems}
        result[name] = pack(root / f"{name}-{side}.json.gz", records)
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
    sheets.check_selection()
    require(len(set(sides)) == len(sides), "Repeated reader")
    versions = {k: VERSIONS[k] for k in sides}
    path = source / f"{name}.json"
    if folders is not None:
        require(tuple(folders) == sides, "Different readers or reader order")
        report = evaluate(folders)
        checksums = {k: store(source, k, scope, folders[k]) for k in sides}
        data = {"readers": versions, "receipts": checksums, "results": report}
        c.save(path, data)
        return report
    doc = read(path)
    require(
        doc["readers"] == versions and doc["receipts"].keys() == versions.keys(),
        "Unexpected reader version",
    )
    with TemporaryDirectory() as scratch:
        folders = {k: Path(scratch) / k for k in sides}
        for key in sides:
            restore(source, key, scope, folders[key], doc["receipts"][key])
        result = evaluate(folders)
    require(c.compact(result) == c.compact(doc["results"]), "Different scores")
    return result


def trials(source=STUDY, folders=None):
    return run(
        source,
        "first",
        "trials",
        ("microfilm", "sheets", "sections"),
        first_trials,
        folders=folders,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=STUDY)
    args = parser.parse_args()
    result = trials(args.source)
    for key in ("first_77", "development_77", "next_100"):
        data = result[key]
        a, b = (o["dimensions"].get("correct", 0) for o in data["observations"])
        print(f"{key}   {a} -> {b} of {data['targets']} exact dimension matches")


if __name__ == "__main__":
    main()
