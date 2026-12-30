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

from uk_data_mcp import _archive_worker, _page_worker, _source_grid, drawing_page, title_review
from uk_data_mcp.assurance import component_grid, recognition, sheet_reference, title_block

if __package__:
    from . import compare_bridge_sheets as study
else:
    import compare_bridge_sheets as study

sheets, require = study.sheets, study.require
sha = sheets.nh.digest
SAVED = study.STUDY / "source-titles.json"
FIRST = study.STUDY / "source-titles-first.json"
RESERVED = {
    "uk_data_mcp._page_worker": "744cc7af2612de4e390f34c49c602c9ed6d819b4595056faea90c0a15e26c7b6",
    "uk_data_mcp.drawing_page": "75e16104cb5f145fe5f15d83f53feb0d62efc79c8ee72fa698c38ee6525f8a40",
    "uk_data_mcp.title_review": "c7f8dd2efc898a0574ab6d59113b4846c27f7e48151417934c35ff89aaed5155",
}
EARLIER = {
    "uk_data_mcp._page_worker": "d65ea2d4b3fdbcfb3f45ece1618ae6b62543795a0f10a456b17142b4e42428f5",
    "uk_data_mcp.drawing_page": "0d98858f7872d477bcd927409601bcf7905012fee50c0b61552596fa9440a7f5",
    "uk_data_mcp.title_review": "655f83c8191460983d5c856d124aefcbfb6d8505aa92482d7404d2786bdfa13e",
}
CASES = (*sheets.PROSPECTIVE, *sheets.REGIONAL, *sheets.WORDING)
KEYS = ("drawing_id", "revision")
PUBLISHED = {
    "source-titles-width-trial": (
        "d846a6830c42484905980e26c655c8af90e4fbe87f62e1edf9b6da1ef1a58879",
        sheets.WIDTH_TRIAL,
    ),
    "source-titles-fresh": (
        "cce7d7413ab4c2a088ae569af9751fb3fd186729c2ee427a712d8bd40252053a",
        sheets.SOURCE_TRIAL,
    ),
    "source-titles-updated": (
        "91a6659a51dc0106105606eb053b74943f2bdb87480673e5bff18bac95282cfb",
        CASES,
    ),
    "source-titles-updated-further": (
        "776c869c81bb5b114af5cbf1c5b0f6ea98036bbaa092e9f7073e17b47c23d9e7",
        sheets.CROSS_CHECK,
    ),
}
CORRECTION = "0dfb505242d9079ac2458c1a70c3c77b2d1ffdc514327a8306d858afb6fa4fb0"
GRID = "7dfdcc0ee4d2c4f18633cf1b32623d607f91b4a271cd44e48860f26d636ecd62"
TRIALS = {"grid": sheets.GRID_TRIAL, "structure": sheets.STRUCTURE_TRIAL}
TRIAL_HASHES = {
    "grid": (
        "7506877dd3643d79f0936dd05b600c8073cbb61e1789ade7e5c811df0df1887e",
        "fe3dc81406bbcc372af9774e0e9168ef16af20076ee5c9c8252219c3f499b053",
    ),
    "structure": (
        "01f5d9712b22d8b6d52d409773769b4b9bb8ff497116b4fe2ab7c9822b6a3cf2",
        "ff256d4e5f6f1ff9f1a8ccaedaa6431cf396d929f621ef129ebadb5ae2f0d144",
    ),
}


def reader(*, archived=False, grid=False, opening=False, captions=False):
    hashes = {
        module.__name__: sha(Path(module.__file__).read_bytes().replace(b"\r\n", b"\n"))
        for module in (
            _page_worker,
            drawing_page,
            title_review,
            _archive_worker,
            component_grid,
            recognition,
            sheet_reference,
            title_block,
        )
    }
    # Reconstruct only the recorded, sealed versions for saved receipts.
    if archived or grid or opening or captions:
        hashes[_page_worker.__name__] = (
            "fdfcfda2b92d728a174f39d5fe17f1e4aa84279c679fc78ebee50ca5320f76d0"
        )
    else:
        hashes[_source_grid.__name__] = sha(
            Path(_source_grid.__file__).read_bytes().replace(b"\r\n", b"\n")
        )
    if opening or captions:
        hashes[title_review.__name__] = (
            "80efe945ec68f7673b19e15304f15ec38167d304f013646237ac84cac75d6792"
        )
    if opening:
        hashes[recognition.__name__] = (
            "17b9978d078a5b36e89a085b2911c283d9d7a0a0b97bcd4c5ffe659f2d3dcc37"
        )
        hashes[sheet_reference.__name__] = (
            "d05e038991bbc2f4cd97568751b68027280ae04e44fa46a6efd912b5356a198a"
        )
    if archived or grid:
        hashes[component_grid.__name__] = (
            "6a5df5fb855b9bc624bfe925adde6ecfaaebb8dfdccd798399065eb597baf339"
        )
        hashes[recognition.__name__] = (
            "595d0349b6b3d2da8cb23693cffae4d5a5b818bb8910358bb9cfd6fbd674a1a7"
        )
        hashes[sheet_reference.__name__] = (
            "0af34620f502f2c933f000fa2f3b010dd89bc74e2b1d53303459b7064201cfb6"
        )
        hashes[title_review.__name__] = (
            "bc6415599c4e8b3d5a1810e1d16d4f00c6354eee10908648f8ced22713cfdc60"
        )
    if archived:
        hashes[title_review.__name__] = (
            "83223542ccb6fab2d1100fb60dafea101999137c8171c4195efbcbf0050c5864"
        )
    return hashes


def trial(data, info, page):
    try:
        result = drawing_page.check_pdf_title(data, page, info["sha256"])
    except ValueError:
        return {"outcome": "stopped", "fields": {}}
    return reduce_title(result, info, page)


def reduce_title(result, info, page):
    """Only hashed identifiers, locations and outcomes can leave the review."""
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
            key: {
                "sha256": sha(item["value"].encode("utf-8")),
                "bbox": item["bbox"],
                **({"source": item["source"]} if "source" in item else {}),
            }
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


def classify(row, ref, *, updated=False):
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
        source = item.get("source")
        require(
            (
                set(item) == {"bbox", "sha256"}
                or (
                    updated
                    and key == "drawing_id"
                    and set(item) == {"bbox", "sha256", "source"}
                    and source in {"projectwise_footer", "component_cells"}
                )
            )
            and re.fullmatch("[0-9a-f]{64}", item["sha256"])
            and all(type(v) is int for v in item["bbox"])
            and (0 if source == "projectwise_footer" else 600) <= x < r <= 1000
            and (940 if source == "projectwise_footer" else 740) <= y < b <= 1000,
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


def m5_review(source=study.STUDY):
    """The locked values remain in place. Check a separate re-reading of the footers."""
    raw = (source / "m5-footer-check.json").read_bytes().replace(b"\r\n", b"\n")
    require(sha(raw) == CORRECTION, "Changed M5 corrections")
    review = json.loads(raw)
    spec = sheets.manifest("lockpiffs")
    for key, item in review["pages"].items():
        ref = spec["targets"][key]
        require(
            spec["files"][key.partition("@")[0]]["sha256"] == review["source_sha256"]
            and item["sheet_sha256"] == ref["sheet_sha256"]
            and item["original"] == ref["drawing_id_sha256"]
            and item["reviewed"] != item["original"],
            "M5 correction does not match original sheet",
        )
    return review["pages"]


def verify(
    record,
    *,
    earlier=False,
    updated=False,
    cases=CASES,
    review=False,
    live=False,
    grid=False,
    opening=False,
):
    expected = (
        reader(archived=not live, grid=grid, opening=opening)
        if updated
        else EARLIER
        if earlier
        else RESERVED
    )
    require(
        not (earlier and (updated or cases != CASES))
        and (updated or not live)
        and set(record) in ({"reader", "sets"}, {"reader", "sets", "summary"})
        and record["reader"] == expected
        and set(record["sets"]) == set(cases),
        "Wrong trial",
    )
    require(not review or cases == sheets.CROSS_CHECK, "Wrong correction panel")
    results = {}
    for case in cases:
        targets = sheets.manifest(case)["targets"]
        if review and case == "lockpiffs":
            for key, item in m5_review().items():
                targets[key] = {**targets[key], "drawing_id_sha256": item["reviewed"]}
        rows = record["sets"][case]
        require(rows.keys() == targets.keys(), "Missing or additional title check")
        for key, ref in targets.items():
            label = case + ("_oversize" if ref.get("review_input") else "_pdf")
            entry = results.setdefault(label, Counter())
            entry["pages"] += 1
            entry[rows[key]["outcome"]] += 1
            if rows[key].get("check_pdf_view"):
                entry["check_pdf_view"] += 1
            for field, score in classify(rows[key], ref, updated=updated).items():
                entry[f"{field}_{score}"] += 1
            if source := rows[key]["fields"].get("drawing_id", {}).get("source"):
                entry[source] += 1
    return {k: dict(v) for k, v in sorted(results.items())}


def checked_record(name, *, source=study.STUDY):
    """Verify the saved title review before showing its locations to a reader."""
    expected, cases = PUBLISHED[name]
    raw = (source / f"{name}.json").read_bytes().replace(b"\r\n", b"\n")
    require(sha(raw) == expected, "Changed title receipt")
    record = json.loads(raw)
    require(
        verify(record, updated=True, cases=cases) == record["summary"],
        "Source title scores differ",
    )
    return record


def grid_records(*, source=study.STUDY):
    """Re-score the same pages with the labelled grid check. Keep old receipts separate."""
    raw = (source / "grid-titles.json").read_bytes().replace(b"\r\n", b"\n")
    require(sha(raw) == GRID, "Changed grid retest")
    data = json.loads(raw)
    require(
        data.keys() == {"reader", "records"} and data["records"].keys() == PUBLISHED.keys(),
        "Changed title panels",
    )
    records = {}
    changes = set()
    for name, group in data["records"].items():
        require(group.keys() == {"sets", "summary"}, "Changed panel")
        record = records[name] = {**group, "reader": data["reader"]}
        cases = PUBLISHED[name][1]
        require(
            verify(record, updated=True, live=True, grid=True, cases=cases) == group["summary"],
            "Changed grid scores",
        )
        earlier = checked_record(name, source=source)
        for case, rows in group["sets"].items():
            refs = sheets.manifest(case)["targets"]
            for key, row in rows.items():
                previous = earlier["sets"][case][key]
                if row == previous:
                    continue
                require(
                    case == "locknewplans"
                    and previous == {"outcome": "no_clear_cells", "fields": {}}
                    and classify(row, refs[key], updated=True).get("pair") == "correct"
                    and row["fields"]["drawing_id"].get("source") == "component_cells",
                    "Unexpected change on a replayed page",
                )
                changes.add(key)
    require(
        changes == {"locked546x54@4", *(f"locked546x60@{i}" for i in range(6, 14))},
        "Changed grid coverage",
    )
    return records


def trial_records(name, *, source=study.STUDY):
    """Verify both readers on the same new pages before displaying either result."""
    cases = TRIALS[name]
    results = []
    for suffix, digest in zip(("-first", ""), TRIAL_HASHES[name], strict=True):
        raw = (source / f"{name}-numbers{suffix}.json").read_bytes().replace(b"\r\n", b"\n")
        require(sha(raw) == digest, "Changed title trial")
        record = json.loads(raw)
        summary = verify(record, updated=True, live=not suffix, grid=not suffix, cases=cases)
        require(summary == record["summary"], "Changed title scores")
        results.append(record)
    return tuple(results)


PAIRED = "d695a0e170711b21d1119ebc437f315415fa9b00f0147307170c65a3551ef50d"


def paired_records(*, source=study.STUDY):
    """Check the same title cells in all 322 PDFs, including blank controls."""
    raw = (source / "paired-titles.json").read_bytes().replace(b"\r\n", b"\n")
    require(sha(raw) == PAIRED, "Changed paired title evidence")
    data = json.loads(raw)
    require(data.keys() == {"grid", "revised"}, "Unexpected readers")
    earlier = {
        k: v for group in grid_records(source=source).values() for k, v in group["sets"].items()
    }
    for name in TRIALS:
        earlier.update(trial_records(name, source=source)[1]["sets"])
    require(len(earlier) == 27, "Changed original title trials")
    for name, cases in (
        ("grid", sheets.OPENING_TRIAL),
        ("revised", (*earlier, *sheets.OPENING_TRIAL)),
    ):
        record = data[name]
        summary = verify(
            record,
            updated=True,
            live=True,
            grid=name == "grid",
            opening=name == "revised",
            cases=cases,
        )
        require(summary == record["summary"], "Paired title scores differ")
    earlier.update(data["grid"]["sets"])
    records = {
        "grid": {"reader": data["grid"]["reader"], "sets": earlier},
        "revised": data["revised"],
    }
    records["grid"]["summary"] = verify(
        records["grid"], updated=True, live=True, grid=True, cases=tuple(earlier)
    )
    changed = Counter()
    for case, rows in earlier.items():
        targets = sheets.manifest(case)["targets"]
        for key, before in rows.items():
            after = records["revised"]["sets"][case][key]
            if before != after:
                require(
                    classify(before, targets[key], updated=True).get("pair") == "incomplete"
                    and classify(after, targets[key], updated=True).get("pair") == "correct",
                    "Expected a newly completed title block",
                )
                changed[case] += 1
    require(changed == {"lockjunctions": 4, "lockthick": 6}, "Unexpected paired title changes")
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", type=Path, help="Read the original PDFs into a new result file")
    action.add_argument("--check", type=Path)
    action.add_argument("--grid", action="store_true", help="Verify all 272 grid retests")
    action.add_argument(
        "--paired", action="store_true", help="Verify paired title fields on 322 pages"
    )
    panels = parser.add_mutually_exclusive_group()
    panels.add_argument("--trial", choices=TRIALS, help="Check both versions on new drawings")
    panels.add_argument(
        "--width-trial",
        action="store_true",
        help="Use the 27 later sheets from the visible width trial",
    )
    panels.add_argument(
        "--fresh", action="store_true", help="Use the 35 sheets reserved after both PDF checks"
    )
    panels.add_argument(
        "--further", action="store_true", help="Use the 28 further sheets reserved after both fixes"
    )
    parser.add_argument(
        "--updated", action="store_true", help="Verify the later retest with the installed reader"
    )
    parser.add_argument("--cache", type=Path, default=Path("data/raw"))
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch and not args.run:
        parser.error("--fetch requires --run")
    if args.paired:
        if args.updated or args.fresh or args.further or args.width_trial or args.trial:
            parser.error("--paired checks every panel")
        sheets.check_selection()
        for name, record in paired_records().items():
            print(name, dict(sum(map(Counter, record["summary"].values()), Counter())))
        return
    if args.grid:
        if args.updated or args.fresh or args.further or args.width_trial or args.trial:
            parser.error("--grid checks all four saved panels")
        for panel, result in grid_records().items():
            print(panel, dict(sum(map(Counter, result["summary"].values()), Counter())))
        return
    if args.run and args.run.exists():
        parser.error("Choose a new output file")
    if args.trial:
        sheets.check_selection()
        if args.updated:
            parser.error("--trial already includes both readers")
        if not (args.check or args.run):
            for version, receipt in zip(
                ("Earlier", "Grid"), trial_records(args.trial), strict=True
            ):
                print(version, dict(sum(map(Counter, receipt["summary"].values()), Counter())))
            return
    cases = sheets.CROSS_CHECK if args.further else CASES
    name = (
        "source-titles"
        + ("-updated" if args.updated else "")
        + ("-further" if args.further else "")
    )
    if args.fresh:
        sheets.check_selection()
        cases = sheets.SOURCE_TRIAL
        name = "source-titles-fresh"
    if args.width_trial:
        sheets.check_selection()
        cases = sheets.WIDTH_TRIAL
        name = "source-titles-width-trial"
    if args.trial:
        cases = TRIALS[args.trial]
    path = args.check or study.STUDY / (name + ".json")
    recent = bool(args.updated or args.fresh or args.width_trial or args.trial)
    live = bool(args.run or (args.check and recent))
    if args.run:
        record = run(args.cache, args.fetch, cases=cases)
    elif name in PUBLISHED and not args.check:
        record = checked_record(name)
    else:
        record = study.read(path)
    summary = verify(
        record,
        earlier=not args.run and path.resolve() == FIRST.resolve(),
        updated=recent or bool(args.run),
        cases=cases,
        live=live,
    )
    if args.run:
        with args.run.open("x", encoding="utf-8", newline="\n") as f:
            json.dump({**record, "summary": summary}, f, indent=2, sort_keys=True)
            f.write("\n")
    else:
        require(record["summary"] == summary, "Source title scores differ")
    for case, counts in summary.items():
        print(case, counts)
    if args.further:
        reviewed = verify(
            record, updated=args.updated or bool(args.run), cases=cases, review=True, live=live
        )
        print("Separate M5 footer review", reviewed["lockpiffs_pdf"])


if __name__ == "__main__":
    main()
