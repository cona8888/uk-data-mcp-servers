"""Check the built wheel against the source assets; never contact public providers."""

import hashlib
import json
import tarfile
import zipfile
from pathlib import Path

REQUIRED = (
    "uk_data_mcp/server.py",
    "uk_data_mcp/deskstudy.py",
    "uk_data_mcp/reporting.py",
    "uk_data_mcp/report_contract.py",
    "uk_data_mcp/json_safety.py",
    "uk_data_mcp/coverage.py",
    "uk_data_mcp/groundwater.py",
    "uk_data_mcp/sources.json",
    "uk_data_mcp/demo_desk_study.json",
    "uk_data_mcp/demo_groundwork_1_1.json",
    "uk_data_mcp/proximity.py",
    "uk_data_mcp/reconciliation.py",
    "uk_data_mcp/study_snapshot.py",
    "uk_data_mcp/adapters/environment.py",
    "uk_data_mcp/webapp.py",
    "uk_data_mcp/web/index.html",
    "uk_data_mcp/web/app.js",
    "uk_data_mcp/web/styles.css",
    "uk_data_mcp/web/assurance.html",
    "uk_data_mcp/web/assurance.css",
    "uk_data_mcp/web/assurance.js",
    "uk_data_mcp/civil_server.py",
    "uk_data_mcp/civil_coverage.py",
    *(
        f"uk_data_mcp/assurance/{module}.py"
        for module in (
            "__init__",
            "_pdf_worker",
            "boxed_stamps",
            "cli",
            "drawing",
            "examples",
            "exports",
            "inputs",
            "review",
            "tools",
            "web",
            "title_block",
            "recognition",
            "focus",
            "dimensions",
            "drawing_notes",
            "issue_cells",
            "layer_notes",
            "printed_codes",
            "sections",
            "scan_notes",
            "stamp_cells",
            "stamps",
        )
    ),
    *(
        f"uk_data_mcp/assurance/samples/{case}-{file}"
        for case in ("substation", "highways")
        for file in (
            "order.json",
            "register.csv",
            "issued.pdf",
            "first.pdf",
            "revised.pdf",
            "inspection.pdf",
            "survey.pdf",
        )
    ),
    "uk_data_mcp/assurance/samples/substation-wrong-tag.pdf",
    "uk_data_mcp/assurance/samples/highways-test.pdf",
    "uk_data_mcp/assurance/samples/title-layout.pdf",
    "uk_data_mcp/assurance/samples/title-scan.pdf",
    "uk_data_mcp/assurance/samples/title-faded.pdf",
)


def check_source_distribution():
    """The optional offline viewer also needs the template in a source install."""
    archives = list(Path("dist").glob("*.tar.gz"))
    if not archives:
        return
    if len(archives) != 1:
        raise SystemExit("Expected a single source archive from a clean build.")
    source = archives[0]
    with tarfile.open(source, "r:gz") as package:
        for name in (
            "scripts/scan_results.py",
            "scripts/scan_results.html",
            "scripts/check_selected_ocr.py",
            "docs/validation/scan-review.md",
            "docs/validation/groundwork-scan-and-dimension-reliability-2026-12-26.pdf",
        ):
            item = package.extractfile(f"{source.name.removesuffix('.tar.gz')}/{name}")
            if item is None or item.read() != Path(name).read_bytes():
                raise SystemExit(f"Source distribution file differs: {name}")
    print("Verified the drawing comparison and report in the source distribution.")


def main():
    check_source_distribution()
    wheels = list(Path("dist").glob("*.whl"))
    if len(wheels) != 1:
        raise SystemExit("Expected exactly one wheel from a clean build.")
    checks = {}
    with zipfile.ZipFile(wheels[0]) as archive:
        for name in REQUIRED:
            packaged = archive.read(name)
            expected = (Path("src") / name).read_bytes()
            if packaged != expected:
                raise SystemExit(f"Packaged file does not match source: {name}")
            checks[name] = hashlib.sha256(packaged).hexdigest()
    output = Path("ci-results")
    output.mkdir(exist_ok=True)
    (output / "wheel.json").write_text(
        json.dumps({"wheel": wheels[0].name, "files_sha256": checks}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Verified {len(checks)} required wheel files against source.")


if __name__ == "__main__":
    main()
