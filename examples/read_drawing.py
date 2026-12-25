"""Read one drawing with the local civil MCP. Defaults to a fictional, faded scan.

Install with python -m pip install --only-binary=tesserocr ".[ocr]" first.
Use only files you are authorised to process. Keep the CSV with its source drawing.
"""

import argparse
import asyncio
import base64
import hashlib
import sys
from importlib.resources import files
from pathlib import Path

from mcp import Client, StdioServerParameters

from uk_data_mcp.assurance.drawing import MAX_PDF
from uk_data_mcp.assurance.exports import dimensions_csv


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


async def extract(data):
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    async with Client(server, read_timeout_seconds=90) as client:
        reply = await client.call_tool(
            "extract_asset_drawing", {"pdf_base64": base64.b64encode(data).decode("ascii")}
        )
        doc = reply.structured_content
        if reply.is_error or not doc or doc.get("status") not in {"ok", "partial"}:
            raise ValueError("Extraction failed. Check file type, size and readability.")
        if doc["sha256"] != hashlib.sha256(data).hexdigest():
            raise ValueError("The file fingerprint changed. Check the source.")
        return doc


def show(doc):
    print("Check every suggestion against the original. No approval or register change.")
    print(f"Read status  {doc['status']}    SHA-256  {doc['sha256']}")
    for key in ("drawing_id", "revision", "document_type"):
        field = doc["fields"].get(key, {})
        value = ascii(field["value"]) if field.get("state") == "candidate" else "check manually"
        print(f"{key:16} {value}")
    for hint in doc["stamp_hints"]:
        print(f"Page {hint['page']}    Possible stamp at {hint['bbox']}. Verify the wording.")
    for d in doc["dimensions"]:
        print(
            f"Page {d['page']}    {d['kind']}    {d['value_mm']} mm    {d['method']}    {d['bbox']}"
        )
    if not doc["dimensions"]:
        print("No printed dimensions located. Inspect the full sheet.")
    issues = sorted({p["problem"] for p in doc["problems"]})
    if issues:
        print("Review flags   " + ", ".join(issues))
    if "ocr_unavailable" in issues:
        print('For local OCR install with python -m pip install --only-binary=tesserocr ".[ocr]"')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("file", nargs="?", type=Path, help="Authorised PDF or single-page TIFF")
    inputs.add_argument("--sample", choices=("layout", "scan", "faded"), default="faded")
    parser.add_argument("--csv", type=Path, help="New CSV file for checking printed dimensions")
    args = parser.parse_args()
    try:
        data = source(args.file, args.sample)
        doc = asyncio.run(extract(data))
        show(doc)
        if args.csv:
            csv = dimensions_csv(doc)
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
