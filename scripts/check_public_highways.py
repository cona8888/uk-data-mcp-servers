"""Measure public document handling by the installed civil MCP. No PDFs are bundled.

Offline by default. --fetch downloads only the pinned public sample into a local cache.
Read docs/validation/public-highways.md for scope, source rights and interpretation.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import io
import json
import logging
import ssl
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pypdf
from mcp import Client, StdioServerParameters
from pypdf.generic import DecodedStreamObject, NameObject, NumberObject

from uk_data_mcp.assurance.drawing import MAX_PDF
from uk_data_mcp.assurance.examples import example

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "docs/validation/public-highways-2026-12-23.json"
HOSTS = {
    "assets.dft.gov.uk",
    "assets.publishing.service.gov.uk",
    "nationalhighways.disclosurelog.co.uk",
    "nsip-documents.planninginspectorate.gov.uk",
}


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inputs(spec, cache, fetch, *, hosts=HOSTS, max_bytes=12 * 1024**2):
    """Validate exact originals before any parsing. Never overwrite a different file."""
    return dict(iter_inputs(spec, cache, fetch, hosts=hosts, max_bytes=max_bytes))


def _pinned_download(client, info, key):
    # Some public archives set a session cookie and redirect to exactly
    # the same document. Allow a single retry without following a new URL.
    url = info["url"]
    for attempt in range(2):
        with client.stream("GET", url) as response:
            if (
                attempt == 0
                and response.status_code == 302
                and response.headers.get("location") == url
            ):
                continue
            response.raise_for_status()
            buf = bytearray()
            for chunk in response.iter_bytes(65536):
                buf.extend(chunk)
                require(len(buf) <= info["bytes"], f"Size changed for {key}")
            return bytes(buf)
    raise ValueError(f"Could not retrieve {key}")


def iter_inputs(spec, cache, fetch, *, hosts=HOSTS, max_bytes=12 * 1024**2):
    """Check each original before use. Large panels need only one source in memory."""
    if fetch:
        cache.mkdir(exist_ok=True, parents=True)
    with httpx.Client(timeout=60, verify=ssl.create_default_context()) as client:
        for key, info in spec["files"].items():
            path = cache / (key + (".tif" if info["kind"] == "tiff" else ".pdf"))
            require(path.parent == cache and not path.is_symlink(), f"Unsafe cache path for {key}")
            require(0 < info["bytes"] <= max_bytes, f"Unexpected size for {key}")
            if path.exists():
                require(path.stat().st_size == info["bytes"], f"Size mismatch for {key}")
                data = path.read_bytes()
            else:
                require(fetch, f"Missing {path}. See --fetch.")
                url = urlsplit(info["url"])
                require(url.scheme == "https" and url.netloc in hosts, "Unexpected source")
                data = _pinned_download(client, info, key)
            require(
                len(data) == info["bytes"] and digest(data) == info["sha256"],
                f"Source changed for {key}. Inspect the release before reusing the labels.",
            )
            if not path.exists():
                with path.open("xb") as f:
                    f.write(data)
            yield key, data
            del data


def write_pdf(writer):
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


def tiff_pdf(data, *, legacy=False):
    """Preserve every original 1-bit pixel. No OCR or resampling."""
    from PIL import Image

    with Image.open(io.BytesIO(data), formats=("TIFF",)) as img:
        require(img.n_frames == 1 and img.mode == "1", "Expected one monochrome page")
        w, h = img.size
        scale = 72 / img.info["dpi"][0]
        pixels = img.tobytes()
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=w * scale, height=h * scale)
    picture = DecodedStreamObject()
    picture.set_data(pixels)
    for key, value in {"Type": "XObject", "Subtype": "Image", "ColorSpace": "DeviceGray"}.items():
        picture[NameObject("/" + key)] = NameObject("/" + value)
    for key, value in {"BitsPerComponent": 1, "Width": w, "Height": h}.items():
        picture[NameObject("/" + key)] = NumberObject(value)
    page[NameObject("/Resources")] = pypdf.generic.DictionaryObject(
        {
            NameObject("/XObject"): pypdf.generic.DictionaryObject(
                {NameObject("/Scan"): writer._add_object(picture.flate_encode())}
            )
        }
    )
    content = DecodedStreamObject()
    # Pillow DPI can be rational. Printing it directly gives e.g. "85113/25",
    # a number followed by a PDF name. That keeps the pixels but hides the image.
    wide, high = w * scale, h * scale
    if not legacy:
        wide, high = f"{float(wide):.6f}", f"{float(high):.6f}"
    content.set_data(f"q {wide} 0 0 {high} 0 0 cm /Scan Do Q".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(content)
    pdf = write_pdf(writer)
    decoded = pypdf.PdfReader(io.BytesIO(pdf)).pages[0]["/Resources"]["/XObject"]["/Scan"]
    require(decoded.get_data() == pixels, "Raster changed")
    if not legacy:
        import pypdfium2 as pdfium

        with pdfium.PdfDocument(pdf) as doc:
            sheet = doc[0]
            image = next(sheet.get_objects())
            bounds = image.get_bounds()
            require(
                all(abs(a - b) < 0.01 for a, b in zip(bounds, sheet.get_bbox(), strict=True)),
                "Scan does not cover the visible page",
            )
    return pdf


def variants(spec, originals, *, legacy=False):
    for key, data in originals.items():
        info = spec["files"][key]
        yield key, data, "original"
        if info["kind"] == "tiff":
            yield key + "@pdf", tiff_pdf(data, legacy=legacy), "wrapped"
        if info.get("pages"):
            reader = pypdf.PdfReader(io.BytesIO(data))
            for number in info["pages"]:
                writer = pypdf.PdfWriter()
                writer.add_page(reader.pages[number - 1])
                yield f"{key}@{number}", write_pdf(writer), "page"


def roles(name, spec):
    """Change exactly one role in a known fictional pack. Never claim these are owner returns."""
    kind = spec["files"][name.split("@")[0]]["kind"]
    if kind == "inspection" or name in ("dene@10", "dene@44"):
        return ("inspection",)
    if kind in ("correspondence", "model", "operations", "proposal"):
        return ("test_certificate",)
    return ("issued", "returned")


def score(result, truth):
    # No credit for an ambiguous value, a guessed blank or an unsupported status.
    findings = {}
    for label, expected in truth.items():
        if label == "suitability":  # Context only. A5/S3 are not Groundwork document types.
            continue
        field = result.get("fields", {}).get(label, {})
        value = field.get("value") if field.get("state") == "candidate" else None
        if expected is None:
            findings[label] = "blank" if value is None else "spurious"
        elif value is None:
            findings[label] = "unresolved"
        else:
            findings[label] = "correct" if value == expected else "wrong"
    return findings


def encode(data):
    return base64.b64encode(data).decode("ascii")


def summarize(spec, rows):
    result = {}
    for group in ("original", "page", "wrapped"):
        result[group] = dict(Counter(x["status"] for x in rows.values() if x["source"] == group))
    for group in ("as-built", "comparison"):
        keys = [
            k
            for k, t in spec["targets"].items()
            if (t.get("document_type") == "as-built") == (group == "as-built")
        ]
        result[group] = {"sheets": len(keys)}
        for label in ("drawing_id", "revision", "document_type", "width"):
            outcomes = Counter(
                rows[key]["score"][label] for key in keys if label in rows[key]["score"]
            )
            if outcomes:
                result[group][label] = dict(outcomes)
    result["substitutions"] = dict(Counter(role for r in rows.values() for role in r["queries"]))
    return result


async def measure(spec, originals, *, legacy=False):
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    rows = {}
    pack = example("highways", "revised")
    async with Client(server, read_timeout_seconds=90) as client:

        async def invoke(tool, params):
            reply = await client.call_tool(tool, params)
            result = reply.structured_content
            require(
                result and result.get("status") in {"ok", "partial", "error"},
                "Missing structured result",
            )
            return result

        control = await invoke("asset_assurance", pack)
        require(
            control["decision"] == "owner_review"
            and not control["queries"]
            and control["technical_acceptance"] is None
            and control["register_updated"] is False
            and any(c["proposed_edit"] for c in control["comparisons"]),
            "Bad fictional control",
        )
        # A real drawing on its own supplies neither a work order nor a pre-work register.
        missing = await invoke(
            "asset_assurance", {"documents": {"issued": encode(originals["a303"])}}
        )
        require(
            missing["status"] == "error"
            and missing["error"]["code"] == "invalid_assurance_input"
            and "work order" in missing["error"]["message"]
            and "decision" not in missing,
            "Uncontrolled review",
        )
        for name, data, source in variants(spec, originals, legacy=legacy):
            encoded = encode(data)
            r = await invoke("extract_asset_drawing", {"pdf_base64": encoded})
            if r["status"] == "error":
                require(
                    len(data) > MAX_PDF and "3 MiB" in r["error"]["message"],
                    f"Unexpected rejection for {name}",
                )
                issues = ["size_limit"]
            else:
                require(r["sha256"] == digest(data), f"Input changed for {name}")
                issues = sorted(set(v["problem"] for v in r["problems"]))
            fields = r.get("fields", {})
            row = {
                "source": source,
                "bytes": len(data),
                "sha256": digest(data),
                "status": r["status"],
                "issues": issues,
                "field_states": {k: v["state"] for k, v in fields.items()},
                "score": score(r, spec["targets"].get(name, {})),
                "queries": {},
            }
            # Retain only known headings for diagnosis. Avoid arbitrary PDF content in receipts.
            row["headings"] = {
                key: v["value"] for key, v in fields.items() if v["value"] in {"SCALE", "STATUS"}
            }
            if len(data) <= MAX_PDF and data.startswith(b"%PDF-"):
                for role in roles(name, spec):
                    args = {**pack, "documents": {**pack["documents"], role: encoded}}
                    check = await invoke("asset_assurance", args)
                    require(
                        check.get("decision") == "resolve_queries"
                        and check["queries"]
                        and check["technical_acceptance"] is None
                        and check["register_updated"] is False
                        and all(c["proposed_edit"] is None for c in check["comparisons"])
                        and check["documents"][role]["sha256"] == row["sha256"],
                        f"Unexpected review for {name} as {role}",
                    )
                    row["queries"][role] = [q["code"] for q in check["queries"]]
            rows[name] = row
            print(f"{name:<27} {row['status']:<9} {','.join(issues)}", flush=True)
    return {
        "transport": "stdio",
        "parser": pypdf.__version__,
        "missing_owner_data": missing["error"]["code"],
        "fictional_control": control["decision"],
        "summary": summarize(spec, rows),
        "rows": rows,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, default=ROOT / "data/raw/highways-20261223")
    p.add_argument(
        "--fetch", action="store_true", help="Download missing sources from the named public hosts"
    )
    p.add_argument(
        "--legacy-wrappers",
        action="store_true",
        help="Replay the historical, non-rendering TIFF wrappers for comparison only",
    )
    p.add_argument("--out", type=Path, help="Save a new diagnostic receipt")
    p.add_argument("--check", type=Path, help="Compare with a previous local receipt")
    args = p.parse_args()
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    spec = json.loads(SAMPLE.read_bytes())
    report = asyncio.run(
        measure(spec, inputs(spec, args.cache, args.fetch), legacy=args.legacy_wrappers)
    )
    print(json.dumps(report["summary"], indent=2))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, indent=2, sort_keys=True)
            f.write("\n")
    if args.check:
        require(
            report == json.loads(args.check.read_bytes()),
            "Receipt differs. Inspect changes before relying on results.",
        )
        print("Matches the previous receipt.")


if __name__ == "__main__":
    main()
