"""Run selected Groundwork checks, one batch at a time, with the installed reader.

Use one environment per reader. Save both sides under the same new output directory.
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
    from . import compare_bridge_scans as compare
else:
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
    require(matches, "Unknown assurance modules. Install one of the documented commits.")
    return matches[0]


def jobs(side, suites):
    """Return output stem, program, extra arguments, and cache scope, in run order."""
    require(side in compare.READERS, "Unknown reader")
    require(set(suites) <= {*SUITES, "all"} and suites, "Unknown suite")
    if side == "trial":
        require(set(suites) <= {"all", "challenge", "copies"}, "Trial covers challenge only")
    chosen = set(SUITES if "all" in suites else suites)
    if "owner" in chosen and side != "trial":
        yield f"national-{side}", "check_public_highways", [], "owner"
        yield f"width-{side}", "check_public_width", [], "owner"
        if side == "after":
            yield "large", "check_large_drawings", [], "owner"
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
            str(filename),
        ]
        if fetch and program != "check_public_width":
            command.append("--fetch")
        yield filename, command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Local result directory")
    parser.add_argument("--cache", type=Path, default=bridge.scan.nh.ROOT / "data/raw")
    parser.add_argument("--suites", choices=(*SUITES, "all"), nargs="+", default=["owner"])
    parser.add_argument("--fetch", action="store_true", help="Retrieve missing public sources")
    parser.add_argument("--list", action="store_true", help="Show planned files without running")
    parser.add_argument(
        "--resume", action="store_true", help="Skip existing files. Verify with the comparator."
    )
    args = parser.parse_args()
    try:
        side = installed()
        print(f"Testing {side}  {bridge.READERS[compare.READERS[side]]}", flush=True)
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
            require(bridge.reader_hash() == compare.READERS[side], "Reader changed during run")
    except (OSError, ImportError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
