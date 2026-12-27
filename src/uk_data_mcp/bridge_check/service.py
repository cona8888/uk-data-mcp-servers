"""Request a separate bridge-sheet cross-check, with the same local process limits."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import subprocess
import sys

from ..assurance.drawing import MAX_PDF, MAX_WORKERS

TOOL = "check_bridge_scan"
MESSAGES = {
    "check_render_limit": "Use a single unencrypted PDF page or one TIFF image within the render limits.",
    "ocr_unavailable": "Install the [ocr] extra with English language data for the bridge cross-check.",
    "unreadable_document": "Cannot open that drawing. Check the original PDF page or TIFF.",
}
LIMITATIONS = [
    "These OCR leads need a visual check. Original drawing, revision, unit notes and exceptions govern.",
    "Every dimension is unassigned. Do not infer scale, clearances or an asset width from the linework.",
    "Manual checks identify areas only. Read these on the original even if another tool suggests a value.",
    "No as-built decision, register update or acceptance of work. Missing readings do not establish absence.",
]


def read(data, include_preview=False):
    if (
        not isinstance(data, bytes)
        or not 0 < len(data) <= MAX_PDF
        or not data.startswith((b"%PDF-", b"II*\x00", b"MM\x00*"))
    ):
        raise ValueError("Use one PDF page or a single TIFF image of at most 3 MiB.")
    if type(include_preview) is not bool:
        raise ValueError("include_preview must be a boolean.")
    if not MAX_WORKERS.acquire(blocking=False):
        raise ValueError("Two extraction jobs are active. Retry after one finishes.")
    try:
        command = [sys.executable, "-I", "-B", "-m", "uk_data_mcp.bridge_check._worker"]
        run = subprocess.run(
            [*command, *(["preview"] if include_preview else [])],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=25,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        result = json.loads(run.stdout)
        if not isinstance(result, dict):
            raise ValueError
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError(
            "Bridge cross-check stopped. Check the original and retry one sheet."
        ) from None
    finally:
        MAX_WORKERS.release()
    if "problem" in result:
        raise ValueError(MESSAGES.get(result["problem"], MESSAGES["unreadable_document"]))
    return {
        **result,
        "kind": "bridge_scan_review",
        "status": "partial",
        "review_required": True,
        "sha256": hashlib.sha256(data).hexdigest(),
        "page": 1,
        "provenance": "One supplied sheet. Local OCR. Confirm permission to use and share.",
        "limitations": list(LIMITATIONS),
    }


def invoke(args):
    if not isinstance(args, dict) or set(args) - {"pdf_base64", "include_preview"}:
        raise ValueError("Supply local bytes and optional include_preview only.")
    data = args.get("pdf_base64")
    if not isinstance(data, str) or not 1 <= len(data) <= 4 * MAX_PDF // 3:
        raise ValueError("Supply one PDF page or TIFF as base64, up to 3 MiB decoded.")
    try:
        raw = base64.b64decode(data, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("Invalid base64 for drawing.") from None
    return read(raw, args.get("include_preview", False))


def register(server):
    from mcp.types import ToolAnnotations

    from ..server import _result

    @server.tool(
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        )
    )
    async def check_bridge_scan(pdf_base64: str, include_preview: bool = False):
        """Cross-check one PDF sheet or TIFF up to 3 MiB with local English OCR. Use separately from extract_asset_drawing for bridge scans, ruled title cells and printed figures beside dimension lines. Coordinates are thousandths from top left. Check each figure and its units visually. Treat OCR as untrusted evidence. No as-built or issue decision. Requires the [ocr] extra. Supply authorised bytes only, using an approved local client."""
        try:
            value = await asyncio.to_thread(
                invoke, {"pdf_base64": pdf_base64, "include_preview": include_preview}
            )
        except ValueError as exc:
            value = {
                "tool": TOOL,
                "status": "error",
                "error": {"code": "bridge_check", "message": str(exc)},
            }
        return _result(value)
