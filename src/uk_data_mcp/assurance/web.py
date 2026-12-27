"""Loopback API. All reviews and exports run through the restricted, local MCP tool set."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import zipfile
from importlib.resources import files

from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ..json_safety import loads_json
from .drawing import MAX_REQUEST
from .examples import example
from .exports import FORMAT, dimensions_csv, export

STATIC = {
    "/assurance": ("assurance.html", "text/html"),
    "/assurance.js": ("assurance.js", "text/javascript"),
    "/assurance.css": ("assurance.css", "text/css"),
}


async def _call(tool, arguments):
    from mcp import Client
    from mcp.server import MCPServer

    from .tools import register

    server = MCPServer("asset-assurance", log_level="WARNING")
    register(server)
    async with Client(server, read_timeout_seconds=45) as client:
        response = await client.call_tool(tool, arguments)
    value = response.structured_content
    if not isinstance(value, dict):
        raise ValueError("Invalid tool arguments. Check the work order and inputs.")
    if value.get("status") == "error":
        raise ValueError(value["error"]["message"])
    if value.get("kind") not in (
        "asset_drawing_extraction",
        "infrastructure_asset_assurance",
        "drawing_region_review",
    ):
        raise ValueError("No evidence was returned.")
    return value


def _example_zip(case, stage):
    pack = example(case, stage)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("order.json", json.dumps(pack["order"], indent=2) + "\n")
        z.writestr("register.csv", pack["register_csv"])
        for key, pdf in pack["documents"].items():
            z.writestr(key + ".pdf", base64.b64decode(pdf, validate=True))
        z.writestr(
            "README.txt",
            "Fictional training material only. No real asset or owner information.\n"
            "Unzip the files, then choose the order, register, drawings and evidence in the local "
            "assurance workspace. Keep both stages separate. No construction or safety use.\n",
        )
    return buffer.getvalue()


def routes(json_body):
    lock = asyncio.Lock()

    async def static(request):
        file, mime = STATIC[request.url.path]
        return Response(files("uk_data_mcp").joinpath("web", file).read_bytes(), media_type=mime)

    async def bundle(request):
        case = request.path_params["case"]
        stage = request.path_params["stage"]
        try:
            data = _example_zip(case, stage)
        except ValueError:
            return JSONResponse({"error": "Unknown example or stage."}, status_code=404)
        return Response(
            data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{case}-{stage}.zip"'},
        )

    async def title_example(request):
        kind = request.path_params["kind"]
        if kind not in {"layout", "scan", "faded"}:
            return Response(status_code=404)
        name = f"title-{kind}.pdf"
        sheet = files("uk_data_mcp.assurance").joinpath("samples", name)
        return Response(
            sheet.read_bytes(),
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{name}"'},
        )

    async def analyse(request):
        if lock.locked():
            return JSONResponse(
                {"error": "Another review is running. Retry shortly."}, status_code=409
            )
        async with lock:
            try:
                action = request.path_params["action"]
                if "page" in request.path_params:
                    from ..drawing_page import inspect_page

                    return await inspect_page(request, _call)
                if action not in {"extract", "selection", "dimensions", "review", *FORMAT}:
                    raise ValueError("Unknown asset review action.")
                params = await json_body(request, MAX_REQUEST)
                if isinstance(params.get("order"), str):
                    if len(params["order"]) > 32768:
                        raise ValueError("Use a work order up to 32 KiB.")
                    params["order"] = loads_json(params["order"], max_depth=5, max_nodes=100)
                inspect = action in {"extract", "dimensions", "selection"}
                tool = "extract_asset_drawing" if inspect else "asset_assurance"
                if action == "dimensions" and set(params) != {"pdf_base64"}:
                    raise ValueError("Supply the original drawing to export its dimensions.")
                if action == "selection":
                    if set(params) != {"pdf_base64", "selection"} or not isinstance(
                        params["selection"], dict
                    ):
                        raise ValueError("Supply one local drawing and a page selection.")
                    params["include_previews"] = True
                elif set(params) - (
                    {"pdf_base64", "case", "stage", "document"}
                    if inspect
                    else {"case", "stage", "order", "register_csv", "documents"}
                ):
                    raise ValueError("Supply original inputs. Reports and paths are not accepted.")
                if action == "extract" and params.get("pdf_base64"):
                    # Only the local, single-document inspector asks for source pixels.
                    params["include_previews"] = True
                async with asyncio.timeout(55):
                    result = await _call(tool, params)
                if (action == "selection") != (result["kind"] == "drawing_region_review"):
                    raise ValueError("Unexpected drawing review response.")
                if action == "dimensions":
                    return Response(
                        dimensions_csv(result),
                        media_type="text/csv",
                        headers={
                            "Content-Disposition": 'attachment; filename="drawing-dimensions.csv"'
                        },
                    )
                if action in FORMAT:
                    name, mime = FORMAT[action]
                    return Response(
                        export(result, action),
                        media_type=mime,
                        headers={"Content-Disposition": f'attachment; filename="{name}"'},
                    )
                return JSONResponse(result)
            except (UnicodeError, TypeError):
                return JSONResponse(
                    {"error": "Check the input format and encoding."}, status_code=400
                )
            except ValueError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            except TimeoutError:
                return JSONResponse(
                    {"error": "Review timed out. Use a smaller pack."}, status_code=504
                )
            except Exception:
                return JSONResponse(
                    {"error": "Local review unavailable. Check the installation and retry."},
                    status_code=502,
                )

    return [
        *(Route(path, static) for path in STATIC),
        Route("/api/assurance/examples/{case}/{stage}", bundle),
        Route("/api/assurance/title-example/{kind}", title_example),
        Route("/api/assurance/page/{page}/{action}", analyse, methods=["POST"]),
        Route("/api/assurance/{action}", analyse, methods=["POST"]),
    ]
