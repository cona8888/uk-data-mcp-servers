"""Inspect one specified page of a larger PDF locally via the workspace or CLI."""

from __future__ import annotations

import asyncio
import base64
import csv
import hashlib
import io
import subprocess
import sys

from starlette.responses import JSONResponse, Response

from ._page_worker import MAX_PAGES, MAX_SOURCE
from .assurance.drawing import MAX_PDF
from .assurance.exports import dimensions_csv
from .assurance.focus import validate
from .json_safety import loads_json

INVALID = "Cannot isolate this page. Check the original PDF or use a smaller file."
MESSAGES = {
    b"encrypted": "Choose an approved, unencrypted PDF.",
    b"range": "This page is outside the PDF. Count from the first page, including covers.",
    b"limit": f"Choose a PDF with 1 to {MAX_PAGES} pages.",
    b"size": "This page alone exceeds 3 MiB. Check the original or use a smaller source.",
}


def _isolate(data, number):
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-m", "uk_data_mcp._page_worker", str(number)],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise ValueError("Isolating the page timed out. Try a smaller PDF.") from None
    except (OSError, subprocess.SubprocessError):
        raise ValueError(INVALID) from None
    header, _, sheet = result.stdout.partition(b"\n")
    if not (0 < len(header) <= 3 and header.isdigit() and number <= int(header) <= MAX_PAGES):
        raise ValueError(MESSAGES.get(header, INVALID))
    if not sheet.startswith(b"%PDF-") or len(sheet) > MAX_PDF:
        raise ValueError(INVALID)
    return int(header), sheet


def isolate_page(data: bytes | bytearray, number: int, checkpoint: str | None = None):
    """Return a bounded working sheet and provenance for the original local file."""
    if type(number) is not int or not 1 <= number <= MAX_PAGES:
        raise ValueError(f"Choose a PDF page from 1 to {MAX_PAGES}.")
    if len(data) > MAX_SOURCE:
        raise ValueError(f"Use a PDF up to {MAX_SOURCE // 1024**2} MiB to inspect a page.")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Select a valid PDF to inspect one page.")
    digest = hashlib.sha256(data).hexdigest()
    if checkpoint is not None and checkpoint != digest:
        raise ValueError("The source PDF has changed. Read the file again.")
    count, sheet = _isolate(data, number)
    return sheet, {"page": number, "pages": count, "sha256": digest}


def page_dimensions_csv(result, source) -> bytes:
    """Keep page/sha256 for the working sheet and add the original PDF reference."""
    rows = csv.reader(io.StringIO(dimensions_csv(result).decode("utf-8-sig"), newline=""))
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow([*next(rows), "source_page", "source_pages", "source_document_sha256"])
    for row in rows:
        writer.writerow([*row, source["page"], source["pages"], source["sha256"]])
    return stream.getvalue().encode("utf-8-sig")


def _export(result, source):
    return Response(
        page_dimensions_csv(result, source),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="drawing-dimensions.csv"'},
    )


async def read_page(request):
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
    checkpoint = request.headers.get("x-document-sha256")
    return await asyncio.to_thread(isolate_page, data, number, checkpoint)


async def inspect_page(request, call_tool):
    action = request.path_params["action"]
    if action not in {"extract", "selection", "dimensions"} or request.query_params:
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
