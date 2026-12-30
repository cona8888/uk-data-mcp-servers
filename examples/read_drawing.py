"""Read a drawing or selected PDF pages with the local civil MCP. Defaults to a faded sample.

Install with python -m pip install --only-binary=tesserocr ".[ocr]" first.
Use only files you are authorised to process. Keep the CSV with its source drawing.
"""

import argparse
import asyncio
import base64
import hashlib
import json
import re
import sys
from importlib.resources import files
from pathlib import Path

from mcp import Client, StdioServerParameters

from uk_data_mcp.assurance.drawing import MAX_PDF
from uk_data_mcp.assurance.exports import dimensions_csv
from uk_data_mcp.assurance.focus import validate
from uk_data_mcp.drawing_checks import paired_figures
from uk_data_mcp.drawing_page import (
    MAX_PAGES,
    MAX_SOURCE,
    check_pdf_figures,
    check_pdf_title,
    isolate_page,
    page_dimensions_csv,
)


def source(path, sample):
    if path is None:
        return (
            files("uk_data_mcp.assurance").joinpath("samples", f"title-{sample}.pdf").read_bytes()
        )
    if not path.is_file():
        raise ValueError("Choose one local PDF or single-page TIFF.")
    with path.open("rb") as f:
        data = f.read(MAX_PDF + 1)
    if not 0 < len(data) <= MAX_PDF:
        raise ValueError("Choose a non-empty drawing of at most 3 MiB.")
    return data


async def extract(data, selection=None, *, bridge=False, archive=False, widths=False):
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=90) as client:
        arguments = {"pdf_base64": base64.b64encode(data).decode("ascii")}
        if selection is not None:
            arguments["selection"] = selection
        tool = "check_bridge_scan" if bridge else "extract_asset_drawing"
        if archive:
            tool = "check_archive_marks"
        if widths:
            tool = "check_printed_widths"
        reply = await client.call_tool(tool, arguments)
        doc = reply.structured_content
        if (bridge or archive or widths) and doc and doc.get("status") == "error":
            raise ValueError(doc["error"]["message"])
        if reply.is_error or not doc or doc.get("status") not in {"ok", "partial"}:
            raise ValueError("Extraction failed. Check file type, size and readability.")
        if archive and (
            doc.get("kind") != "archive_marks" or doc.get("review_required") is not True
        ):
            raise ValueError("Cannot verify the archive check.")
        if widths and (
            doc.get("kind") != "printed_width_review" or doc.get("review_required") is not True
        ):
            raise ValueError("Cannot verify the printed width check.")
        if doc["sha256"] != hashlib.sha256(data).hexdigest():
            raise ValueError("The file fingerprint changed. Check the source.")
        return doc


def shared_reference(value):
    return (
        isinstance(value, str)
        and re.fullmatch(
            r"[A-Z]{2}\d{6}\s*/\s*APP\s*/\s*\d+(?:\.\d+)*(?:/[A-Z0-9.-]+)?",
            value.strip(),
            re.I | re.ASCII,
        )
        is not None
    )


def repeated_revision(value, revision):
    """Prompt a check of a possible joined issue without stripping a real suffix."""
    if not isinstance(value, str) or not isinstance(revision, str):
        return False
    issue = revision.strip().upper()
    if not re.fullmatch(r"[A-Z]{1,2}[0-9]{1,3}(?:\.[0-9]{1,2})?", issue, re.ASCII):
        return False
    return value.strip().upper().endswith(("-" + issue, "_" + issue, "/" + issue))


def numeric_ocr_revision(fields):
    """A purely numeric issue can be correct. Never infer or prepend a letter."""
    field = fields.get("revision", {})
    value = field.get("value")
    return (
        field.get("state") == "candidate"
        and isinstance(value, str)
        and bool(re.fullmatch(r"[0-9]+", value.strip()))
        and any(hit.get("method") == "ocr" for hit in field.get("occurrences", ()))
    )


def check_page_number(value, revision=None):
    """Flag a possible multi-sheet application code without changing the underlying reading."""
    if shared_reference(value):
        print(
            "Possible shared planning application reference. Check the individual drawing number "
            "below the frame and in the owner's register."
        )
    if repeated_revision(value, revision):
        print(
            "The number ends with the reported revision. Check both title cells and "
            "the register before keeping or removing the suffix."
        )


def show_archive(doc):
    print("Archive check only. Positions in thousandths from the top left of sheet 1.")
    print("Check every mark on the issued drawing. A blank result leaves the question open.")
    for field, label in (
        ("footer", "Possible footer number"),
        ("number", "Repeated drawing number"),
        ("caption", "Possible bridge caption"),
        ("wording", "Possible record wording"),
        ("stamp", "Possible stamp"),
    ):
        if mark := doc.get(field):
            print(f"{label}  {ascii(mark['source_text'])}  {mark['bbox']}")
            if "repeat_bbox" in mark:
                print(f"Repeated at  {mark['repeat_bbox']}")
            if "note_bbox" in mark:
                print(f"Read the whole note  {mark['note_bbox']}")
    if rev := doc.get("revision_lead"):
        print(f"Possible revision  {ascii(rev['source_text'])}  {rev['bbox']}")
        print("Check the revision cell on the original and the issue register.")
    if "plot_titles_only" in doc["issues"]:
        print("Only the two title areas were eligible for OCR. Check the original plot.")
    if "plot_crops_only" in doc["issues"]:
        print("Only small title and note areas were eligible for OCR. Check the full plot.")
    if span := doc.get("main_span_lead"):
        print(f"Possible main span  {ascii(span['source_text'])}  {span['line_bbox']}")
        print("This may describe a proposed option. Check the definition and issued drawing.")
    if "check_record_basis" in doc["issues"]:
        print("Read the qualification. Check who supplied the information and any site survey.")
    if "check_render_limit" in doc["issues"]:
        print("Text only. Image check incomplete. Inspect the original.")
    if image := doc.get("inset"):
        print(f"Small drawing  {image['bbox']}   Source pixels  {image['source_pixels']}")
        for area in image.get("corners", []):
            print(f"Inspect corner  {area['bbox']}  {-area['rotate_ccw'] % 360} deg CW")
    if note := doc.get("figure_note"):
        print(
            f"Read {-note['rotate_ccw'] % 360} deg CW. Local units  {ascii(note['source_text'])}  {note['bbox']}"
        )
        print("Unassigned figures. Check the tick marks and unit note on this detail.")
        for fig in doc["figure_leads"]:
            print(
                f"Possible figure  {ascii(fig['source_text'])} mm  {fig['bbox']}  Line  {fig['line_bbox']}"
            )
    for lead in doc.get("printed_leads", []):
        print(
            f"Local label  {ascii(lead['source_text'])}  {lead['label_bbox']}  "
            f"{-lead['rotate_ccw'] % 360} deg CW. Verify the decimal point and feature."
        )
    if doc["issues"]:
        print("Review flags   " + ", ".join(doc["issues"]))
    print("No change to the standard readings or CSV.")


def show(doc):
    print("Check every suggestion against the original. No approval or register change.")
    print(f"Read status  {doc['status']}    SHA-256  {doc['sha256']}")
    if doc.get("kind") == "archive_marks":
        show_archive(doc)
        return
    if doc.get("kind") == "printed_width_review":
        print("Visible print only. Check against the original and current issue.")
        print("Positions in thousandths from top left. Never add totals to components.")
        if title := doc["title"]:
            print(f"Number  {ascii(title['drawing_id'])}  {title['bbox']}")
            print(f"Revision  {ascii(title['revision'])}  {title['revision_bbox']}")
        for item in doc["dimensions"]:
            print(f"{item['label']}  {item['printed']}  {item['value_mm']} mm  {item['bbox']}")
        if doc["issues"]:
            print("Review flags   " + ", ".join(doc["issues"]))
        return
    if doc.get("kind") == "bridge_scan_review":
        print("Bridge cross-check. All figures are unassigned. Verify units on the original.")
        if cells := doc["title"]:
            issue = cells["revision"] or "unresolved"
            check_page_number(cells["drawing_id"], cells["revision"])
            print(f"Drawing  {cells['drawing_id']}  Revision  {issue}  {cells['bbox']}")
        for n, d in enumerate(doc["dimensions"], 1):
            print(
                f"Figure {n}  {d['printed']}  {d['value_mm']} mm  {d['bbox']}"
                f"  {d['unit_basis']}  {d['unit_bbox']}"
            )
        for area in doc.get("manual_checks", []):
            clockwise = -area["rotate_ccw"] % 360
            print(f"Read manually  {area['bbox']}  {clockwise} deg CW")
        if doc["issues"]:
            print("Review flags   " + ", ".join(doc["issues"]))
        return
    if doc.get("kind") == "drawing_region_review":
        print(f"Selected area on page {doc['page']}    {doc['bbox']}    {doc['rotate']} deg CW")
        for candidate in doc["readings"]:
            print(f"{ascii(candidate['text'])}    {', '.join(candidate['passes'])}")
        if doc["issues"]:
            print("Review flags   " + ", ".join(doc["issues"]))
        print("Manual check only. The passes can agree and still be wrong.")
        return
    for key in ("drawing_id", "revision", "document_type"):
        field = doc["fields"].get(key, {})
        if key == "drawing_id" and field.get("state") == "candidate":
            issue = doc["fields"].get("revision", {})
            check_page_number(
                field.get("value"),
                issue.get("value") if issue.get("state") == "candidate" else None,
            )
        value = ascii(field["value"]) if field.get("state") == "candidate" else "check manually"
        print(f"{key:16} {value}")
        if key == "revision" and numeric_ocr_revision(doc["fields"]):
            print(
                "OCR found only digits in the revision. A leading letter may be missing. "
                "Check both edges of the printed cell and the issue register."
            )
    for hint in doc["stamp_hints"]:
        print(f"Page {hint['page']}    Possible stamp at {hint['bbox']}. Verify the wording.")
    for dispute in doc.get("disputed_figures", ()):
        print(
            f"Page {dispute['page']}    Figure withheld at {dispute['bbox']}. "
            f"Wider crop {dispute['wide_read']}, isolated figure {dispute['isolated_read']}. "
            "Check the original."
        )
    for d in doc["dimensions"]:
        caution = (
            " base term only"
            if d["kind"] == "clearance" and d.get("label", "").lower().startswith("base term only")
            else ""
        )
        print(
            f"Page {d['page']}    {d['kind']}    {d['value_mm']} mm{caution}    "
            f"{d['method']}    {d['bbox']}"
        )
        if d.get("context"):
            print(f"    {d['context']}")
    if not doc["dimensions"]:
        if doc.get("disputed_figures"):
            print("No undisputed dimensions. Inspect the full sheet.")
        else:
            print("No printed dimensions located. Inspect the full sheet.")
    issues = sorted({p["problem"] for p in doc["problems"]})
    if issues:
        print("Review flags   " + ", ".join(issues))
    if "ocr_unavailable" in issues:
        print('For local OCR install with python -m pip install --only-binary=tesserocr ".[ocr]"')


async def compare_sheet(data):
    """Run two checks sequentially so a busy or stopped worker is explicit."""
    results = []
    for bridge in (False, True):
        try:
            result = await extract(data, bridge=bridge)
        except (TimeoutError, OSError, ValueError) as exc:
            print("Bridge check" if bridge else "Standard read", "unavailable.", str(exc))
            results.append(None)
        else:
            results.append(result)
            show(result)
    standard, extra = results
    if not standard or not extra:
        raise ValueError("Comparison incomplete. Inspect the original sheet.")
    pairs = paired_figures(standard, extra)
    print(f"Uniquely overlapping figures  {len(pairs)}. Always verify each reading.")
    for link in pairs:
        if not link["disagree"]:
            continue
        first = standard["dimensions"][link["standard"]]
        second = extra["dimensions"][link["bridge"]]
        print(
            f"Readings differ at {first['bbox']}. Standard {first['value_mm']} mm,"
            f" bridge figure {link['bridge'] + 1} gave {second['value_mm']} mm."
            " Check the original number, decimal point and unit."
        )


async def review_page(pdf, page, digest):
    """Use a fresh local MCP per page. Never pass through previews or worker error text."""
    record = {"source_page": page, "source_document_sha256": digest, "review_required": True}
    try:
        sheet, origin = isolate_page(pdf, page, checkpoint=digest)
    except ValueError as error:
        # isolate_page supplies a fixed, local explanation for each rejected page.
        return dict(record, status="stopped", stage="isolation", reason=str(error)), None
    record.update(source_pages=origin["pages"], sheet_sha256=hashlib.sha256(sheet).hexdigest())
    try:
        doc = await extract(sheet)
    except Exception:
        # A broken transport may surface as an ExceptionGroup. Do not stop later
        # requests or log the underlying content of a private document.
        return dict(record, status="stopped", stage="extraction"), None
    if (
        doc.get("kind") != "asset_drawing_extraction"
        or doc.get("status") not in {"partial", "ok"}
        or doc.get("sha256") != record["sheet_sha256"]
    ):
        return dict(record, status="stopped", stage="verification"), None
    flags = {item["problem"] for item in doc["problems"]}
    if doc.get("page_count") != 1:
        return dict(record, status="stopped", stage="reading", warnings=sorted(flags)), None
    candidates = {
        name: field["value"]
        for name, field in doc["fields"].items()
        if name in {"drawing_id", "revision", "document_type"} and field["state"] == "candidate"
    }
    if shared_reference(candidates.get("drawing_id")):
        flags.add("check_individual_number_below_frame")
    if repeated_revision(candidates.get("drawing_id"), candidates.get("revision")):
        flags.add("check_revision_suffix")
    if numeric_ocr_revision(doc["fields"]):
        flags.add("check_revision_prefix")
    record.update(
        status=doc["status"],
        parser=doc["parser"],
        candidates=candidates,
        warnings=sorted(flags),
        figures=len(doc["dimensions"]),
        disputed_figures=doc.get("disputed_figures", []),
        stamp_hints=doc["stamp_hints"],
    )
    return record, page_dimensions_csv(doc, origin) if doc["dimensions"] else None


def save_record(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")


async def review_pages(path, pages, folder):
    """Keep the original plan and every completed attempt, including blank and failed reads."""
    if not path.is_file():
        raise ValueError("Choose one local PDF.")
    with path.open("rb") as stream:
        pdf = stream.read(MAX_SOURCE + 1)
    if not pdf.startswith(b"%PDF-") or len(pdf) > MAX_SOURCE:
        raise ValueError(f"Choose a PDF up to {MAX_SOURCE // 1024**2} MiB.")
    digest = hashlib.sha256(pdf).hexdigest()
    folder.mkdir(parents=True, exist_ok=False)
    save_record(
        folder / "plan.json",
        {
            "source_document_sha256": digest,
            "requested_pages": pages,
            "review_required": True,
            "instructions": "Check the original and issue register. Missing page records are unfinished.",
        },
    )
    stopped = 0
    for page in pages:
        record, csv = await review_page(pdf, page, digest)
        name = f"page-{page:03d}"
        if csv is not None:
            record["csv"] = name + ".csv"
            record["csv_sha256"] = hashlib.sha256(csv).hexdigest()
            with (folder / record["csv"]).open("xb") as file:
                file.write(csv)
        save_record(folder / (name + ".json"), record)
        if record["status"] == "stopped":
            stopped += 1
            print(f"Page {page} stopped during {record['stage']}. Inspect the source.", flush=True)
        else:
            print(f"Page {page}  {record['status']}  {record['figures']} figures", flush=True)
            check_page_number(
                record["candidates"].get("drawing_id"), record["candidates"].get("revision")
            )
        if record.get("warnings"):
            print("Review flags   " + ", ".join(record["warnings"]), flush=True)
    print(f"{len(pages)} requested, {stopped} stopped. Verify all results on the original.")
    return stopped


def display_title(check):
    source = check["source_document"]
    print(f"Source PDF page {source['page']} of {source['pages']}   SHA-256 {source['sha256']}")
    print("PDF title suggestions   Embedded text only")
    for key, label in (("drawing_id", "Drawing number"), ("revision", "Revision")):
        item = check["fields"].get(key)
        if item:
            x, y = item["bbox"][:2]
            print(f"{label}  {item['value']}   {x / 10:g}% across, {y / 10:g}% down")
        else:
            print(f"{label}  Check by eye")
    print(check["warning"])


def display_figures(check):
    source = check["source_document"]
    print(f"Source PDF page {source['page']} of {source['pages']}   SHA-256 {source['sha256']}")
    print("Bridge dimension suggestions   Embedded text only")
    if not check["figures"]:
        print(f"No figures to suggest ({check['outcome']}). Inspect the original.")
    for item in check["figures"]:
        x, y = item["bbox"][:2]
        basis = "sheet note" if item["unit_basis"] == "sheet_note" else "printed unit"
        figure = item["raw"]
        if item["unit_basis"] == "sheet_note" and item.get("printed_unit") == "m":
            figure += " m"
        print(
            f"{item['label']}  {figure}  ({item['value_mm']} mm, {basis})   "
            f"{x / 10:g}% across, {y / 10:g}% down"
        )
        if item.get("duplicate_print"):
            print("  Repeated print. Check both copies against the visible section.")
        if item.get("translucent_text"):
            print("  Translucent text. Check the visible layer.")
        if item.get("mixed_text"):
            print("  Hidden text elsewhere on page. Verify the complete visible note.")
    print(check["warning"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("file", nargs="?", type=Path, help="Authorised PDF or single-page TIFF")
    inputs.add_argument("--sample", choices=("layout", "scan", "faded"), default="faded")
    parser.add_argument("--csv", type=Path, help="New CSV file for checking printed dimensions")
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument(
        "--dimension-text",
        action="store_true",
        help="Check printed bridge dimensions on --source-page without copying the page",
    )
    checks.add_argument(
        "--title-text",
        action="store_true",
        help="Check embedded title text only on --source-page, even for pages over 3 MiB",
    )
    checks.add_argument(
        "--bridge", action="store_true", help="Separate OCR of dimension lines and title cells"
    )
    checks.add_argument(
        "--widths", action="store_true", help="OCR of boxed widths, road sections and ruled titles"
    )
    checks.add_argument(
        "--archive",
        action="store_true",
        help="Check footers, faded stamps and small report drawings",
    )
    checks.add_argument(
        "--compare",
        action="store_true",
        help="Read a single sheet both ways and flag differing values at the same position",
    )
    parser.add_argument(
        "--box",
        type=int,
        nargs=4,
        metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
        help="Reread a small area in thousandths of the displayed page, from top left",
    )
    pages = parser.add_mutually_exclusive_group()
    pages.add_argument("--page", type=int, help="One-based page for --box (default 1)")
    pages.add_argument(
        "--pages", type=int, nargs="+", help="Read these PDF pages one at a time, counting covers"
    )
    parser.add_argument("--out", type=Path, help="New folder for --pages records and CSVs")
    pages.add_argument(
        "--source-page",
        type=int,
        help=f"Isolate a page from a local PDF (up to {MAX_SOURCE // 1024**2} MiB, "
        f"{MAX_PAGES} pages). Count covers. The 3 MiB sheet limit excludes text-only checks.",
    )
    parser.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), help="Turn box clockwise")
    args = parser.parse_args()
    if args.pages or args.out:
        if not (args.file and args.pages and args.out):
            parser.error("Use a local PDF with --pages and --out together.")
        if (
            args.box
            or args.rotate is not None
            or args.csv
            or args.bridge
            or args.compare
            or args.archive
            or args.widths
            or args.title_text
            or args.dimension_text
        ):
            parser.error("Run extra checks separately. Each page with dimensions gets its own CSV.")
        if len(set(args.pages)) != len(args.pages) or not all(
            1 <= n <= MAX_PAGES for n in args.pages
        ):
            parser.error(f"Choose distinct PDF pages from 1 to {MAX_PAGES}.")
        try:
            stopped = asyncio.run(review_pages(args.file, args.pages, args.out))
        except FileExistsError:
            parser.error("Choose a new output folder. Existing work is preserved.")
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        if stopped:
            raise SystemExit(1)
        return
    if args.title_text and args.source_page is None:
        parser.error("Use --title-text with a PDF and --source-page.")
    if args.dimension_text and args.source_page is None:
        parser.error("Use --dimension-text with a PDF and --source-page.")
    if (
        args.bridge
        or args.compare
        or args.archive
        or args.widths
        or args.title_text
        or args.dimension_text
    ) and (args.box or args.csv):
        parser.error("Run extra checks separately from manual crops and the standard CSV.")
    if args.source_page is not None and (not args.file or not 1 <= args.source_page <= MAX_PAGES):
        parser.error(f"--source-page requires a local PDF file and a page from 1 to {MAX_PAGES}.")
    if args.box and args.csv:
        parser.error("A manual crop cannot supply a dimensions CSV.")
    if not args.box and (args.page is not None or args.rotate is not None):
        parser.error("--page and --rotate apply only with --box.")
    # Avoid sending the file to the parser for an unusable export. The exclusive
    # open below still protects a path created while the drawing is being read.
    if args.csv and args.csv.exists():
        parser.error("The output already exists. Choose a new CSV path.")
    selection = None
    if args.box:
        selection = {
            "page": 1 if args.page is None else args.page,
            "bbox": args.box,
            "rotate": args.rotate or 0,
        }
    try:
        if selection is not None:
            validate(selection, False)
        original = None
        if args.source_page is None:
            data = source(args.file, args.sample)
        else:
            if not args.file.is_file():
                raise ValueError("Choose one local PDF.")
            with args.file.open("rb") as f:
                pdf = f.read(MAX_SOURCE + 1)
            if args.dimension_text:
                display_figures(check_pdf_figures(pdf, args.source_page))
                return
            if args.title_text:
                display_title(check_pdf_title(pdf, args.source_page))
                return
            data, original = isolate_page(pdf, args.source_page)
            print(
                f"Working sheet 1 is source page {original['page']} of {original['pages']}."
                f" Original SHA-256  {original['sha256']}"
            )
        if args.compare:
            asyncio.run(compare_sheet(data))
            return
        if args.archive:
            task = extract(data, archive=True)
        elif args.widths:
            task = extract(data, widths=True)
        elif args.bridge:
            task = extract(data, bridge=True)
        else:
            task = extract(data) if selection is None else extract(data, selection=selection)
        doc = asyncio.run(task)
        show(doc)
        if args.csv:
            csv = page_dimensions_csv(doc, original) if original else dimensions_csv(doc)
            args.csv.parent.mkdir(parents=True, exist_ok=True)
            with args.csv.open("xb") as f:
                f.write(csv)
            print("Saved dimension review CSV.")
    except FileExistsError:
        parser.error("The output already exists. Choose a new CSV path.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
