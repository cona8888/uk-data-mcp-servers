"""Run selected Groundwork checks, one batch at a time, with the installed reader.

Use one environment per reader. Give the automatic reader its own results directory.
The default is the short owner check. The full replay may take several days.
See docs/validation/bridge-review.md. No downloads without --fetch.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

if __package__:
    from . import check_bridge_reserve as reserve
    from . import compare_bridge_scans as compare
else:
    import check_bridge_reserve as reserve
    import compare_bridge_scans as compare

bridge, require = compare.bridge, compare.require
SCRIPTS = Path(__file__).resolve().parent
ENGLISH = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
SUITES = (
    "owner",
    "structures",
    "confirmation",
    "challenge",
    "archive",
    "reserve",
    "holdout",
    "proof",
    "figures",
    "late",
    "trial27",
    "film28",
    "lines",
    "extension",
    "copies",
    "repeat",
    "repeat-copies",
    "stops",
)


def installed():
    """Guard against testing the same reader twice or running without language data."""
    bridge.check_ocr()
    import tessdata

    language = Path(tessdata.data_path()) / "eng.traineddata"
    require(language.is_file(), "Missing eng.traineddata")
    require(hashlib.sha256(language.read_bytes()).hexdigest() == ENGLISH, "Different English model")
    digest = bridge.reader_hash()
    matches = [side for side, code in compare.READERS.items() if digest == code]
    if digest == reserve.update.SPANS_READER:
        reserve.update.identity(spans=True)
        return "spans"
    if digest == reserve.update.CORRIDORS_READER:
        reserve.update.identity(corridors=True)
        return "corridors"
    if digest == reserve.update.CARRIAGEWAYS_READER:
        reserve.update.identity(carriageways=True)
        return "carriageways"
    if digest == reserve.update.OVERPRINTS_READER:
        reserve.update.identity(overprints=True)
        return "overprints"
    if digest == reserve.update.OPENINGS_READER:
        reserve.update.identity(openings=True)
        return "openings"
    if digest == reserve.update.CAPTIONS_READER:
        reserve.update.identity(captions=True)
        return "captions"
    if digest == reserve.update.ELEVATIONS_READER:
        reserve.update.identity(elevations=True)
        return "elevations"
    if digest == reserve.update.PROFILES_READER:
        reserve.update.identity(profiles=True)
        return "profiles"
    if digest == reserve.update.SECTIONS_READER:
        reserve.update.identity(sections=True)
        return "sections"
    if digest == reserve.update.SHEETS_READER:
        reserve.update.identity(sheets=True)
        return "sheets"
    if digest == reserve.update.MICROFILM_READER:
        reserve.update.identity(microfilm=True)
        return "microfilm"
    if digest == reserve.update.HISTORICAL_READER:
        reserve.update.identity(historical=True)
        return "historical"
    if digest == reserve.update.FALLBACK_READER:
        reserve.update.identity(fallback=True)
        return "fallback"
    if digest == reserve.update.CURRENT_READER:
        reserve.update.identity(current=True)
        return "current"
    if digest == reserve.update.RELEASE_READER:
        reserve.update.identity(release=True)
        return "release"
    if not matches:
        reserve.update.identity()
        return "automatic"
    return matches[0]


def jobs(side, suites):
    """Return output stem, program, extra arguments, and cache scope, in run order."""
    if side in {
        "sheets",
        "sections",
        "profiles",
        "elevations",
        "spans",
        "corridors",
        "carriageways",
        "overprints",
        "openings",
        "captions",
    }:
        # Exercise precisely the same historical panels and copies. Keep
        # filenames and version flags distinct from the preceding release.
        for stem, program, args, scope in jobs("microfilm", suites):
            yield (
                stem.removesuffix("-microfilm")
                + ("-" + side if stem.endswith("-microfilm") else ""),
                program,
                ["--" + side if arg == "--microfilm" else arg for arg in args],
                scope,
            )
        return
    require(
        side
        in {
            *compare.READERS,
            "automatic",
            "release",
            "current",
            "fallback",
            "historical",
            "microfilm",
        },
        "Unknown reader",
    )
    require(set(suites) <= {*SUITES, "all", "final", "serial"} and suites, "Unknown suite")
    if "final" in suites or "serial" in suites:
        require(
            side in {"fallback", "historical", "microfilm"} and len(suites) == 1,
            "Use final or serial alone with a reader that supports that suite",
        )
        yield from jobs(side, ["owner"])
        if "serial" in suites:
            yield from jobs(side, ["stops"])
            cases = ("highways", "structures", "lines")
        else:
            cases = tuple(
                case for case in reserve.update.CASES if "_" not in case and case != "stops"
            )
        for case in cases:
            yield case, "check_bridge_update", [case, f"--{side}"], "root"
        if "final" in suites:
            for case in (
                *reserve.CASES,
                *reserve.FINAL,
                *reserve.PROOF,
                *reserve.FIGURES,
                *reserve.LATE,
                *(reserve.TRIAL if side in {"historical", "microfilm"} else ()),
                *(reserve.FILM if side == "microfilm" else ()),
            ):
                if "_" not in case:
                    yield case, "check_bridge_reserve", [case], "root"
            yield "labels", "review_bridge_labels", [], "root"
            if side == "microfilm":
                # Keep serial diagnostics separate. Use one plan for all remaining
                # old inputs, including copies and the additional label check.
                originals = set(cases)
                for stem, tool, opts, scope in jobs(side, ["all"]):
                    if stem in originals or stem == "stops" or scope == "owner":
                        continue
                    if tool == "check_bridge_reserve" and "_" not in stem:
                        continue
                    yield stem, tool, opts, scope
                yield "labels_copies", "review_bridge_labels", ["--copies"], "root"
        return
    if side == "trial":
        require(set(suites) <= {"all", "challenge", "copies"}, "Trial covers challenge only")
    chosen = set(SUITES if "all" in suites else suites)
    for suite, cases, eligible in (
        (
            "holdout",
            reserve.FINAL,
            ("before", "release", "current", "fallback", "historical", "microfilm"),
        ),
        ("proof", reserve.PROOF, ("before", "current", "fallback", "historical", "microfilm")),
        ("figures", reserve.FIGURES, ("before", "current", "fallback", "historical", "microfilm")),
        ("late", reserve.LATE, ("before", "fallback", "historical", "microfilm")),
        ("trial27", reserve.TRIAL, ("before", "historical", "microfilm")),
        ("film28", reserve.FILM, ("before", "microfilm")),
    ):
        if suite in suites:
            require(side in eligible, f"{suite} requires one of {eligible}")
        if suite not in chosen or side not in eligible:
            continue
        for case in cases:
            stem = "before/" + case if side == "before" else case
            yield stem, "check_bridge_reserve", [case], "root"
    if "owner" in chosen and side != "trial":
        suffix = (
            "after"
            if side in ("automatic", "release", "current", "fallback", "historical", "microfilm")
            else side
        )
        yield f"national-{suffix}", "check_public_highways", [], "owner"
        yield f"width-{suffix}", "check_public_width", [], "owner"
        if side in (
            "after",
            "automatic",
            "release",
            "current",
            "fallback",
            "historical",
            "microfilm",
        ):
            yield "large", "check_large_drawings", [], "owner"
    if side in ("automatic", "release", "current", "fallback", "historical", "microfilm"):
        mode = [] if side == "automatic" else [f"--{side}"]
        for case in reserve.update.CASES:
            name, _, suffix = case.partition("_")
            if name == "stops":
                continue
            if name == "structures":
                suite = "structures"
            elif case in reserve.update.HISTORY:
                suite = "repeat-copies" if suffix else "repeat"
            else:
                suite = "copies" if suffix else name
            if suite in chosen:
                yield case, "check_bridge_update", [case, *mode], "root"
        if "reserve" in chosen:
            for case in reserve.CASES:
                yield case, "check_bridge_reserve", [case], "root"
        if side in ("release", "current", "fallback", "historical", "microfilm"):
            for _, _, copies, cases in compare.old_groups():
                suite = "repeat-copies" if copies else "repeat"
                if suite not in chosen or cases[0] in reserve.update.HISTORY:
                    continue
                for batch in ([k] for k in cases) if copies else [cases]:
                    yield f"{batch[0]}-{side}", "check_scan_review", ["--sets", *batch], "root"
            if "repeat" in chosen:
                yield f"legacy-{side}", "check_drawing_recognition", [], "root"
        if "stops" in chosen:
            yield "stops", "check_bridge_update", ["stops", *mode], "root"
        return
    if side != "trial":
        for _, _, copies, cases in compare.old_groups():
            if cases[0].partition("_")[0] == "structures":
                suite = "structures"
            else:
                suite = "repeat-copies" if copies else "repeat"
            if suite not in chosen:
                continue
            for batch in ([k] for k in cases) if copies else [cases]:
                yield f"{batch[0]}-{side}", "check_scan_review", ["--sets", *batch], "root"
        if "repeat" in chosen:
            yield f"legacy-{side}", "check_drawing_recognition", [], "root"
    for case in bridge.CASES:
        root, _, suffix = case.partition("_")
        if side == "trial" and root != "challenge":
            continue
        if ("copies" if suffix else root) in chosen:
            yield f"{case}-{side}", "check_bridge_scans", [case], "root"
    if side != "trial":
        for case in reserve.update.STANDARD:
            name, _, suffix = case.partition("_")
            if ("copies" if suffix else name) in chosen:
                yield f"{case}-{side}", "check_bridge_lines", [case, "--standard"], "root"
        if "reserve" in chosen:
            for case in reserve.CASES:
                yield f"{side}/{case}", "check_bridge_reserve", [case], "root"
    # Run this selected diagnostic alone. Never insert retries into the first pass.
    if "stops" in chosen and side != "trial":
        yield f"stops-{side}", "check_bridge_scans", ["stops"], "root"


def commands(side, suites, out, cache, fetch=False):
    for stem, program, options, scope in jobs(side, suites):
        filename = out / f"{stem}.json"
        folder = cache / "highways-20261223" if scope == "owner" else cache
        command = [
            sys.executable,
            str(SCRIPTS / (program + ".py")),
            *options,
            "--cache",
            str(folder),
            "--out",
            str(
                filename.parent
                if program in {"check_bridge_update", "check_bridge_reserve"}
                else filename
            ),
        ]
        if fetch and program != "check_public_width":
            command.append("--fetch")
        yield filename, command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Local result directory")
    parser.add_argument("--cache", type=Path, default=bridge.scan.nh.ROOT / "data/raw")
    parser.add_argument(
        "--suites", choices=(*SUITES, "all", "final", "serial"), nargs="+", default=["owner"]
    )
    parser.add_argument("--fetch", action="store_true", help="Retrieve missing public sources")
    parser.add_argument("--list", action="store_true", help="Show planned files without running")
    parser.add_argument(
        "--resume", action="store_true", help="Skip existing files. Verify with the comparator."
    )
    args = parser.parse_args()
    try:
        side = installed()
        sha = (
            reserve.update.CAPTIONS
            if side == "captions"
            else reserve.update.OPENINGS
            if side == "openings"
            else reserve.update.OVERPRINTS
            if side == "overprints"
            else reserve.update.CARRIAGEWAYS
            if side == "carriageways"
            else reserve.update.CORRIDORS
            if side == "corridors"
            else reserve.update.SPANS
            if side == "spans"
            else reserve.update.ELEVATIONS
            if side == "elevations"
            else reserve.update.PROFILES
            if side == "profiles"
            else reserve.update.SECTIONS
            if side == "sections"
            else reserve.update.SHEETS
            if side == "sheets"
            else reserve.update.MICROFILM
            if side == "microfilm"
            else reserve.update.HISTORICAL
            if side == "historical"
            else reserve.update.FALLBACK
            if side == "fallback"
            else reserve.update.CURRENT
            if side == "current"
            else reserve.update.RELEASE
            if side == "release"
            else reserve.update.REVISION
            if side == "automatic"
            else bridge.READERS[compare.READERS[side]]
        )
        print(f"Testing {side}  {sha}", flush=True)
        for name in bridge.REFERENCES:
            compare.check_manifest(name)
        plan = list(commands(side, args.suites, args.out, args.cache, args.fetch))
        if not args.list and not args.resume and any(f.exists() for f, _ in plan):
            parser.error("Output already exists. Choose a new directory or use --resume.")
        for filename, command in plan:
            if args.list:
                print(filename)
                continue
            if filename.exists():
                print("Already present", filename, flush=True)
                continue
            print("Running", filename, flush=True)
            subprocess.run(command, check=True)
            if side in (
                "automatic",
                "release",
                "current",
                "fallback",
                "historical",
                "microfilm",
                "sheets",
                "sections",
                "profiles",
                "elevations",
                "spans",
                "corridors",
                "carriageways",
                "overprints",
                "openings",
                "captions",
            ):
                reserve.update.identity(
                    release=side == "release",
                    current=side == "current",
                    fallback=side == "fallback",
                    historical=side == "historical",
                    microfilm=side == "microfilm",
                    sheets=side == "sheets",
                    sections=side == "sections",
                    profiles=side == "profiles",
                    elevations=side == "elevations",
                    spans=side == "spans",
                    corridors=side == "corridors",
                    carriageways=side == "carriageways",
                    overprints=side == "overprints",
                    openings=side == "openings",
                    captions=side == "captions",
                )
            else:
                require(bridge.reader_hash() == compare.READERS[side], "Reader changed during run")
    except (OSError, ImportError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
