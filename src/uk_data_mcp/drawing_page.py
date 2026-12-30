"""Inspect one specified page of a larger PDF locally via the workspace or CLI."""

from __future__ import annotations

import asyncio
import base64
import csv
import hashlib
import io
import json
import subprocess
import sys

from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ._page_worker import MAX_PAGES, MAX_SOURCE
from .assurance.drawing import MAX_PDF, MAX_WORKERS
from .assurance.exports import dimensions_csv
from .assurance.focus import validate
from .json_safety import loads_json

INVALID = "Cannot isolate this page. Check the original PDF or use a smaller file."
MESSAGES = {
    b"encrypted": "Choose an approved, unencrypted PDF.",
    b"range": "This page is outside the PDF. Count from the first page, including covers.",
    b"limit": f"Choose a PDF with 1 to {MAX_PAGES} pages.",
    b"size": (
        "This page alone exceeds 3 MiB. Use Check PDF title for a separate text check "
        "or inspect the original."
    ),
}


def _isolate(data, number, *, title_only=False, figures_only=False):
    args = [sys.executable, "-I", "-B", "-m", "uk_data_mcp._page_worker", str(number)]
    if title_only and figures_only:
        raise ValueError("Choose one source check.")
    if title_only:
        args.append("title")
    if figures_only:
        args.append("figures")
    try:
        result = subprocess.run(
            args,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        if figures_only:
            raise ValueError("The dimension check timed out. Check the original PDF.") from None
        if title_only:
            raise ValueError("The title check timed out. Check the original PDF.") from None
        raise ValueError("Isolating the page timed out. Try a smaller PDF.") from None
    except (OSError, subprocess.SubprocessError):
        raise ValueError(INVALID) from None
    header, _, sheet = result.stdout.partition(b"\n")
    if not (0 < len(header) <= 3 and header.isdigit() and number <= int(header) <= MAX_PAGES):
        raise ValueError(MESSAGES.get(header, INVALID))
    if title_only or figures_only:
        if not sheet.startswith(b"{") or len(sheet) > (49152 if figures_only else 2048):
            raise ValueError(INVALID)
    elif not sheet.startswith(b"%PDF-") or len(sheet) > MAX_PDF:
        raise ValueError(INVALID)
    return int(header), sheet


def _source_digest(data, number, checkpoint):
    if type(number) is not int or not 1 <= number <= MAX_PAGES:
        raise ValueError(f"Choose a PDF page from 1 to {MAX_PAGES}.")
    if len(data) > MAX_SOURCE:
        raise ValueError(f"Use a PDF up to {MAX_SOURCE // 1024**2} MiB to inspect a page.")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Select a valid PDF to inspect one page.")
    digest = hashlib.sha256(data).hexdigest()
    if checkpoint is not None and checkpoint != digest:
        raise ValueError("The source PDF has changed. Read the file again.")
    return digest


def isolate_page(data: bytes | bytearray, number: int, checkpoint: str | None = None):
    """Return a bounded working sheet and provenance for the original local file."""
    digest = _source_digest(data, number, checkpoint)
    count, sheet = _isolate(data, number)
    return sheet, {"page": number, "pages": count, "sha256": digest}


def check_pdf_title(data: bytes | bytearray, number: int, checkpoint: str | None = None):
    """Read only labelled cells on the source. Never create a working sheet or a register row."""
    digest = _source_digest(data, number, checkpoint)
    count, summary = _isolate(data, number, title_only=True)
    details = json.loads(summary)
    warning = (
        "PDF text can differ from the visible sheet. Check the number and full revision "
        "on the original and in the owner’s register. No status or dimensions were checked."
    )
    source = details["fields"].get("drawing_id", {}).get("source")
    if source == "projectwise_footer":
        warning = (
            "The title box contains a set reference. The suggested number comes from the "
            "ProjectWise footer. Confirm the sheet and issue with the owner. " + warning
        )
    elif source == "component_cells":
        warning = "The number joins seven title cells. Check each part and separator. " + warning
    elif "drawing_id" not in details["fields"]:
        warning = "A shared application reference cannot identify a sheet. " + warning
    if details.get("check_pdf_view"):
        warning = "This PDF has conflicting opening panes. Check the visible layers. " + warning
    return {
        "kind": "source_title_review",
        "review_required": True,
        "source_document": {"page": number, "pages": count, "sha256": digest},
        "warning": warning,
        "fields": details["fields"],
        "outcome": details["outcome"],
        "check_pdf_view": details.get("check_pdf_view", False),
    }


def check_pdf_figures(data: bytes | bytearray, number: int, checkpoint: str | None = None):
    """Check one original page locally without copying, rasterising or changing a decision."""
    digest = _source_digest(data, number, checkpoint)
    if not MAX_WORKERS.acquire(blocking=False):
        raise ValueError("Two extraction jobs are active. Retry after one finishes.")
    try:
        count, summary = _isolate(data, number, figures_only=True)
    finally:
        MAX_WORKERS.release()
    details = json.loads(summary)
    warning = (
        "Embedded text can differ from visible print. Check units, arrows, supports, "
        "qualifiers and issue on the original. A proposed span, minimum or envelope "
        "cannot establish an as-built or safe clearance. No register or export was changed."
    )
    if details.get("check_pdf_view"):
        warning = "This PDF has conflicting opening panes. Check the visible layers. " + warning
    return {
        "kind": "source_dimension_review",
        "status": "partial",
        "review_required": True,
        "source_document": {"page": number, "pages": count, "sha256": digest},
        "provenance": (
            "One page of a supplied PDF. Check permission to use the source. "
            "Positions in thousandths from displayed top left. No measurements from scale."
        ),
        "warning": warning,
        "figures": details["figures"],
        "outcome": details["outcome"],
        "check_pdf_view": details.get("check_pdf_view", False),
    }


def page_dimensions_csv(result, source) -> bytes:
    """Keep page/sha256 for the working sheet and add the original PDF reference."""
    rows = csv.reader(io.StringIO(dimensions_csv(result).decode("utf-8-sig"), newline=""))
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow([*next(rows), "source_page", "source_pages", "source_document_sha256"])
    for row in rows:
        writer.writerow([*row, source["page"], source["pages"], source["sha256"]])
    return stream.getvalue().encode("utf-8-sig")


REVIEW_DIGEST = "X-Dimensions-SHA256"


def with_review_check(route: Route) -> Route:
    """Bind the workspace CSV to the automatic figures the user actually saw.

    OCR can run out of time at different positions on identical bytes. Compute
    the digest from the exact same exporter, including warnings and provenance.
    This needs no document cache or client-supplied rows. Direct API clients
    can still request an independent export without a previous review.
    """
    if route.path not in ("/api/assurance/{action}", "/api/assurance/page/{page}/{action}"):
        return route

    async def checked(request):
        response = await route.endpoint(request)
        if response.status_code != 200:
            return response
        action = request.path_params["action"]
        if action == "extract":
            doc = json.loads(response.body)
            if doc.get("kind") == "asset_drawing_extraction" and doc.get("dimensions"):
                source = doc.get("source_document")
                csv_data = page_dimensions_csv(doc, source) if source else dimensions_csv(doc)
                response.headers[REVIEW_DIGEST] = hashlib.sha256(csv_data).hexdigest()
        elif action == "dimensions" and REVIEW_DIGEST in request.headers:
            if request.headers.getlist(REVIEW_DIGEST) != [
                hashlib.sha256(response.body).hexdigest()
            ]:
                return JSONResponse(
                    {
                        "error": (
                            "The recheck differs from the figures or warnings on screen. "
                            "No CSV was saved. Read the drawing again and check the original."
                        )
                    },
                    status_code=409,
                )
        return response

    return Route(route.path, checked, methods=route.methods, name=route.name)


def _export(result, source):
    return Response(
        page_dimensions_csv(result, source),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="drawing-dimensions.csv"'},
    )


async def read_page(request, *, title_only=False, figures_only=False):
    """Validate a streamed PDF and bind the isolated sheet to its source digest."""
    page = request.path_params["page"]
    if not page.isascii() or not page.isdigit() or len(page) > 3 or not 1 <= int(page) <= MAX_PAGES:
        raise ValueError(f"Choose a PDF page from 1 to {MAX_PAGES}.")
    number = int(page)
    if request.headers.get("content-type", "").lower() != "application/pdf":
        raise ValueError("Select a PDF to inspect one page.")
    data = bytearray()
    async with asyncio.timeout(30):
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_SOURCE:
                raise ValueError(f"Use a PDF up to {MAX_SOURCE // 1024**2} MiB to inspect a page.")
            data.extend(chunk)
    if len(request.headers.getlist("x-document-sha256")) > 1:
        raise ValueError("Supply one source PDF fingerprint.")
    checkpoint = request.headers.get("x-document-sha256")
    reader = check_pdf_title if title_only else check_pdf_figures if figures_only else isolate_page
    return await asyncio.to_thread(reader, data, number, checkpoint)


async def inspect_page(request, call_tool):
    action = request.path_params["action"]
    if (
        action not in {"extract", "selection", "dimensions", "title", "figures"}
        or request.query_params
    ):
        raise ValueError("Single pages can only be inspected or exported for review.")
    region = request.headers.get("x-drawing-selection")
    params = {"include_previews": action != "dimensions"}
    if action == "selection":
        if not region or len(region) > 240:
            raise ValueError("Supply one selection on the isolated page.")
        selection = loads_json(region, max_depth=3, max_nodes=10)
        validate(selection, True)
        if selection["page"] != 1:
            raise ValueError("Select an area on working sheet 1.")
        params["selection"] = selection
    elif region is not None:
        raise ValueError("Selections are separate from automatic readings and exports.")

    if action == "title":
        return JSONResponse(await read_page(request, title_only=True))
    if action == "figures":
        return JSONResponse(await read_page(request, figures_only=True))
    sheet, source = await read_page(request)
    params["pdf_base64"] = base64.b64encode(sheet).decode("ascii")
    async with asyncio.timeout(55):
        result = await call_tool("extract_asset_drawing", params)
    expected = "drawing_region_review" if action == "selection" else "asset_drawing_extraction"
    if result.get("sha256") != hashlib.sha256(sheet).hexdigest() or result.get("kind") != expected:
        raise ValueError("Could not verify this working sheet. Check the original PDF.")
    if action == "dimensions":
        return _export(result, source)
    return JSONResponse({**result, "source_document": source})
