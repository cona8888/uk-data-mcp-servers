"""Check the upper note column separately from the levels and title block."""

from __future__ import annotations

import re

from PIL import Image, ImageDraw, ImageOps

from ..assurance.recognition import PAGE, tess_words
from ..assurance.ruled_scans import bands, profile

_GENERAL = re.compile(
    r"ALL DIMENSIONS (?:ARE )?IN (MILLIMETRES|MILLIMETERS|MM|METRES|METERS|M)"
    r"(?: UNLESS (?:OTHERWISE (?:NOTED|STATED|SHOWN)|(?:NOTED|STATED|SHOWN) OTHERWISE))?[.]?",
    re.I,
)
_HEADINGS = {
    "DRAWING",
    "GENERAL",
    "TITLE",
    "REVISION",
    "BRIDGE",
    "ARRANGEMENT",
    "APPROVAL",
    "PRELIMINARY",
    "CONSTRUCTION",
    "PROJECT",
    "STATUS",
    "SCALE",
    "DETAILS",
    "DESIGNED",
    "CHECKED",
    "APPROVED",
    "STRUCTURE",
    "SECTION",
    "LOCATION",
    "ELEVATION",
}


def sideways(image, engine):
    """Require multiple independent words at the rotated foot. Portrait alone is insufficient."""
    w, h = image.size
    if not 0.49 < w / h < 0.90 or w < 1100:
        return 0
    candidates = []
    for turn in (270, 90):
        area = (
            (round(0.806 * w), 0, w, round(0.31 * h))
            if turn == 270
            else (0, round(0.69 * h), round(0.194 * w), h)
        )
        part = image.crop(area).transpose(getattr(Image.Transpose, f"ROTATE_{turn}"))
        part.thumbnail((1270, 736))
        reads = []
        for factor in (1, 1.47):
            region = (
                part
                if factor == 1
                else part.resize(
                    tuple(round(d * factor) for d in part.size), Image.Resampling.LANCZOS
                )
            )
            matches = {
                w.token
                for w in tess_words(engine, region, PAGE, 6)
                if w.token in _HEADINGS and w.confidence >= 81
            }
            if not matches:
                break
            reads.append(matches)
        if len(reads) == 2 and reads[0] & reads[1] and len(reads[0] | reads[1]) >= 2:
            candidates.append(turn)
    return candidates[0] if len(candidates) == 1 else 0


def _lines(image):
    """Keep complete lines including exceptions, with narrow vertical frames removed for location only."""
    w, h = image.size
    x, y = round(0.81 * w), round(0.012 * h)
    part = image.crop((x, y, round(0.99 * w), round(0.183 * h)))
    mask = part.point(lambda v: 255 if v < 176 else 0)
    for a, b in bands(profile(mask, True), 102, 3):
        if b - a < 11:
            ImageDraw.Draw(mask).rectangle((a, 0, b - 1, mask.height), fill=0)
    for top, bottom in bands(profile(mask), 4, 1):
        height = bottom - top
        if not 8 <= height <= 42:
            continue
        row = mask.crop((0, top, mask.width, bottom))
        cols = [
            (a, b)
            for a, b in bands(profile(row, True), 21, round(0.68 * height))
            if b - a >= 0.63 * height
        ]
        if not cols:
            continue
        left, right = cols[0][0], cols[-1][1]
        if left < 4 or right > mask.width - 4 or not 14 * height < right - left < 74 * height:
            continue
        yield x + left, y + top, x + right, y + bottom


def _reading(image, engine, box, height, factor):
    a, t, r, b = box
    part = image.crop((a - 3, t - 2, r + 3, b + 2))
    width = round(part.width * height * factor / part.height)
    patch = part.resize((width, height), Image.Resampling.LANCZOS)
    words = tess_words(engine, ImageOps.expand(patch, 14, 255), PAGE, 7)
    if words and re.fullmatch(r"[0-9]{1,2}[.)]", words[0].text):
        words = words[1:]
    phrase = " ".join(w.text for w in words).upper()
    quality = min((w.confidence for w in words), default=0)
    return phrase, quality


def classify(reads):
    """Only positive, repeated, exact wording establishes a general millimetre note."""
    phrases = []
    for phrase, quality in reads:
        match = _GENERAL.fullmatch(phrase)
        if match and match[1].upper() not in {"MILLIMETRES", "MILLIMETERS", "MM"}:
            return "conflict"
        if not match and re.search(r"\bDIMENSIONS\b", phrase, re.I):
            return "conflict"
        if match and quality >= 86:
            phrases.append(phrase)
    if len(phrases) >= 2 and len(set(phrases)) == 1:
        return "mm"


def upper(image, engine):
    """Keep the first five candidate rows bounded. Look for competing units on the others."""
    if image.width < 2200:
        return
    evidence = None
    for index, box in enumerate(_lines(image)):
        if index == 5:
            break
        reads = [_reading(image, engine, box, 34, 1)]
        if not re.search(r"\b(?:DIMENSIONS|MILLIMETERS|MILLIMETRES)\b", reads[0][0]):
            continue
        reads.extend(_reading(image, engine, box, h, f) for h, f in ((43, 1.1), (35, 0.93)))
        result = classify(reads)
        if result == "conflict":
            return {"unit": "conflict"}
        if result == "mm":
            repeated = [(p, q) for p, q in reads if q >= 86 and _GENERAL.fullmatch(p)]
            evidence = {
                "unit": "mm",
                "box": box,
                "raw": repeated[0][0],
                "confidence": min(q for _, q in repeated),
            }
    return evidence
