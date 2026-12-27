"""Loopback UI for an explicit scan cross-check. Never part of an assurance pack."""

from __future__ import annotations

import asyncio
import base64
import hashlib

from starlette.responses import JSONResponse
from starlette.routing import Route

from ..assurance.drawing import MAX_PDF
from ..drawing_page import read_page
from . import service


async def call_tool(params):
    from mcp import Client
    from mcp.server import MCPServer

    server = MCPServer("bridge-sheet", log_level="WARNING")
    service.register(server)
    async with Client(server, read_timeout_seconds=45) as client:
        reply = await client.call_tool(service.TOOL, params)
    value = reply.structured_content
    if not isinstance(value, dict):
        raise ValueError("Check the drawing and file format.")
    if value.get("status") == "error":
        raise ValueError(value["error"]["message"])
    if value.get("kind") != "bridge_scan_review":
        raise ValueError("The bridge cross-check returned no review.")
    return value


def routes(json_body):
    lock = asyncio.Lock()

    async def inspect(request):
        if lock.locked():
            return JSONResponse({"error": "One bridge check is already running."}, status_code=409)
        async with lock:
            try:
                if request.query_params or "x-drawing-selection" in request.headers:
                    raise ValueError("The bridge cross-check takes a complete sheet.")
                source = None
                if "page" in request.path_params:
                    sheet, source = await read_page(request)
                    params = {"pdf_base64": base64.b64encode(sheet).decode("ascii")}
                else:
                    params = await json_body(request, 4 * MAX_PDF // 3 + 256)
                    if set(params) != {"pdf_base64"} or not isinstance(params["pdf_base64"], str):
                        raise ValueError("Supply one sheet as base64.")
                    try:
                        sheet = base64.b64decode(params["pdf_base64"], validate=True)
                    except ValueError:
                        raise ValueError("Check the drawing encoding.") from None
                result = await call_tool({**params, "include_preview": True})
                if result.get("sha256") != hashlib.sha256(sheet).hexdigest():
                    raise ValueError("Cannot verify the working sheet.")
                if source:
                    result = {**result, "source_document": source}
                return JSONResponse(result)
            except (ValueError, UnicodeError) as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            except TimeoutError:
                return JSONResponse({"error": "Retry a smaller drawing."}, status_code=504)
            except Exception:
                return JSONResponse({"error": "Local bridge check unavailable."}, status_code=502)

    return [
        Route("/api/assurance/bridge", inspect, methods=["POST"]),
        Route("/api/assurance/page/{page}/bridge", inspect, methods=["POST"]),
    ]
