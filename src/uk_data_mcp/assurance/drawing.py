"""Extract explicit labels and review-only title metadata. Never infer dimensions."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import subprocess
import sys
import threading
from datetime import date
from decimal import Decimal

from .title_block import drawing_number, heading

MAX_PDF = 3 * 1024**2
MAX_TOTAL = 9 * 1024**2
MAX_REQUEST = 13 * 1024**2
MAX_DOCUMENTS = 6
MAX_FIELDS = 120
MAX_CALLOUTS = 40
MAX_WORKERS = threading.BoundedSemaphore(2)
FIELD_NAMES = {
    "asset_id": (
        "asset id",
        "asset ref",
        "asset tag",
        "asset no",
        "asset number",
        "asset reference",
    ),
    "drawing_id": ("drawing number", "drawing no", "drawing id", "dwg no", "dwg id", "drawing ref"),
    "revision": ("drawing revision", "revision", "rev", "based on revision", "rev no"),
    "document_type": ("document type", "record type", "evidence type"),
    "reference": ("reference", "record id", "certificate no", "certificate id", "survey id"),
    "submission_id": ("submission id", "submission ref", "return id"),
    "work_order": ("work order", "work order id", "work order no"),
    "record_date": (
        "date",
        "record date",
        "survey date",
        "inspection date",
        "issue date",
        "certificate date",
    ),
    "basis": ("measurement basis", "chainage basis", "basis"),
    "signed": ("signed", "signature status"),
    "source_ref": ("source ref", "survey ref", "measurement source", "survey reference"),
    "change_ref": ("change ref", "change reference", "change approval"),
}
MEASURES = {
    "width": ("overall width", "width"),
    "length": ("overall length", "length"),
    "height": ("overall height", "height"),
    "depth": ("overall depth", "depth"),
    "thickness": ("thickness",),
    "diameter": ("diameter",),
    "chainage_start": ("start chainage", "chainage start", "from chainage"),
    "chainage_end": ("end chainage", "chainage end", "to chainage"),
}
NAMES = {alias: key for key, aliases in (FIELD_NAMES | MEASURES).items() for alias in aliases}
_LABEL = re.compile(
    r"^("
    + "|".join(map(re.escape, sorted(NAMES, key=len, reverse=True)))
    + r")\.?(?:\s*([:=])\s*|\s+)(.*)$",
    re.IGNORECASE | re.ASCII,
)
_NUMBER = re.compile(
    r"(?P<num>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,6})?)\s*(?P<unit>mm|cm|m|km)", re.I | re.ASCII
)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,79}")
PLACEHOLDERS = {"na", "n/a", "none", "unknown", "unspecified", "tbc", "tbd", "null", "missing"}
FACTORS = {"mm": 1, "cm": 10, "m": 1000, "km": 1_000_000}
REVIEW_NOTE = (
    "Check all candidates against the original. Title-block and OCR readings require manual "
    "verification. No drawing scaling, signature authentication or physical acceptance."
)


def identifier(value):
    return isinstance(value, str) and _ID.fullmatch(value) and value.casefold() not in PLACEHOLDERS


def drawing_identifier(value):
    """Also accept bracketed drawing suffixes and spaces inside a divided identifier."""
    if identifier(value):
        return not heading(value)
    return (
        isinstance(value, str)
        and len(value) <= 80
        and re.fullmatch(r"[A-Za-z0-9_./-]+ [A-Za-z0-9_./-]+|\S+\([A-Z0-9]{1,3}\)", value)
        is not None
        and drawing_number(value.replace(" ", "_"))
        and (
            " " not in value
            or value.count("-") >= 3
            or re.fullmatch("[A-Z]{2,4} [0-9]{3,6}", value) is not None
        )
    )


def iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Use a calendar date in YYYY-MM-DD format.")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Use a valid calendar date.") from None


def measurement(value: str, field: str) -> Decimal:
    """Convert a single explicitly labelled metric dimension to exact decimal millimetres."""
    match = _NUMBER.fullmatch(value.strip()) if isinstance(value, str) and len(value) < 60 else None
    if not match:
        raise ValueError("Use a single value with an explicit metric unit (mm, cm, m or km).")
    result = Decimal(match["num"].replace(",", "")) * FACTORS[match["unit"].lower()]
    if result > 1_000_000_000 or (result == 0 and field != "chainage_start"):
        raise ValueError("Measurement is outside the supported range.")
    return result


def mm(value: Decimal) -> str:
    return format(value.normalize(), "f")


def safe_line(value: str) -> bool:
    return bool(
        value and len(value) <= 160 and value.isprintable() and value.casefold() not in PLACEHOLDERS
    )


def _normalise(key: str, value: str) -> str:
    if key in MEASURES:
        return mm(measurement(value, key))
    if key == "record_date":
        return iso_date(value).isoformat()
    if not safe_line(value):
        raise ValueError
    if key == "document_type":
        return {"as built": "as-built", "as–built": "as-built", "as‑built": "as-built"}.get(
            value.casefold(), value.casefold()
        )
    if key in {"basis", "signed"}:
        return value.casefold()
    if key == "drawing_id":
        if not drawing_identifier(value):
            raise ValueError
        return value
    if not identifier(value) or (key == "revision" and heading(value)):
        raise ValueError
    return value


# Consume the entire REVISION header, even when its value is missing. Otherwise
# the optional suffix can backtrack and turn the end of the header into a code.
_TITLE = re.compile(
    r"(?P<drawing>[a-z0-9][\w.-]{0,79})\s*[/|]\s*rev(?:ision)?+\.?\s*(?P<rev>[\w.-]+)"
    r"(?:\s*[/|]\s*(?:sheet|sht)\s*[\w.-]+)?",
    re.I | re.ASCII,
)
_PLAN = re.compile(
    r"([a-z0-9][\w.-]{0,79})\s*[/|]\s*(?:plan view|section view)\b.*", re.I | re.ASCII
)
_PLAIN = re.compile(r"([\d.,]{1,23}\s*(?:mm|cm|km|m))(?:\s+overall)?", re.ASCII | re.I)
_SPLIT = re.compile(
    r"(?:\s*\|\s*|;\s*| {2,}|\t+)(?=(?:"
    + "|".join(map(re.escape, sorted(NAMES, key=len, reverse=True)))
    + r")\.?\s*[:=])",
    re.I | re.ASCII,
)


def _lines(content, spatial=False):
    """Preserve page-relative text line numbers even for split label/value cells."""
    lines = content.splitlines()
    for i, raw in enumerate(lines, start=1):
        if len(raw) > 1024:
            yield i, "problem", "long_extracted_line", None
            continue
        for part in _SPLIT.split(raw.strip()):
            line = " ".join(part.split())
            if not line:
                continue
            # A label may be a separate text object just above its value.
            label = line.rstrip(":.=").strip().casefold()
            if label in NAMES:
                # PDF reading order often places another column after a bare title header.
                if (
                    spatial
                    and NAMES[label] in {"drawing_id", "revision"}
                    and not line.endswith((":", "="))
                ):
                    continue
                other = " ".join(lines[i].split()) if i < len(lines) else ""
                # An adjacent heading or a second column cannot supply a missing value.
                if (
                    not other
                    or len(other) > 160
                    or other.rstrip(":.=").strip().casefold() in NAMES
                    or _LABEL.match(other)
                    or _SPLIT.search(other)
                    or _TITLE.fullmatch(other)
                ):
                    yield i, NAMES[label], line, ""
                    continue
                line = label + ": " + other
            if title := _TITLE.fullmatch(line):
                yield i, "drawing_id", "Drawing no.", title["drawing"]
                yield i, "revision", "Rev", title["rev"]
                continue
            if plan := _PLAN.fullmatch(line):
                # A view ID may differ from an asset tag. Keep it out of automatic matching.
                yield i, "callout", "Plan reference", plan[1]
                continue
            if plain := _PLAIN.fullmatch(line):
                yield i, "callout", "Unassigned dimension", plain[1]
                continue
            match = _LABEL.match(line)
            if not match:
                continue
            key = NAMES[match[1].lower()]
            value = match[3].strip()
            # Distinguish unpunctuated labels from sentences such as "Revision identifies...".
            if not match[2]:
                if spatial and key in {"drawing_id", "revision"} and heading(value):
                    # Two adjacent headers flattened into one line have no field value.
                    continue
                if key in MEASURES:
                    if not re.match(r"[+\-0-9.]", value):
                        continue
                elif key == "signed":
                    if value.casefold() not in {"yes", "no"}:
                        continue
                elif key in {"basis", "document_type"} or not _ID.fullmatch(value):
                    continue
            yield i, key, match[1], value


def _extract(document: dict, source: str, digest: str, parser: str) -> dict:
    occurrences = {}
    issues = []
    callouts = []
    pages = document.get("pages", [])
    if document.get("problem"):
        issues.append({"problem": document["problem"], "page": None})
    regions = document.get("regions") or []
    engines = set()
    count = 0
    for page, content in enumerate(pages, start=1):
        info = regions[page - 1] if regions else {}
        for problem in info.get("issues", []):
            issues.append({"problem": problem, "page": page})
        if info.get("ocr"):
            engines.add(info["ocr"])
        hits = info.get("hits", [])
        for hit in hits:
            count += 1
            if count > MAX_FIELDS:
                issues.append({"problem": "too_many_labels", "page": page})
                break
            key, value = hit["key"], hit["value"]
            if key not in {"drawing_id", "revision", "document_type"}:
                raise ValueError("Only title metadata can be read from a region.")
            try:
                normalised = _normalise(key, value)
            except ValueError:
                normalised = None
            occurrence = {k: v for k, v in hit.items() if k not in {"key", "value"}}
            occurrence.update(
                page=page,
                line=None,
                raw=occurrence.pop("source_text", value),
                normalised=normalised,
            )
            occurrences.setdefault(key, []).append(occurrence)
        if count > MAX_FIELDS:
            break
        if content is None or not content.strip():
            issues.append(
                {"problem": "page_unreadable" if content is None else "no_text", "page": page}
            )
            continue
        for number, key, label, value in _lines(content, spatial=bool(hits)):
            if key == "problem":
                if not any(v["problem"] == label for v in issues):
                    issues.append({"problem": label, "page": page})
                continue
            if key == "callout":
                if len(callouts) < MAX_CALLOUTS:
                    callouts.append({"page": page, "line": number, "label": label, "raw": value})
                elif not any(v["problem"] == "callout_limit" for v in issues):
                    issues.append({"problem": "callout_limit", "page": page})
                continue
            count += 1
            if count > MAX_FIELDS:
                issues.append({"problem": "too_many_labels", "page": page})
                break
            try:
                normalised = _normalise(key, value)
            except ValueError:
                normalised = None
            occurrences.setdefault(key, []).append(
                {
                    "page": page,
                    "line": number,
                    "label": label,
                    "raw": value[:160] if value.isprintable() else "[unreadable]",
                    "normalised": normalised,
                }
            )
        if count > MAX_FIELDS:
            break
    fields = {}
    for key, hits in occurrences.items():
        distinct = {hit["normalised"] for hit in hits}
        state = "invalid" if None in distinct else "ambiguous" if len(distinct) > 1 else "candidate"
        # Never choose between conflicting labels or accept a subset of pages as complete.
        fields[key] = {
            "state": state,
            "value": hits[0]["normalised"] if state == "candidate" else None,
            "unit": "mm" if key in MEASURES else None,
            "occurrences": hits,
            "review_required": bool(issues) or state != "candidate",
        }
    if pages and not fields:
        issues.append({"problem": "no_supported_labels", "page": None})
    return {
        "source": source,
        "sha256": digest,
        "page_count": len(pages) if pages else None,
        "format": document.get("format", "PDF"),
        "parser": " / ".join([document.get("parser", parser), *sorted(engines)]),
        "problems": issues,
        "fields": fields,
        "callouts": callouts,
        "status": "partial"
        if issues or any(v["state"] != "candidate" for v in fields.values())
        else "ok",
    }


def extract_documents(documents: dict[str, str], *, include_previews: bool = False) -> dict:
    if not 1 <= len(documents) <= MAX_DOCUMENTS:
        raise ValueError("Supply one to six PDF or single-page TIFF documents.")
    hashes = {}
    total = 0
    for name, data in documents.items():
        if not isinstance(data, str) or not 0 < len(data) <= 4 * MAX_PDF // 3:
            raise ValueError(f"{name} must be PDF or TIFF bytes as base64, up to 3 MiB.")
        try:
            raw = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError(f"Invalid base64 for {name}.") from None
        total += len(raw)
        if total > MAX_TOTAL:
            raise ValueError("The document bundle exceeds 9 MiB.")
        hashes[name] = hashlib.sha256(raw).hexdigest()
    if not MAX_WORKERS.acquire(blocking=False):
        raise ValueError("Two extraction jobs are active. Retry after one finishes.")
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-m", "uk_data_mcp.assurance._pdf_worker"],
            input=json.dumps({"files": list(documents.values()), "show": include_previews}).encode(
                "ascii"
            ),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=25,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        decoded = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError(
            "Document extraction stopped. Check the documents and try a smaller pack."
        ) from None
    finally:
        MAX_WORKERS.release()
    return {
        name: _extract(doc, name, hashes[name], decoded["parser"])
        for name, doc in zip(documents, decoded["documents"], strict=True)
    }
