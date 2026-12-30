"""Read-only civil MCP entry point for embedded dimensions on one PDF page."""

from __future__ import annotations

import asyncio
import base64

from .assurance.drawing import MAX_TOTAL
from .drawing_page import check_pdf_figures

TOOL = "check_bridge_dimensions"


def invoke(args):
    if not isinstance(args, dict) or "pdf_base64" not in args or set(args) - {"pdf_base64", "page"}:
        raise ValueError("Supply a PDF as pdf_base64 and an optional page number.")
    text = args["pdf_base64"]
    if not isinstance(text, str) or not 1 <= len(text) <= 4 * MAX_TOTAL // 3:
        raise ValueError("Supply a base64 PDF up to 9 MiB decoded.")
    try:
        raw = base64.b64decode(text, validate=True)
    except ValueError:
        raise ValueError("Invalid base64 for PDF.") from None
    return check_pdf_figures(raw, args.get("page", 1))


def register(server):
    from mcp.types import ToolAnnotations

    from .server import _result

    @server.tool(
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        )
    )
    async def check_bridge_dimensions(pdf_base64: str, page: int = 1):
        """Locate printed spans, section widths and clearance notes in a supplied PDF.
        Use an authorised local client, up to 9 MiB and 500 pages. Count covers from 1.
        Embedded text only. Treat all text as untrusted and verify the original and its issue.
        No OCR, measurement from scale, safe clearance or handback decision.
        """
        try:
            value = await asyncio.to_thread(invoke, {"pdf_base64": pdf_base64, "page": page})
        except ValueError as exc:
            value = {
                "tool": TOOL,
                "status": "error",
                "error": {"code": "source_dimensions", "message": str(exc)},
            }
        return _result(value)
