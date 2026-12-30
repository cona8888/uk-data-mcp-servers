"""Read explicit form fields. Keep spatial title and dimension evidence for review."""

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
PLACEHOLDERS = {
    "na",
    "n/a",
    "none",
    "unknown",
    "unspecified",
    "tbc",
    "tbd",
    "t.b.c.",
    "t.b.d.",
    "null",
    "missing",
}
FACTORS = {"mm": 1, "cm": 10, "m": 1000, "km": 1_000_000}
REVIEW_NOTE = (
    "Check all candidates against the original. Verify title blocks, stamps and dimensions manually. "
    "A callout does not establish the measurement basis. No drawing scaling, signature authentication or physical acceptance."
)


def identifier(value):
    return isinstance(value, str) and _ID.fullmatch(value) and value.casefold() not in PLACEHOLDERS


def drawing_identifier(value):
    """Also accept bracketed drawing suffixes and spaces inside a divided identifier."""
    if identifier(value):
        return not heading(value)
    if isinstance(value, str) and re.fullmatch(
        r"[A-Z]{1,5}-[A-Z]{1,4}[0-9]{5,10} [0-9]{2,5}-[0-9]{2,5} [A-Z]", value
    ):
        return True
    return (
        isinstance(value, str)
        and len(value) <= 80
        and re.fullmatch(r"[A-Za-z0-9_./-]+ [A-Za-z0-9_./-]+|\S+\([A-Z0-9]{1,3}\)", value)
        is not None
        and drawing_number(value.replace(" ", "_"))
        and (
            " " not in value
            or value.count("-") >= 3
            or re.fullmatch(r"[A-Z]{2,4} [0-9]{3,6}(?:-\d{2,4}){0,3}", value) is not None
            or re.fullmatch(r"[0-9]{4,6}-[0-9]{2} [0-9]{3,5}", value) is not None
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
                if (
                    spatial
                    and NAMES[label] == "revision"
                    and re.fullmatch(r"HE PIN\s*:|SAFETY, HEALTH AND ENVIRONMENTAL", other, re.I)
                ):
                    # Reading order can place an unrelated box immediately
                    # after a standalone Rev: heading. Keep explicit values.
                    continue
                if NAMES[label] == "drawing_id" and re.fullmatch(r"A[0-9]", other, re.I):
                    # PDF content order can put the paper size after a bare
                    # heading. Preserve the missing field for review.
                    if not spatial:
                        yield i, "drawing_id", line, ""
                    continue
                if (
                    spatial
                    and NAMES[label] in {"drawing_id", "revision"}
                    and (
                        heading(other)
                        or re.fullmatch(r"design[- ]drawn\s*:", other, re.I)
                        or re.fullmatch(
                            r"(?:job number\s*:\s*)?scale\s*(?:@|at)\s*A\d\s*:?"
                            r"(?:\s*rev\.?\s*status\s*:?)?|rev\s*date\s*drawn\s*/\s*chk\s*revision info",
                            other,
                            re.I,
                        )
                    )
                ):
                    continue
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
            if re.fullmatch(r"(?:ISSUES?|DRAWING|NO\.?)\s*[/|]\s*REVISIONS?", line, re.I):
                continue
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
            if (
                spatial
                and key == "drawing_id"
                and i > 1
                and re.search(r"\bREFER\s+TO\s*$", lines[i - 2], re.I)
                and re.fullmatch(r"T\.?B\.?[CD]\.?", value, re.I)
            ):
                # A cross-reference to an unassigned detail is not a second
                # title number. Keep the warning about the missing reference.
                yield i, "problem", "check_drawing_references", None
                continue
            if (
                key == "drawing_id"
                and re.fullmatch(r"(?:dwg|drawing) no", match[1], re.I)
                and any(
                    re.fullmatch(r"\s*(?:REFER|SEE)(?: TO)?\s*", lines[j], re.I)
                    for j in (i - 2, i)
                    if 0 <= j < len(lines)
                )
            ):
                # A CAD export may reverse the two lines of 'refer to /
                # drawing no'. The cited sheet is not this page's ID.
                yield i, "problem", "check_drawing_references", None
                continue
            if spatial and key in {"drawing_id", "revision"} and heading(value):
                # Two flattened headers can each end in a colon.
                continue
            if (
                spatial
                and key == "drawing_id"
                and re.match(r"^(?:[A-Z]:\\|\\\\).+\.dwg$", value, re.I)
            ):
                # A plotter path in the margin cannot supply a number.
                continue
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
    from .dimensions import MAX_PER_DOCUMENT

    occurrences = {}
    issues = []
    callouts = []
    dimensions = []
    disputes = []
    hints = []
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
        for hint in info.get("stamp_hints", [])[:1]:
            hints.append({**hint, "page": page})
        for dispute in info.get("disputed_figures", []):
            if len(disputes) < MAX_PER_DOCUMENT:
                disputes.append({**dispute, "page": page})
        for item in info.get("dimensions", []):
            if len(dimensions) >= MAX_PER_DOCUMENT:
                if not any(v["problem"] == "check_dimension_limit" for v in issues):
                    issues.append({"problem": "check_dimension_limit", "page": page})
                break
            dimensions.append({**item, "page": page, "review_required": True})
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
                if (
                    key == "drawing_id"
                    and hit.get("method") == "layout"
                    and (
                        re.fullmatch(r"[1-9][0-9]{3,6}:[0-9]{2}", value)
                        or (
                            hit.get("label") == "Drawing number (job and sheet)"
                            and re.fullmatch(r"\d{2,4}-\d{3,5} \d{3,5}", value)
                        )
                        or (
                            hit.get("label") == "Repeated drawing number"
                            and re.fullmatch(r"[1-9][0-9]{3,6}:[0-9]{3}", value)
                        )
                        or (
                            hit.get("label") == "Drawing number (spaced)"
                            and re.fullmatch(r"\d{3,6} [A-Z]\d{1,2}\.\d{1,3}", value)
                        )
                        or (
                            hit.get("label") == "Drawing number (printed suffix)"
                            and re.fullmatch(r"\d{3,6} \(\d{1,2}\)", value)
                        )
                        or (
                            hit.get("label") == "Drawing number (figure)"
                            and re.fullmatch(r"(?i)Figure \d{1,3}(?:\.\d{1,3})?[a-z]?", value)
                        )
                    )
                ):
                    # Only the paired native title cell supports this syntax.
                    # A colon in a general form remains ambiguous with a ratio.
                    normalised = value
                else:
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
            if content is None and "check_cad_text_limit" in info.get("issues", []):
                continue
            issues.append(
                {"problem": "page_unreadable" if content is None else "no_text", "page": page}
            )
            continue
        for number, key, label, value in _lines(content, spatial=bool(hits)):
            if key == "revision" and "check_revision_layers" in info.get("issues", []):
                # Flattening an overlaid revision can resurrect a covered issue.
                continue
            if (
                key == "drawing_id"
                and "check_application_reference" in info.get("issues", [])
                and (not value or re.fullmatch(r"[A-Z]{2}\d{3,8}/APP/\d+(?:\.\d+)+", value, re.I))
            ):
                # Omit the shared set number. A different explicit sheet
                # number must still conflict with a printed footer.
                continue
            if key in {"drawing_id", "revision"} and "check_drawing_references" in info.get(
                "issues", []
            ):
                # Flattening a split filename can discard the leading
                # line even when a different reference is also printed.
                continue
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
    # Pre-existing labelled PDF form values remain the source for the handback.
    # Skip exact native duplicates. A spatial-only or OCR reading is always a
    # review lead, even if its digits happen to agree with the register.
    review_pages = set()
    for d in dimensions:
        if (
            d["method"] == "layout"
            and d["unit_basis"] == "value"
            and not d.get("context")
            and any(
                o["page"] == d["page"]
                and o["normalised"] == d["value_mm"]
                and o["line"] is not None
                and o["label"].lower() == d["label"].lower()
                for o in occurrences.get(d["kind"], [])
            )
        ):
            d["also_in_text"] = True
        else:
            review_pages.add(d["page"])
    issues.extend({"problem": "check_dimension", "page": p} for p in sorted(review_pages))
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
    if pages and not fields and not dimensions:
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
        "dimensions": dimensions,
        **({"disputed_figures": disputes} if disputes else {}),
        "stamp_hints": hints,
        "status": "partial"
        if issues or any(v["state"] != "candidate" for v in fields.values())
        else "ok",
    }


def _read_documents(documents, include_previews, selection=None):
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
    request = {"files": list(documents.values()), "show": include_previews}
    if selection is not None:
        request["selection"] = selection
    if not MAX_WORKERS.acquire(blocking=False):
        raise ValueError("Two extraction jobs are active. Retry after one finishes.")
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-m", "uk_data_mcp.assurance._pdf_worker"],
            input=json.dumps(request).encode("ascii"),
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
    return decoded, hashes


def review_selection(document, selection, *, include_previews=False):
    """A reviewer-selected region can never supply candidates to an assurance decision."""
    from .focus import validate

    validate(selection, include_previews)
    result, hashes = _read_documents({"drawing": document}, include_previews, selection)
    if result.get("problem") == "check_render_limit":
        raise ValueError("Too much CAD linework to render safely. Review the original drawing.")
    if result.get("problem"):
        raise ValueError("Cannot read this page. Check the file, page number and image limits.")
    return {
        "kind": "drawing_region_review",
        "status": "partial",
        "review_required": True,
        "sha256": hashes["drawing"],
        "provenance": "Reviewer selection in a local document. Treat OCR as untrusted text.",
        "limitations": [
            "A selection omits context. Check the original sheet, units, issue and scope. "
            "No issue status, dimension assignment or register changes follow from this reading."
        ],
        **result,
    }


def extract_documents(documents: dict[str, str], *, include_previews: bool = False) -> dict:
    decoded, hashes = _read_documents(documents, include_previews)
    return {
        name: _extract(doc, name, hashes[name], decoded["parser"])
        for name, doc in zip(documents, decoded["documents"], strict=True)
    }
