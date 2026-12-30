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
    "uk_data_mcp/archive_review.py",
    "uk_data_mcp/_archive_worker.py",
    "uk_data_mcp/_report_insets.py",
    "uk_data_mcp/_short_stamp.py",
    "uk_data_mcp/_archive_wording.py",
    "uk_data_mcp/_survey_figures.py",
    "uk_data_mcp/civil_server.py",
    "uk_data_mcp/_page_worker.py",
    "uk_data_mcp/drawing_page.py",
    "uk_data_mcp/title_review.py",
    "uk_data_mcp/_bridge_layout.py",
    "uk_data_mcp/printed_dimensions.py",
    "uk_data_mcp/bridge_dimensions.py",
    "uk_data_mcp/drawing_checks.py",
    *(
        f"uk_data_mcp/bridge_check/{module}.py"
        for module in (
            "__init__",
            "_worker",
            "archive",
            "faded",
            "issue_cells",
            "linework",
            "notes",
            "raster",
            "service",
            "web",
        )
    ),
    "uk_data_mcp/civil_coverage.py",
    *(
        f"uk_data_mcp/assurance/{module}.py"
        for module in (
            "__init__",
            "_pdf_worker",
            "archive_number",
            "boxed_stamps",
            "bridge_elevations",
            "bridge_labels",
            "bridge_sections",
            "component_grid",
            "revision_layers",
            "underbridge",
            "contract_detail",
            "culvert_section",
            "dimension_lines",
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
            "cross_sections",
            "deck_details",
            "dimensions",
            "drawing_notes",
            "film_decimals",
            "film_details",
            "film_notes",
            "frame_dimensions",
            "microfilm",
            "qualified_bridge",
            "inspection_sketch",
            "article_sections",
            "grid_spacing",
            "issue_panel",
            "paired_elevation",
            "pavement_layers",
            "profile_ink",
            "profile_lines",
            "profile_vertical",
            "road_profiles",
            "raster_sections",
            "traffic_layout",
            "serial_cells",
            "pipe_sections",
            "report_figures",
            "ruled_folio",
            "scheme_panel",
            "section_axes",
            "outline_dimensions",
            "pale_plan",
            "outlined_grid",
            "outlined_notes",
            "outlined_runs",
            "outlined_extents",
            "outline_evidence",
            "ruled_footer",
            "scan_widths",
            "gantry_panels",
            "issue_cells",
            "layer_notes",
            "printed_codes",
            "drainage_arrows",
            "footpath_views",
            "plot_lettering",
            "plotted_sections",
            "profile_pipes",
            "section_chains",
            "structure_sizes",
            "repeated_title",
            "ruled_scans",
            "searchable_scan",
            "route_notes",
            "section_callouts",
            "section_notes",
            "section_openings",
            "section_widths",
            "sheet_reference",
            "small_chain",
            "support_spans",
            "sections",
            "scan_callouts",
            "scan_chain",
            "scan_frames",
            "scan_notes",
            "scan_schedules",
            "span_chain",
            "span_rows",
            "stamp_cells",
            "stamps",
            "title_ink",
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
            "examples/read_drawing.py",
            "scripts/scan_results.py",
            "scripts/scan_results.html",
            "scripts/check_selected_ocr.py",
            "scripts/check_bridge_scans.py",
            "scripts/check_bridge_sheets.py",
            "scripts/check_source_titles.py",
            "docs/validation/bridge-sheets/m5-footer-check.json",
            "docs/validation/bridge-sheets/source-titles-further.json",
            "docs/validation/bridge-sheets/source-titles-updated.json",
            "docs/validation/bridge-sheets/source-titles-updated-further.json",
            "docs/validation/bridge-sheets/source-titles-first.json",
            "docs/validation/bridge-sheets/source-titles.json",
            "scripts/bridge_sheet_results.py",
            "scripts/compare_bridge_sheets.py",
            "docs/validation/bridge-sheets/prospective.json",
            "docs/validation/bridge-sheets/regional.json",
            "docs/validation/bridge-sheets/wording.json",
            "docs/validation/bridge-sheets/wording-microfilm.json.gz",
            "docs/validation/bridge-sheets/wording-overprints.json.gz",
            "docs/validation/bridge-sheets/further.json",
            "docs/validation/bridge-sheets/benchmark-sections.json",
            *(
                f"docs/validation/bridge-sheets/{batch}-{reader}.json.gz"
                for batch in ("main", "earlier", "review")
                for reader in ("microfilm", "sections")
            ),
            "docs/validation/bridge-sheets/further-microfilm.json.gz",
            "docs/validation/bridge-sheets/further-overprints.json.gz",
            "docs/validation/bridge-lockgrove-2026-12-30.json",
            "docs/validation/bridge-lockpiffs-2026-12-30.json",
            "docs/validation/bridge-lockland-2026-12-30.json",
            "docs/validation/bridge-lockarrange-2026-12-30.json",
            "docs/validation/bridge-lockwording-2026-12-30.json",
            "docs/validation/bridge-sheets/prospective-overprints.json.gz",
            "docs/validation/bridge-sheets/regional-overprints.json.gz",
            "docs/validation/bridge-lockregional-2026-12-30.json",
            "docs/validation/bridge-lockprofiles-2026-12-30.json",
            "docs/validation/bridge-locklinks-2026-12-30.json",
            "docs/validation/bridge-lockviaduct-2026-12-30.json",
            "docs/validation/bridge-lockfigures-2026-12-30.json",
            "docs/validation/bridge-sheets/first.json",
            "docs/validation/bridge-sheets/trials-microfilm.json.gz",
            "docs/validation/bridge-sheets/trials-sections.json.gz",
            "docs/validation/bridge-locknorth-2026-12-30.json",
            "docs/validation/bridge-lockeast-2026-12-30.json",
            "docs/validation/bridge-lockstatus-2026-12-30.json",
            "scripts/check_bridge_reserve.py",
            "scripts/check_bridge_update.py",
            "scripts/compare_bridge_update.py",
            "scripts/compare_bridge_release.py",
            "scripts/compare_bridge_current.py",
            "scripts/compare_bridge_fallback.py",
            "scripts/compare_bridge_historical.py",
            "scripts/compare_bridge_microfilm.py",
            "scripts/compare_bridge_serial.py",
            "scripts/compare_bridge_interruptions.py",
            "scripts/compare_bridge_extension.py",
            "scripts/check_bridge_lines.py",
            "scripts/check_archive_marks.py",
            "scripts/compare_archive_marks.py",
            "scripts/check_bridge_insets.py",
            "scripts/compare_bridge_lines.py",
            "scripts/review_bridge_labels.py",
            "docs/validation/bridge-label-review-2026-12-27.json",
            "docs/validation/bridge-protocol.md",
            "docs/validation/bridge-lines-sample-2026-12-27.json",
            "docs/validation/bridge-lines-2026-12-27.json",
            "docs/validation/bridge-reserve-2026-12-27.json",
            "docs/validation/bridge-holdout-2026-12-27.json",
            "docs/validation/bridge-proof-2026-12-28.json",
            "docs/validation/bridge-figures-2026-12-28.json",
            "docs/validation/bridge-late-2026-12-28.json",
            "docs/validation/bridge-film-2026-12-28.json",
            "docs/validation/bridge-insets-2026-12-28.json",
            "docs/validation/bridge-rail-2026-12-28.json",
            "docs/validation/bridge-rail-figures-2026-12-28.json",
            "docs/validation/bridge-small-drawings-2026-12-28.json",
            "docs/validation/bridge-records-2026-12-28.json",
            "docs/validation/bridge-record-check-2026-12-28.json",
            "docs/validation/bridge-archive-repeat-2026-12-28.json",
            "docs/validation/bridge-addendum-2026-12-28.json",
            "docs/validation/bridge-addendum-check-2026-12-28.json",
            "docs/validation/bridge-plot-recovery-2026-12-28.json",
            "docs/validation/bridge-plots-2026-12-28.json",
            "docs/validation/bridge-plot-check-2026-12-28.json",
            "docs/validation/bridge-plot-retest-2026-12-28.json",
            "docs/validation/bridge-host-interruption-2026-12-28.json",
            "docs/validation/bridge-diagnostic-interruption-2026-12-29.json",
            "docs/images/bridge-dimensions.png",
            "docs/validation/bridge-microfilm-2026-12-28.json",
            "docs/validation/bridge-microfilm-repeat-2026-12-28.json",
            "docs/validation/bridge-microfilm-film28-2026-12-28.json",
            "docs/validation/bridge-microfilm-review-2026-12-28.json",
            "docs/validation/bridge-serial-2026-12-28.json",
            "docs/validation/bridge-additional-stops-2026-12-28.json",
            "docs/validation/bridge-trial-2026-12-28.json",
            "docs/validation/bridge-historical-2026-12-28.json",
            "docs/validation/bridge-historical-trial27-2026-12-28.json",
            "docs/validation/bridge-historical-review-2026-12-28.json",
            "docs/validation/bridge-fallback-2026-12-28.json",
            "docs/validation/bridge-fallback-late-2026-12-28.json",
            "docs/validation/bridge-fallback-review-2026-12-28.json",
            "docs/validation/bridge-release-2026-12-27.json",
            "docs/validation/bridge-current-2026-12-28.json",
            "docs/validation/bridge-current-proof-2026-12-28.json",
            "docs/validation/bridge-current-figures-2026-12-28.json",
            "docs/validation/bridge-current-review-2026-12-28.json",
            "docs/validation/bridge-current-repeat-2026-12-28.json",
            "docs/validation/bridge-extension-2026-12-27.json",
            "docs/validation/bridge-automatic-2026-12-27.json",
            "docs/validation/bridge-auto-reserve-2026-12-27.json",
            "docs/validation/bridge-auto-highways-2026-12-27.json",
            "docs/validation/bridge-auto-structures-2026-12-27.json",
            "scripts/bridge_results.py",
            "scripts/check_large_drawings.py",
            "scripts/compare_bridge_scans.py",
            "scripts/run_bridge_benchmark.py",
            "docs/validation/bridge-review.md",
            "docs/validation/bridge-summary-2026-12-27.json",
            "docs/validation/groundwork-bridge-reliability-2026-12-27.pdf",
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
