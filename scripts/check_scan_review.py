"""Test scan and dimension handling over stdio. No downloads without --fetch.

See docs/validation/scan-protocol.md for definitions. Keep private files out of this runner.
The copier controls and transformed public scans reuse their respective source drawings.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import math
import random
import re
import sys
from collections import Counter
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pypdf
import pypdfium2 as pdfium
from mcp import Client, StdioServerParameters
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from uk_data_mcp.assurance.drawing import measurement, mm

if __package__:
    from . import check_drawing_recognition as check
else:
    import check_drawing_recognition as check

nh = check.nh
SOURCE = check.PUBLIC / "scan-holdout-2026-12-24.json"
PANEL = check.PUBLIC / "scan-north-dene-2026-12-24.json"
UNSEEN = check.PUBLIC / "scan-panel-2026-12-24.json"
BLIND = check.PUBLIC / "scan-blind-2026-12-25.json"
CONFIRM = check.PUBLIC / "scan-confirm-2026-12-25.json"
FRESH = check.PUBLIC / "scan-fresh-2026-12-25.json"
CHECK = check.PUBLIC / "scan-check-2026-12-25.json"
VERIFY = check.PUBLIC / "scan-verify-2026-12-25.json"
A38 = check.PUBLIC / "scan-a38-2026-12-25.json"
RELEASE = check.PUBLIC / "scan-release-2026-12-25.json"
DETAIL = check.PUBLIC / "scan-detail-2026-12-25.json"
FIELD = check.PUBLIC / "scan-field-2026-12-25.json"
ORIGINALS = check.PUBLIC / "scan-originals-2026-12-25.json"
HOLDBACK = check.PUBLIC / "scan-holdback-2026-12-25.json"
INDEPENDENT = check.PUBLIC / "scan-independent-2026-12-25.json"
SUPPLEMENT = check.PUBLIC / "scan-supplement-2026-12-26.json"
TRANSFER = check.PUBLIC / "scan-transfer-2026-12-26.json"
STAMPS = check.PUBLIC / "scan-stamps-2026-12-26.json"
STRUCTURES = check.PUBLIC / "scan-structures-2026-12-26.json"
HIGHWAYS = check.PUBLIC / "scan-highways-2026-12-26.json"
HOSTS = check.HOSTS | {
    "bishopsitchington-pc.gov.uk",
    "centralbeds.moderngov.co.uk",
    "docs.planning.org.uk",
    "llanharan-cc.gov.wales",
    "marine.gov.scot",
    "stalbans.moderngov.co.uk",
    "tameside.moderngov.co.uk",
    "westsussex.moderngov.co.uk",
    "www.nelincs.gov.uk",
    "www.nottinghamshire.gov.uk",
    "www.stoke.gov.uk",
    "api.threerivers.gov.uk",
    "consult.nottinghamshire.gov.uk",
    "eplanning.norfolk.gov.uk",
    "richmond.gov.uk",
    "wandsworth.gov.uk",
    "www.derby.gov.uk",
    "www.derbyshire.gov.uk",
    "www.lambeth.gov.uk",
    "www.richmond.gov.uk",
    "www.southlakeland.gov.uk",
    "www.staffordshire.gov.uk",
    "www.stalbans.gov.uk",
    "www.wandsworth.gov.uk",
    "applications.huntingdonshire.gov.uk",
    "www.westminster.gov.uk",
    "www.hillingdon.gov.uk",
    "www.dumfriesandgalloway.gov.uk",
    "eryri.gov.wales",
    "www.highland.gov.uk",
    "www.sheffield.gov.uk",
    "www.rugby.gov.uk",
    "laxtonparishcouncil.eastriding.gov.uk",
    "legacy.tendringdc.gov.uk",
    "www.be.milton-keynes.gov.uk",
    "www.suffolk.gov.uk",
    "www.inverclyde.gov.uk",
    "data.london.gov.uk",
    "www.slough.gov.uk",
    "www.bathnes.gov.uk",
    "www.darlington.gov.uk",
    "services.southwark.gov.uk",
    "docs.adur-worthing.gov.uk",
    "www.wolverhampton.gov.uk",
    "www1.arun.gov.uk",
    "www.warwickdc.gov.uk",
    "planning.welhat.gov.uk",
    "www.sandwell.gov.uk",
    "www.milton-keynes.gov.uk",
    "www.lincolnshire.gov.uk",
    "democracy.kent.gov.uk",
    "www.telford.gov.uk",
    "democracy.huntingdonshire.gov.uk",
    "www.kirklees.gov.uk",
    "www.north-herts.gov.uk",
    "www2.richmond.gov.uk",
    "www.hounslow.gov.uk",
    "consultation.stockport.gov.uk",
    "democracy.durham.gov.uk",
    "planning.redcar-cleveland.gov.uk",
    "planningregister.lancashire.gov.uk",
    "www.bingham-tc.gov.uk",
    "www.gov.scot",
    "www.mapledurwellupnately-pc.gov.uk",
    "www.transport.gov.scot",
    "www.wigan.gov.uk",
    "www.gloucestershire.gov.uk",
    "www.fareham.gov.uk",
    "www.gloucester.gov.uk",
    "maps.npt.gov.uk",
    "services.maidstone.gov.uk",
    "tro.tpt.gov.uk",
    "ww3.gloucestershire.gov.uk",
    "www.chelmsford.gov.uk",
    "webcast.ottawa.ca",
    "secure2.hamiltoncounty.in.gov",
    "www.sandiego.gov",
    "files.ceqanet.lci.ca.gov",
}
GROUPS = ("new", "dene", "stress", "controls")
COPIER = ("rim", "shadow", "streak", "dust")
RENDERS = ("mono", "faded", "degraded")
BLIND_SETS = ("blind", "blind_mono", "blind_faded", "blind_degraded")
CONFIRM_SETS = ("confirm", "confirm_mono", "confirm_faded", "confirm_degraded")
FRESH_SETS = ("fresh", "fresh_mono", "fresh_faded", "fresh_degraded")
CHECK_SETS = ("check", "check_mono", "check_faded", "check_degraded")
VERIFY_SETS = ("verify", "verify_mono", "verify_faded", "verify_degraded")
RELEASE_SETS = ("release", "release_mono", "release_faded", "release_degraded")
FIELD_SETS = ("field", "field_mono", "field_faded", "field_degraded")
HOLDBACK_SETS = ("holdback", "holdback_mono", "holdback_faded", "holdback_degraded")
SUPPLEMENT_SETS = ("supplement", *(f"supplement_{name}" for name in RENDERS))
TRANSFER_SETS = ("transfer", *(f"transfer_{name}" for name in RENDERS))
STAMP_SETS = ("stamps", *(f"stamps_{name}" for name in RENDERS))
STRUCTURE_SETS = ("structures", *(f"structures_{name}" for name in RENDERS))
HIGHWAY_SETS = ("highways", *(f"highways_{name}" for name in RENDERS))
PANELS = {
    BLIND_SETS: (BLIND, "highways-blind-20261225"),
    CONFIRM_SETS: (CONFIRM, "highways-confirm-20261225"),
    FRESH_SETS: (FRESH, "highways-fresh-20261225"),
    CHECK_SETS: (CHECK, "highways-check-20261225"),
    VERIFY_SETS: (VERIFY, "highways-verify-20261225"),
    RELEASE_SETS: (RELEASE, "highways-release-20261225"),
    FIELD_SETS: (FIELD, "highways-field-20261225"),
    HOLDBACK_SETS: (HOLDBACK, "highways-holdback-20261225"),
    ("a38",): (A38, "highways-blind-20261225"),
    ("detail",): (DETAIL, "highways-detail-20261225"),
    ("originals",): (ORIGINALS, "highways-originals-20261225"),
    ("independent",): (INDEPENDENT, "highways-independent-20261225"),
    SUPPLEMENT_SETS: (SUPPLEMENT, "highways-supplement-20261226"),
    TRANSFER_SETS: (TRANSFER, "highways-supplement-20261226"),
    STAMP_SETS: (STAMPS, "highways-supplement-20261226"),
    STRUCTURE_SETS: (STRUCTURES, "highways-structures-20261226"),
    ("unseen", *RENDERS): (UNSEEN, "highways-panel-20261224"),
}
PANEL_SOURCES = {name: source for cases, source in PANELS.items() for name in cases}
DIMENSIONS = (
    "width",
    "length",
    "depth",
    "height",
    "thickness",
    "diameter",
    "clearance",
    "span",
    "spacing",
    "radius",
    "bore",
    "cover",
)


def variant(data, stamp):
    writer = pypdf.PdfWriter(clone_from=io.BytesIO(data))
    page = writer.pages[0]
    stream = page.get_contents()
    original = stream.get_data()
    assert original.count(b"(AS BUILT)") == 1
    stream.set_data(original.replace(b"(AS BUILT)", stamp))
    page.replace_contents(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def make_scan(data):
    with pdfium.PdfDocument(data) as doc:
        return doc[0].render(scale=1.5, grayscale=True).to_pil().convert("L")


def variants():
    data = (nh.ROOT / "src/uk_data_mcp/assurance/samples/title-layout.pdf").read_bytes()
    base = make_scan(data)
    for k in ("plain", "pale", "skew", "fax", "uneven", "pale_skew", "low", "lower", "blur", "ccw"):
        im = base.copy()
        if k == "fax":
            im = im.resize((1320, 924)).convert("1", dither=Image.Dither.NONE).convert("L")
        if k in ("low", "lower"):
            w = 1040 if k == "low" else 800
            im = im.resize((w, 7 * w // 10))
        if k == "uneven":
            shade = (
                Image.linear_gradient("L")
                .resize(im.size)
                .rotate(180)
                .point(lambda p: 133 + round(p * 0.46))
            )
            im = Image.composite(shade, shade.point(lambda p: p - 42), im)
        if k == "blur":
            im = im.filter(ImageFilter.GaussianBlur(1.7))
        if k in ("skew", "pale_skew"):
            im = im.rotate(-1.65, Image.Resampling.BICUBIC, fillcolor=255)
        if k in ("pale", "pale_skew"):
            im = im.point(lambda v: 245 + round(v * 10 / 255))
        if k == "ccw":
            im = im.transpose(Image.Transpose.ROTATE_90)
        yield k, im, True
    for key, mark in {
        "empty": b"()",
        "draft": b"(DRAFT)",
        "negation": b"(NOT AS BUILT)",
        "superseded": b"(SUPERSEDED AS BUILT)",
        "instruction": b"(AS BUILT DRAWING REQUIRED)",
        "filename": b"(AS-BUILT.dwg)",
        "suffix": b"(AB)",
        "misspelt": b"(AS BULT)",
        "options": b"(PRELIMINARY) Tj 0 -23 Td (CONSTRUCTION) Tj 0 -23 Td (AS BUILT)",
        "status_date": b"(AS BUILT   24/10/2025)",
        "wrapped_no": b"(NOT) Tj 0 -22 Td (AS BUILT)",
        "clip_negation": b"() Tj 1 0 0 1 1520 290 Tm (NOT AS BUILT)",
    }.items():
        yield key, make_scan(variant(data, mark)), False


def copier_sample(case):
    """Faded practice scans with a dark frame, shadows, streaks or scattered dirt."""
    nh.require(case in COPIER, "Unknown copier effect")
    path = nh.ROOT / "src/uk_data_mcp/assurance/samples/title-scan.pdf"
    with pdfium.PdfDocument(path) as doc:
        page = doc[0]
        with closing(
            page.render(
                scale=4350 / max(page.get_size()),
                grayscale=True,
                may_draw_forms=False,
                draw_annots=True,
            )
        ) as bmp:
            im = bmp.to_pil().resize((3400, 2380))
    levels = 8 if case == "rim" else 9
    tilt = -1.35 if case == "dust" else 1.35
    im = im.filter(ImageFilter.GaussianBlur(0.55)).rotate(
        -tilt, Image.Resampling.BICUBIC, fillcolor=255, expand=True
    )
    im = im.point([255 - levels + round(i * levels / 255) for i in range(256)])
    if case != "rim":
        shade = (
            Image.linear_gradient("L").resize((120, 90)).rotate(15, fillcolor=10).resize(im.size)
        )
        im = ImageChops.subtract(im, shade.point(lambda v: round(v * 17 / 255)))
    draw = ImageDraw.Draw(im)
    if case != "dust":
        draw.rectangle((0, 0, im.width - 1, im.height - 1), outline=28, width=12)
    if case == "streak":
        draw.rectangle((33, 0, 45, im.height - 1), fill=5)
        draw.line((im.width * 0.3, 0, im.width * 0.31, im.height), fill=142, width=5)
    if case == "dust":
        rng = random.Random(316)
        for _ in range(round(0.002 * im.width * im.height)):
            draw.point(
                (rng.randrange(im.width), rng.randrange(im.height)), fill=rng.randrange(10, 84)
            )
    return tiff(im), copier_targets(case, im.size)


def copier_targets(case, expanded=None):
    """Map the same two printed dimensions and the status cell for offline checks."""
    nh.require(case in COPIER, "Unknown copier effect")
    return rotated_targets(
        {
            "dimensions": practice_targets("plain"),
            "marks": [{"kind": "status", "centre": [829, 787]}],
        },
        (3400, 2380),
        expanded,
        angle=-1.35 if case == "dust" else 1.35,
    )


def tiff(im):
    buf = io.BytesIO()
    im.save(buf, format="TIFF", compression="tiff_deflate", dpi=(200, 200))
    data = buf.getvalue()
    # Some libtiff builds leave the optional byte between the final strip
    # and the aligned directory unspecified. Canonicalise only this padding
    # on our own generated, little-endian, single-frame fixture.
    nh.require(data[:4] == b"II*\0", "Expected a little-endian TIFF")
    offset = int.from_bytes(data[4:8], "little")
    with Image.open(buf) as original:
        end = original.tag_v2[273][-1] + original.tag_v2[279][-1]
        nh.require(offset - end in (0, 1), "Unexpected TIFF layout")
        nh.require(original.tobytes() == im.tobytes(), "Lossy test conversion")
    return data[:end] + bytes(offset - end) + data[offset:]


TILT = 1.5


def rotated_targets(ref, size, expanded=None, *, angle=TILT):
    """Move the printed reference points with a clockwise expanded scan.

    Reconstruct the expanded raster bounds when checking scores offline. Each
    edge rounds outwards by a whole pixel about the original page centre.
    """
    w, h = size
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    width = w + 2 * math.ceil((c * w + abs(s) * h - w) / 2)
    height = h + 2 * math.ceil((c * h + abs(s) * w - h) / 2)
    if expanded is not None:
        nh.require(expanded == (width, height), "Changed rotation bounds")

    def rotate(item):
        u, v = item["centre"]
        x, y = (u - 500) * w, (v - 500) * h
        return {
            **item,
            "centre": [
                round(500 + (c * x - s * y) / width),
                round(500 + (s * x + c * y) / height),
            ],
        }

    return {**ref, **{k: [rotate(p) for p in ref[k]] for k in ("marks", "dimensions")}}


def scanned_copy(data, ref, case):
    """Stress the same drawings with fixed, reproducible degradations.

    Keep the entire page and rotate the reference points with the ink.
    In all three cases the OCR input is an image with no PDF text layer.
    """
    with pdfium.PdfDocument(data) as doc:
        page = doc[0]
        bitmap = page.render(scale=4200 / max(page.get_size()), grayscale=True, draw_annots=True)
        try:
            image = bitmap.to_pil().convert("1", dither=Image.Dither.NONE).convert("L")
        finally:
            bitmap.close()
    nh.require(image.getextrema() == (0, 255), "Blank scan stress case")
    if case == "degraded":
        size = image.size
        image = image.filter(ImageFilter.GaussianBlur(0.65)).rotate(
            -TILT, resample=Image.Resampling.BILINEAR, expand=True, fillcolor=255
        )
        ref = rotated_targets(ref, size, image.size)
        # Quantise after softening to keep lossless TIFFs within the usual input cap.
        image = image.point(lambda p: 230 + 5 * round(p / 51))
    elif case == "faded":
        image = image.point(lambda p: 245 if p == 0 else 255)
    else:
        nh.require(case == "mono", "Unknown render")
    data = tiff(image)
    nh.require(len(data) <= nh.MAX_PDF, "Scan copy exceeded the input limit")
    return data, ref


def continuation(cache, fetch, case="a38"):
    """Recheck multi-page sources and use an explicitly marked, full-page
    one-bit copy only when the pinned extract exceeds the input limit.
    """
    manifest, folder = PANEL_SOURCES[case]
    spec = json.loads(manifest.read_bytes())
    for name, raw in nh.iter_inputs(
        spec, cache / folder, fetch, hosts=HOSTS, max_bytes=48 * 1024**2
    ):
        info = spec["files"][name]
        with pypdf.PdfReader(io.BytesIO(raw)) as reader:
            nh.require(len(reader.pages) == info["total"], f"Page count changed for {name}")
            for page in info["pages"]:
                key = f"{name}@{page}"
                ref = spec["targets"][key]
                writer = pypdf.PdfWriter()
                writer.add_page(reader.pages[page - 1])
                data = nh.write_pdf(writer)
                del writer
                nh.require(len(data) == ref["page_bytes"], f"Changed extract for {key}")
                if len(data) > nh.MAX_PDF:
                    nh.require(ref["review_input"] == "mono", "Unexpected oversized sheet")
                    data, ref = scanned_copy(data, ref, "mono")
                else:
                    nh.require(ref["review_input"] == "pdf", "Expected original PDF extract")
                yield key, data, ref


def practice_targets(name):
    """Reference points on the practice sheet, in the coordinates shown to reviewers."""
    positions = []
    for kind, value, x, y in (("width", "1800", 183, 392), ("length", "24000", 426, 585)):
        if name == "ccw":
            x, y = y, 1000 - x
        if name in {"skew", "pale_skew"}:
            # The practice drawing is 10:7, rotated clockwise by 1.65 degrees.
            x, y = round(x - (y - 500) * 0.7 * 0.0288), round(y + (x - 500) * 0.0288 / 0.7)
        positions.append({"kind": kind, "value_mm": value, "centre": [x, y]})
    return positions


def samples(case, cache, fetch):
    if case in HIGHWAY_SETS:
        # Keep the raw TIFFs for the native reading. Use the lossless wrapper
        # for PDFium only when rendering a copy, just as in the owner test.
        spec = json.loads(HIGHWAYS.read_bytes())
        for key, data, original in check.sheets("national", cache, fetch):
            ref = spec["targets"][key]
            has_text = False
            if data.startswith(b"%PDF"):
                with pdfium.PdfDocument(data) as doc:
                    with closing(doc[0]) as page, closing(page.get_textpage()) as layer:
                        has_text = layer.count_chars() > 0
            nh.require(
                all(ref[f] == original[f] for f in ("drawing_id", "revision"))
                and has_text == ref["text_layer"]
                and original["as_built"] == (ref["as_built"] or key == "a34-665"),
                f"Drawing reference changed for {key}",
            )
            if case != "highways":
                if not data.startswith(b"%PDF"):
                    data = nh.tiff_pdf(data)
                data, ref = scanned_copy(data, ref, case.partition("_")[2])
            yield key, data, ref
        return
    if case == "copier":
        for name in COPIER:
            data, targets = copier_sample(name)
            yield (
                name,
                data,
                {"drawing_id": "BX-7216", "revision": "C03", "as_built": True, **targets},
            )
        return
    if case in ("a38", "detail"):
        yield from continuation(cache, fetch, case)
        return
    if case in PANEL_SOURCES:
        source = PANEL_SOURCES[case]
        render = case.split("_", 1)[-1]
        for key, data, ref in check.sheets(case, cache, fetch, source=source, hosts=HOSTS):
            if render in RENDERS:
                if ref.get("duplicate_of") or ref.get("non_drawing"):
                    continue
                data, ref = scanned_copy(data, ref, render)
            yield key, data, ref
        return
    if case == "new":
        yield from check.sheets(
            "new", cache, fetch, source=(SOURCE, "highways-more-20261224"), hosts=HOSTS
        )
        return
    if case == "dene":
        panel = json.loads(PANEL.read_bytes())
        for key, data, ref in check.sheets("national", cache, fetch):
            if key in panel:
                yield key, data, {**ref, "dimensions": panel[key]}
        return
    nh.require(case in {"stress", "controls"}, "Unknown scan group")
    for name, im, truth in variants():
        if truth != (case == "stress"):
            continue
        yield (
            name,
            tiff(im),
            {
                "drawing_id": "BX-7216",
                "revision": "C03",
                "as_built": truth,
                "dimensions": practice_targets(name),
            },
        )


def contains(box, centre):
    """Allow three thousandths for manual point selection and page rendering."""
    x, y, r, b = box
    u, v = centre
    return x - 3 <= u <= r + 3 and y - 3 <= v <= b + 3


def same_figure(d, ref):
    return d["kind"] == ref["kind"] and d["value_mm"] == ref["value_mm"]


def check_trace(item):
    nh.require(
        item["page"] == 1 and item["review_required"] and item["unit"] == "mm", "Unsafe dimension"
    )
    try:
        n = Decimal(item["value_mm"])
        nh.require(n.is_finite() and n > 0, "Invalid value")
    except InvalidOperation:
        raise ValueError("Invalid measurement") from None
    nh.require(
        item["method"] in {"layout", "ocr"}
        and item["unit_basis"]
        in {"value", "sheet_note", "table_heading", "label", "row_unit", "title_pair"},
        "Missing source",
    )
    x, y, r, b = item["bbox"]
    nh.require(0 <= x < r <= 1000 and 0 <= y < b <= 1000, "Invalid figure box")
    if item["unit_basis"] == "title_pair":
        note = item["unit_note"]
        pair = re.fullmatch(
            r"([1-9]\d?(?:\.\d{1,3})?)m [x×] ([1-9]\d?(?:\.\d{1,3})?)m", note["raw"], re.I
        )
        nh.require(
            pair
            and note["bbox"]
            and note["unit"] == "m"
            and item["printed_unit"] == "mm"
            and item["method"] == "layout"
            and item["kind"] in ("width", "length")
            and Decimal(pair[1 if item["kind"] == "length" else 2]) * 1000
            == n
            == Decimal(item["raw"]),
            "Mismatched title size",
        )
    if item["unit_basis"] in ("sheet_note", "table_heading", "row_unit"):
        note = item["unit_note"]
        nh.require(
            note["bbox"] and note["raw"] and note["unit"] == item["printed_unit"],
            "Missing unit note",
        )
    if item["kind"] == "unassigned":
        # A unit-bearing pair on a labelled inspection detail can be read
        # without identifying the feature or tracing an individual leader.
        # Require the visible label, explicit unit and number box instead.
        box = item.get("line_bbox")
        callout = box is None
        if callout and item["unit_basis"] == "value" and item["method"] == "ocr":
            nh.require(
                item.get("label") and item.get("context") and item.get("printed_unit") == "mm",
                "Missing reference line or callout context",
            )
            box = item.get("label_bbox")
        nh.require(box and len(box) == 4, "Missing reference line or callout label")
        left, top, right, bottom = box
        nh.require(
            all(type(n) is int for n in box)
            and 0 <= left <= right <= 1000
            and 0 <= top <= bottom <= 1000
            # A straight dimension line may round to zero thickness.
            # A text label still needs two positive extents.
            and (left < right or top < bottom)
            and (not callout or (left < right and top < bottom)),
            f"Invalid dimension evidence {box}",
        )
    elif not item.get("also_in_text"):
        nh.require(item.get("label_bbox"), "Missing label")
    return {k: item[k] for k in ("kind", "value_mm", "bbox", "method", "unit_basis")}


def value_candidates(doc):
    """A less strict secondary comparison accommodates the original text-only interface."""
    result = [(d["kind"], d["value_mm"]) for d in doc.get("dimensions", [])]
    for kind in DIMENSIONS:
        value = check.candidate(doc["fields"], kind)
        if value is not None:
            result.append((kind, value))
    for item in doc.get("callouts", []):
        if item.get("label") == "Unassigned dimension":
            try:
                result.append(("unassigned", mm(measurement(item["raw"], "unassigned"))))
            except ValueError:
                continue
    return result


def mark_evidence(doc, ref):
    """Keep page identification and locating an actual mark as distinct outcomes."""
    boxes = []
    if check.candidate(doc["fields"], "document_type") == "as-built":
        boxes = [
            o["bbox"]
            for o in doc["fields"]["document_type"]["occurrences"]
            if o.get("page") == 1 and o.get("bbox") and o.get("normalised") == "as-built"
        ]
    for x, y, r, b in boxes:
        nh.require(0 <= x < r <= 1000 and 0 <= y < b <= 1000, "Invalid mark box")
    found = sorted(
        {p["kind"] for p in ref["marks"] if any(contains(b, p["centre"]) for b in boxes)}
    )
    oval = [
        hint["bbox"]
        for hint in doc.get("stamp_hints", [])
        if hint.get("label", "").startswith("Possible oval stamp")
    ]
    history = [
        hint["bbox"]
        for hint in doc.get("stamp_hints", [])
        if hint.get("context") == "revision_history" and hint.get("review_required")
    ]
    return {
        "mark_boxes": boxes,
        "mark_matches": found,
        **(
            {
                "history_boxes": history,
                "history_matches": any(
                    p["kind"] == "revision" and contains(b, p["centre"])
                    for p in ref["marks"]
                    for b in history
                ),
            }
            if history
            else {}
        ),
        **(
            {
                "oval_boxes": oval,
                "oval_matches": any(
                    p["kind"] == "stamp" and contains(b, p["centre"])
                    for p in ref["marks"]
                    for b in oval
                ),
            }
            if oval
            else {}
        ),
        **(
            {
                "basis_boxes": [
                    o["record_note"]["bbox"]
                    for o in doc["fields"].get("document_type", {}).get("occurrences", [])
                    if o.get("record_note")
                ]
            }
            if "basis_target" in ref
            else {}
        ),
        "has_stamp": any(p["kind"] in ("stamp", "watermark") for p in ref["marks"]),
        "non_drawing": bool(ref.get("non_drawing")),
        "title_only": bool(ref.get("title_only")),
    }


def extras(doc, ref):
    nh.require("preview_png" not in json.dumps(doc), "Unrequested image")
    nh.require(
        not any(p["problem"] == "ocr_unavailable" for p in doc.get("problems", [])),
        "Missing OCR. Install the project with [ocr] and rerun the scan benchmark.",
    )
    readings = [check_trace(item) for item in doc.get("dimensions", [])]
    if readings:
        nh.require(
            doc["status"] == "partial" or all(d.get("also_in_text") for d in doc["dimensions"]),
            "Missing hold",
        )
    if ref.get("title_only"):
        nh.require(not ref["dimensions"], "Title-only case has dimension targets")
        readings = []
    free = set(range(len(readings)))
    vals = value_candidates(doc)
    targets = []
    for target in ref["dimensions"]:
        nearby = [i for i in sorted(free) if contains(readings[i]["bbox"], target["centre"])]
        matched = [i for i in nearby if same_figure(readings[i], target)]
        exact = (target["kind"], target["value_mm"])
        value = exact in vals
        if value:
            vals.remove(exact)
        if len(nearby) == len(matched) == 1:
            outcome = "correct"
        elif not nearby:
            outcome = "unresolved"
        else:
            outcome = "wrong" if not matched else "ambiguous"
        if len(nearby) == 1:
            free.remove(nearby[0])
        targets.append({"kind": target["kind"], "located": outcome, "value_only": value})
    return {
        **(mark_evidence(doc, ref) if "marks" in ref else {}),
        "duplicate": bool(ref.get("duplicate_of")),
        "targets": targets,
        "readings": readings,
        "off_panel": sorted(free),
        "hint_only": bool(doc.get("stamp_hints")),
        "form_width_mm": None if ref.get("title_only") else check.candidate(doc["fields"], "width"),
    }


def summary(group):
    rows = {k: v for k, v in group.items() if not v["duplicate"] and not v.get("non_drawing")}
    references = [t for r in rows.values() for t in r["targets"]]
    extra = {}
    stops = sum(r["status"] == "stopped" for r in group.values())
    stopped_checks = sum(not r["queries"] for r in group.values())
    if stops or stopped_checks:
        extra.update(extraction_stops=stops, assurance_stops=stopped_checks)
    if any("mark_matches" in v for v in rows.values()):
        support = {k: v for k, v in group.items() if v.get("non_drawing")}
        repeats = {k: v for k, v in group.items() if v["duplicate"]}
        stamps = [v for v in rows.values() if v["has_stamp"]]
        extra = {
            **extra,
            "support": check.summarize(support),
            "repeats": check.summarize(repeats),
            "excluded_support": len(support),
            "title_only": sum(v["title_only"] for v in rows.values()),
            "marks_located": sum(bool(v["mark_matches"]) for v in rows.values()),
            "stamp_pages": len(stamps),
            "stamps_located": sum(
                bool(set(v["mark_matches"]) & {"stamp", "watermark"}) for v in stamps
            ),
            "held_all": sum(bool(v["queries"]) for v in group.values()),
        }
    return {
        **extra,
        "included": len(rows),
        "excluded_duplicates": sum(v["duplicate"] for v in group.values()),
        "title": check.summarize(rows),
        "located": dict(Counter(t["located"] for t in references)),
        "value_only": sum(t["value_only"] for t in references),
        "targets": len(references),
        "returned": sum(len(r["readings"]) for r in rows.values()),
        "off_panel": sum(len(r["off_panel"]) for r in rows.values()),
        "hint_only": sum(r["hint_only"] for r in rows.values()),
        "held": sum(bool(r["queries"]) for r in rows.values()),
    }


async def run(args):
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    sets = {}
    async with Client(server, read_timeout_seconds=95) as client:
        for case in args.sets:
            result = await check.measure(
                client,
                case,
                args.cache,
                args.fetch,
                sample=samples(case, args.cache, args.fetch),
                extras=extras,
            )
            rows = result["rows"]
            sets[case] = {"summary": summary(rows), "rows": rows}
            print(case, sets[case]["summary"], flush=True)
    sources = [f for f, case in [(PANEL, "dene"), (SOURCE, "new")] if case in sets]
    if set(HIGHWAY_SETS).intersection(sets):
        sources.append(HIGHWAYS)
    for cases, (path, _) in PANELS.items():
        if set(cases).intersection(sets):
            sources.append(path)
    return {
        "transport": "stdio",
        "sets": sets,
        "sources_sha256": {
            p.name: nh.digest(p.read_bytes().replace(b"\r\n", b"\n")) for p in sources
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sets",
        choices=(*GROUPS, *PANEL_SOURCES, *HIGHWAY_SETS, "copier"),
        nargs="+",
        default=GROUPS,
    )
    parser.add_argument("--cache", type=Path, default=nh.ROOT / "data/raw")
    parser.add_argument(
        "--fetch", action="store_true", help="Retrieve missing public PDFs from the listed hosts"
    )
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    report = asyncio.run(run(args))
    if args.out:
        args.out.parent.mkdir(exist_ok=True, parents=True)
        with args.out.open("x", encoding="utf8", newline="\n") as out:
            json.dump(report, out, sort_keys=True, indent=2)
            out.write("\n")
    if args.check:
        nh.require(report == json.loads(args.check.read_bytes()), "Receipt differs. Investigate.")
        print("Matches the previous receipt.")


if __name__ == "__main__":
    main()
