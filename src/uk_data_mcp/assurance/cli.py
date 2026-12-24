"""Local-only CLI file adapter. The model's tools never receive a filesystem path."""

from __future__ import annotations

import base64
from pathlib import Path

from ..json_safety import loads_json
from .drawing import MAX_PDF
from .examples import CASES, STAGES
from .exports import FORMAT, export
from .inputs import MAX_REGISTER
from .review import TYPES
from .tools import run


def add_options(sub):
    cmd = sub.add_parser(
        "assure", help="Review an offline asset handback and optionally export a new folder"
    )
    src = cmd.add_mutually_exclusive_group(required=True)
    src.add_argument("--case", choices=CASES, help="Run a fictional case")
    src.add_argument("--order", type=Path, help="Local owner work order JSON")
    cmd.add_argument("--stage", choices=STAGES, default="first", help="Fictional cases only")
    cmd.add_argument("--register", type=Path, help="Local owner register CSV")
    for role in TYPES:
        cmd.add_argument(
            "--" + role.replace("_", "-"), type=Path, help=f"Local {role} PDF or single-page TIFF"
        )
    cmd.add_argument("--out", type=Path, help="Create this new directory for HTML, CSV and JSON")


def _read(path, limit):
    if not path.is_file():
        raise ValueError("A selected input is not a regular file.")
    with path.open("rb") as f:
        content = f.read(limit + 1)
    if len(content) > limit:
        raise ValueError("Selected file exceeds its size limit.")
    return content


def run_local(args):
    supplied = {key: getattr(args, key) for key in TYPES if getattr(args, key)}
    if args.case:
        if args.register or supplied:
            raise ValueError("Keep case and private records separate.")
        params = {"case": args.case, "stage": args.stage}
    else:
        if (
            args.stage != "first"
            or not args.register
            or not {"issued", "returned"} <= supplied.keys()
        ):
            raise ValueError(
                "Provide --order, --register, --issued and --returned without --stage."
            )
        params = {
            "order": loads_json(_read(args.order, 32_768)),
            "register_csv": _read(args.register, MAX_REGISTER).decode("utf-8-sig"),
            "documents": {
                k: base64.b64encode(_read(path, MAX_PDF)).decode() for k, path in supplied.items()
            },
        }
    report = run("asset_assurance", params)
    if not args.out or report["status"] == "error":
        return report
    artifacts = {name: export(report, kind) for kind, (name, _) in FORMAT.items()}
    try:
        args.out.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise ValueError(
            "Select a new output folder. Existing results were left unchanged."
        ) from None
    for name, content in artifacts.items():
        with (args.out / name).open("xb") as out:
            out.write(content)
    return {
        "status": report["status"],
        "decision": report["decision"],
        "summary": report["summary"],
        "folder": str(args.out),
        "files": list(artifacts),
        "technical_acceptance": None,
    }
