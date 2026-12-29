"""Small, independently checked OCR crops on ruled archive scans.

Work in local pixels until returning evidence. Page coordinates are thousandths
of the displayed sheet. No pixel distance is ever a physical measurement.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps

from .title_block import Word, bbox, hit, join, revision


def bands(values, threshold, gap=0):
    """Half-open ranges above a projection threshold, joining broken strokes."""
    runs = []
    for match in re.finditer(rb"\x01+", bytes(int(v >= threshold) for v in values)):
        start, end = match.span()
        if runs and start - runs[-1][1] <= gap:
            start = runs.pop()[0]
        runs.append((start, end))
    return runs


def profile(ink, across=False):
    size = (ink.width, 1) if across else (1, ink.height)
    return ink.resize(size, Image.Resampling.BOX).tobytes()


def rules(image, vertical=False, fraction=0.44, gap=2):
    ink = image.point(lambda v: 255 if v < 164 else 0)
    groups = bands(profile(ink, vertical), fraction * 255, gap)
    return [(a + b) // 2 for a, b in groups if b - a <= 20]


def _trim(image, rect):
    """Ignore isolated specks. Keep every substantial run, including prefixes."""
    x, y, r, b = rect
    if r - x < 5 or b - y < 5:
        return
    ink = image.crop(rect).point(lambda v: 255 if v < 127 else 0)
    cols = [(i, j) for i, j in bands(profile(ink, True), 31) if j - i >= 2]
    rows = [(i, j) for i, j in bands(profile(ink), 11) if j - i >= 2]
    if not rows or not cols:
        return
    return (
        x + max(0, cols[0][0] - 1),
        y + max(0, rows[0][0] - 1),
        min(r, x + cols[-1][1] + 1),
        min(b, y + rows[-1][1] + 1),
    )


@dataclass
class Panel:
    image: Image.Image
    bounds: tuple
    ocr: object

    def box(self, rect):
        a, t, r, b = self.bounds
        x, y, z, e = rect
        sx, sy = (r - a) / self.image.width, (b - t) / self.image.height
        return a + x * sx, t + y * sy, a + z * sx, t + e * sy

    def line(self, rect, variant, *, mode=7):
        """White space avoids clipping. Remove padding when mapping back."""
        image = self.image.crop(rect)
        factor = (1.3, 1.85, 2.3, 1, 1.55)[variant]
        size = tuple(max(1, int(factor * d)) for d in image.size)
        if size[0] * size[1] > 850_000 or min(size) < 5:
            return []
        patch = image.resize(size, Image.Resampling.LANCZOS)
        if variant == 1:
            patch = patch.filter(ImageFilter.GaussianBlur(0.93))
        elif variant == 2:
            patch = patch.point(lambda v: 0 if v < 153 else 255)
        elif variant == 4:
            patch = patch.filter(ImageFilter.GaussianBlur(1.45)).point(
                lambda v: 0 if v < 165 else 255
            )
        x, y, r, b = self.box(rect)
        dx, dy = 13 * (r - x) / size[0], 13 * (b - y) / size[1]
        return self.ocr(ImageOps.expand(patch, 13, 255), (x - dx, y - dy, r + dx, b + dy), mode)


def _values(panel, rect, expression, minimum, *, variants=(0, 1, 3)):
    """Require agreement on the entire printed value without digit repair."""
    found = []
    for variant in variants:
        words = panel.line(rect, variant)
        if not words:
            continue
        result = join(words, "")
        if result.confidence >= minimum and re.fullmatch(expression, result.text):
            if found and result.text != found[0].text:
                return
            found.append(result)
    if len(found) >= 2:
        return min(found, key=lambda v: v.confidence)


def _serial_boxes(image):
    """Wide number box beside a narrow revision column in a ruled footer."""
    width, height = image.size
    x = int(0.805 * width)
    strip = image.crop((x, 0, width, height))
    ys = rules(strip, fraction=0.38, gap=5)
    # A black scanner margin may merge into the very last horizontal
    # ruling. In that case use its inside edge, leaving the margin out.
    ink = strip.point(lambda p: 255 if p < 164 else 0)
    ys = sorted(
        set(ys)
        | {a for a, b in bands(profile(ink), 0.38 * 255, 5) if a > height * 0.70 and b - a > 20}
    )
    for top in reversed(ys[-12:]):
        for end in ys[-12:]:
            if not 18 < (end - top) * 190 / height < 31 or end < height * 0.56:
                continue
            row = image.crop((x, top + 4, width, end - 4))
            cuts = [x + u for u in rules(row, True, 0.69, 5)] + [width]
            for lft, divider, right in zip(cuts, cuts[1:], cuts[2:]):
                if (
                    divider >= 0.90 * width
                    and 0.042 * width < divider - lft < 0.10 * width
                    and 0.006 * width < right - divider < 0.029 * width
                ):
                    yield lft, top, divider, right, end


def _legacy_title(panel):
    for i, (x, y, mid, right, end) in enumerate(_serial_boxes(panel.image)):
        if i >= 3:
            break
        h = end - y
        split = y + int(h * 0.35)
        label = _trim(panel.image, (x + 5, y + 2, mid - 5, y + int(0.31 * h)))
        body = _trim(panel.image, (x + 8, split, mid - 8, end - 10))
        if not label or not body:
            continue
        # The tiny first letter and 'No.' often bleed into the frame.
        # Never apply tolerant matching to the number or the revision.
        heading = False
        for variant in (0, 3, 1, 2):
            name = "".join(w.token for w in panel.line(label, variant))
            if re.fullmatch(r"[A-Z]{0,6}(?:RAWIN|BAAWIN)[GE][A-Z]{1,3}", name):
                heading = True
                break
        code = _slash_code(panel, body, (x + 7, split, mid - 6, end - 6)) if heading else None
        if not code and _archive_headers(panel.image, label, (mid + 4, y + 3, right - 4, split)):
            code = _separated_serial(panel, body)
        if not code:
            continue
        results = [hit("drawing_id", code, "Drawing number (ruled cell)", "ocr")]
        cell = _trim(panel.image, (mid + 5, split, right - 6, end - 11))
        if cell:
            issue = _values(panel, cell, r"[A-Z]{1,2}(?:\d{1,2})?", 85)
            if not issue and right == panel.image.width:
                # The right frame sometimes touches a second border. Exclude
                # only a verified vertical line spanning the cell's full height.
                border = panel.image.crop((mid + 6, split, right, end - 6))
                trimmed = panel.image.crop((mid + 6, cell[1], right, cell[3]))
                ends = [a for a in rules(trimmed, True, 0.91, 5) if a > border.width * 0.56]
                if ends:
                    clean = _trim(panel.image, (mid + 5, split, mid + ends[0] - 1, end - 11))
                    if clean:
                        issue = _values(panel, clean, r"[A-Z]{1,2}(?:\d{1,2})?", 88)
            if issue and revision(issue.text):
                results.append(hit("revision", issue, "Revision (ruled cell)", "ocr"))
        return results
    return []


def _archive_headers(image, caption, issue):
    """Two condensed headings above a wide serial and a narrow issue."""
    rev = _trim(image, issue)
    if not rev:
        return False
    a, t, b, z = caption
    x, y, r, end = rev
    h = z - t
    return (
        8 <= h <= 24
        and 0.7 * h < end - y < 1.6 * h
        and abs(t - y) < 0.65 * h
        and 5 * h < b - a < 14 * h
        and h < r - x < 3.6 * h
    )


def _separated_serial(panel, body):
    """Two slashes with clear gaps bound a separate letter cell.

    A slash can merge with a letter in line OCR. Locate exactly two
    slanted strokes, then confirm each of the three groups independently.
    """
    x, y, r, b = body
    h = b - y
    if not 14 <= h <= 32 or not 4.5 * h < r - x < 8 * h:
        return
    ink = panel.image.crop(body).point(lambda v: 255 if v < 163 else 0)
    cols = bands(profile(ink, True), 24, 1)
    if not 5 <= len(cols) <= 10:
        return
    cuts = []
    for i, (a, z) in enumerate(cols[1:-1], 1):
        if not (
            0.22 * h < z - a < 0.47 * h and min(a - cols[i - 1][1], cols[i + 1][0] - z) > 0.15 * h
        ):
            continue
        # A slash leans right at the top on an upright sheet.
        stroke = ink.crop((a, 0, z, h)).resize((z - a, 3), Image.Resampling.BOX)
        centres = []
        for row in (0, 1, 2):
            masses = stroke.crop((0, row, z - a, row + 1)).tobytes()
            centres.append(sum(j * c for j, c in enumerate(masses)) / max(1, sum(masses)))
        if centres[0] > centres[1] > centres[2] and centres[0] - centres[2] > 0.40 * (z - a):
            cuts.append((x + a, x + z))
    if len(cuts) != 2:
        return
    (a, z), (u, v) = cuts
    if not (
        1.35 * h < a - x < 2.7 * h and 1.1 * h < u - z < 2.4 * h and 1.35 * h < r - v < 2.8 * h
    ):
        return
    groups = []
    for i, box in enumerate(((x, y, a - 1, b), (z + 1, y, u - 1, b), (v + 1, y, r, b))):
        rect = _trim(panel.image, box)
        if not rect:
            return
        matches = []
        for variant in (0, 1, 2, 3, 4):
            result = panel.line(rect, variant, mode=10 if i == 1 else 7)
            if len(result) != 1 or result[0].confidence < (80 if i == 1 else 78):
                continue
            if i == 1 and result[0].text.isdigit():
                return
            if re.fullmatch("[A-Z]" if i == 1 else r"\d{3}", result[0].text):
                matches.append(result[0])
        if len(matches) < 3 or len({w.text for w in matches}) != 1:
            return
        groups.append(min(matches, key=lambda v: v.confidence))
    code = join(groups, "/")
    # Check the complete serial too. A confident different code cancels it.
    same = 0
    for variant in (0, 1, 2, 3, 4):
        words = panel.line(body, variant)
        if not words:
            continue
        full = join(words, "")
        if full.text == code.text:
            same += 1
        elif full.confidence >= 60 and re.fullmatch(r"\d+/[A-Z0-9]/\d+", full.text):
            return
    if same >= 2:
        return code


def _slash_code(panel, body, frame):
    """Compare complete cells before accepting a broken or faint slash."""
    a, t, b, z = body
    x, y, r, v = frame
    padded = (max(x, a - 3), max(y, t - 3), min(r, b + 3), min(v, z + 3))
    seen = []
    for rect, variants in ((body, (0, 1, 3, 2)), (padded, (0, 3, 2, 4)), (frame, (4,))):
        for variant in variants:
            words = panel.line(rect, variant)
            if not words:
                continue
            code = join(words, "")
            if re.fullmatch(r"\d{2,6}/[A-Z]{1,4}/\d{2,6}", code.text):
                if code.confidence >= 60:
                    seen.append(code)
        if len(seen) >= 2:
            if len({w.text for w in seen}) == 1:
                return min(seen, key=lambda v: v.confidence)
            break


def _tables(image):
    """Revision / date / amendment columns, detected from the printed rules."""
    w, h = image.size
    xs = rules(image.crop((0, 0, int(w * 0.73), h)), True, 0.414, 5)
    for a, m, d, z in zip(xs, xs[1:], xs[2:], xs[3:]):
        if (
            0.006 * w < m - a < 0.015 * w
            and 0.010 * w < d - m < 0.032 * w
            and 0.048 * w < z - d < 0.119 * w
            and 1.05 < (d - m) / (m - a) < 3
        ):
            yield a, m, d, z


def _history(panel, table):
    """Location only, even if the revision happens to match the title."""
    a, m, d, z = table
    image = panel.image
    rules_y = rules(image.crop((a, 0, z, image.height)), fraction=0.665)
    for top, end in reversed(list(zip(rules_y, rules_y[1:]))[-8:]):
        if not (0.39 < (end - top) / (d - m) < 0.85 and end > 0.24 * image.height):
            continue
        if not all(
            _trim(image, (left + 3, top + 2, right - 2, end - 2))
            for left, right in ((a, m), (m, d))
        ):
            continue
        cell = _trim(image, (d + 3, top + 2, z - 2, end - 2))
        if cell and (cell[3] - cell[1]) > 0.53 * (end - top):
            cell = _trim(image, (d + 4, top + 4, z - 4, end - 4))
        if not cell:
            continue
        left, y, right, b = cell
        if not 4 < (right - left) / (b - y) < 19:
            continue
        matches = []
        for variant in (0, 1, 3, 2):
            words = panel.line(cell, variant)
            if not words:
                continue
            reading = join(words)
            if re.fullmatch(r"AS[ \-]*(?:CONST[RA]UCTED|BUILT)[.,]?", reading.text, re.I):
                matches.append(reading)
            elif re.search(r"\b(NOT|VOID|SUPERSEDED|REQUIRED|DRAFT)\b", reading.text, re.I):
                matches.clear()
                break
        if len(matches) == 1:
            # A broken rule can touch a capital on a very short line.
            # Retry the entire cell, never just the apparent key word.
            loose = (d + 4, top + 3, z - 4, end - 3)
            for rect in (loose, (left - 2, y, right + 2, b)):
                for variant in (0, 3, 2):
                    words = panel.line(rect, variant)
                    if words and re.fullmatch(
                        r"AS[ \-]*(?:CONSTRUCTED|BUILT)[.,]?", join(words).text, re.I
                    ):
                        matches.append(join(words))
        if len(matches) >= 2 and len({v.token for v in matches}) == 1:
            return {
                "method": "ocr",
                "label": "Possible as-constructed amendment. Check the date and current revision.",
                "bbox": bbox(Word("", *panel.box(cell))),
                "confidence": min(v.confidence for v in matches),
                "review_required": True,
                "context": "revision_history",
            }


FOOTER = (0, 810, 1000, 1000)


def _ink_stroke(ink, span):
    """Signed horizontal travel of a short stroke from top to bottom."""
    left, right = span
    width = right - left
    stroke = ink.crop((left, 0, right, ink.height)).resize((width, 3), Image.Resampling.BOX)
    positions = []
    for row in range(3):
        data = stroke.crop((0, row, width, row + 1)).tobytes()
        positions.append(sum(i * v for i, v in enumerate(data)) / max(1, sum(data)))
    a, b, c = positions
    return (c - a) / width if min(a, c) < b < max(a, c) else 0.0


def _middle_zero(panel, rect):
    """Distinguish a closed zero from a six when three figures touch."""
    a, t, r, b = rect
    h, w = b - t, r - a
    if not 1.38 * h < w < 1.64 * h:
        return False
    full = panel.image.crop(rect)
    # Require a central, long light channel enclosed by uninterrupted
    # ink on both sides. A six has a dark stroke across its waist.
    for j in range(round(0.36 * h), round(0.65 * h) + 1):
        row = full.crop((0, j, w, j + 1)).tobytes()
        if not (
            max(row[round(0.44 * w) : round(0.56 * w)]) >= 180
            and min(row[round(0.34 * w) : round(0.44 * w)]) < 93
            and min(row[round(0.56 * w) : round(0.66 * w)]) < 93
        ):
            return False
    part = full.crop((int(0.35 * w), 0, round(0.65 * w), h))
    for stretch in (1, 1.15):
        im = part.resize((int(part.width * 2 * stretch), h * 2))
        ws = panel.ocr(ImageOps.expand(im, 10, 255), panel.box(rect), 10)
        if len(ws) != 1 or ws[0].text != "0" or ws[0].confidence < 90:
            return False
    return True


def _compact_serial(panel):
    """Recover a condensed slash serial with a detached scratch to its left.

    A disconnected dark mark can become a false leading digit. Only a
    short reverse stroke, over one character height away and opposite to
    both separators, is eligible. Keep all ink in the number itself.
    """
    boxes = list(_serial_boxes(panel.image))
    if len(boxes) != 1:
        return
    x, y, mid, right, end = boxes[0]
    h0 = end - y
    split = y + int(h0 * 0.35)
    heading = _trim(panel.image, (x + 5, y + 2, mid - 5, y + int(h0 * 0.31)))
    rev_heading = _trim(panel.image, (mid + 4, y + 3, right - 4, split))
    body = _trim(panel.image, (x + 8, split, mid - 8, end - 10))
    if not heading or not rev_heading or not body:
        return
    a, t, r, b = body
    h = b - t
    if not (
        16 <= h <= 35
        and 6 * h < r - a < 11 * h
        and abs(heading[1] - rev_heading[1]) < 0.36 * h
        and 4 * h < heading[2] - heading[0] < 8 * h
        and 0.34 * h < rev_heading[2] - rev_heading[0] < 1.65 * h
        and 0.8 * h < right - mid < 2.6 * h
    ):
        return
    ink = panel.image.crop(body).point(lambda v: 255 if v < 163 else 0)
    cols = bands(profile(ink, True), 24, 1)
    if not 6 <= len(cols) <= 10:
        return
    scratch = ink.crop((cols[0][0], 0, cols[0][1], h))
    first = scratch.getbbox()
    if not first or not (
        scratch.width < 0.31 * h
        and first[3] - first[1] < 0.86 * h
        and cols[1][0] - cols[0][1] > h
        and _ink_stroke(ink, cols[0]) > 0.25
    ):
        return
    slashes = [
        i
        for i in range(2, len(cols) - 1)
        if 0.22 * h < cols[i][1] - cols[i][0] < 0.47 * h
        and min(cols[i][0] - cols[i - 1][1], cols[i + 1][0] - cols[i][1]) > 0.15 * h
        and _ink_stroke(ink, cols[i]) < -0.38
    ]
    if len(slashes) != 2 or slashes[1] - slashes[0] != 2:
        return
    i, j = slashes
    if not (
        1.27 * h < cols[i][0] - cols[1][0] < 2.6 * h
        and 0.45 * h < cols[i + 1][1] - cols[i + 1][0] < 0.95 * h
        and 1.4 * h < r - a - cols[j][1] < 2.8 * h
    ):
        return
    rect = (a + cols[1][0] - 2, t, r, b)
    patch = panel.image.crop(rect)
    seen = []
    for scale, stretch, cut in ((1.8, 1.4, 153), (2.3, 1.25, 130), (3, 1.4, 153), (2.3, 1.25, 175)):
        size = (round(patch.width * scale * stretch), round(h * scale))
        image = patch.resize(size, Image.Resampling.LANCZOS).point(lambda v: 0 if v < cut else 255)
        left, top, u, z = panel.box(rect)
        dx, dy = 13 * (u - left) / size[0], 13 * (z - top) / size[1]
        ws = panel.ocr(ImageOps.expand(image, 13, 255), (left - dx, top - dy, u + dx, z + dy), 7)
        if not ws:
            continue
        code = join(ws, "")
        if re.fullmatch(r"\d{2,5}/[A-Z0-9]/\d{2,5}", code.text) and code.confidence >= 60:
            seen.append(code)
    if any(re.fullmatch(r"\d0\d/[A-Z]/\d{3}", v.text) for v in seen) and i == 2:
        if not _middle_zero(panel, (a + cols[1][0], t, a + cols[1][1], b)):
            return
        # Keep only complete transcriptions. Never splice a replacement
        # glyph into a serial. All other disagreements remain blocking.
        seen = [
            v
            for v in seen
            if not re.fullmatch(r"\d6\d/[A-Z]/\d{3}", v.text)
            or not any(u.text == v.text[:1] + "0" + v.text[2:] for u in seen)
        ]
    if (
        sum(v.confidence >= 75 for v in seen) >= 2
        and len({v.text for v in seen}) == 1
        and re.fullmatch(r"\d{3}/[A-Z]/\d{3}", seen[0].text)
    ):
        return min(seen, key=lambda v: v.confidence)


def footer(image, ocr, notes=None, *, retry=None):
    panel = Panel(image, FOOTER, ocr)
    tables = list(_tables(image))
    if not tables or len(tables) > 5:
        return _split_number(panel), None
    mark = None
    if notes is not None and (note := general_note(panel, tables[-1])):
        notes.append(note)
    for table in tables[:2]:
        if mark := _history(panel, table):
            break
    title = _legacy_title(panel)
    if not title and mark and retry is not None and (code := _compact_serial(panel)):
        other = _compact_serial(Panel(retry(), FOOTER, ocr))
        if (
            other
            and code.text == other.text
            and abs(code.cx - other.cx) < 2
            and abs(code.cy - other.cy) < 2
        ):
            number = min((code, other), key=lambda v: v.confidence)
            title = [hit("drawing_id", number, "Drawing number (condensed cell)", "ocr")]
    return title, mark


def _components(words, divider):
    """Two rows of project / originator / volume above location / type / role / number."""
    left = [v for v in words if v.cx < divider and v.token]
    right = [v for v in words if v.cx >= divider and v.token]
    anchors = {}
    for token in ("PROJECT", "ORIGINATOR", "VOLUME", "LOCATION", "TYPE", "ROLE"):
        matches = [v for v in left if v.token == token]
        if len(matches) != 1:
            return
        anchors[token] = matches[0]
    top = anchors["ORIGINATOR"].cy
    low = anchors["ROLE"].cy
    if not 16 < low - top < 43 or not any(
        v.token == "DRAWING" and top - 10 < v.cy < top - 2 for v in left
    ):
        return
    numbers = sorted((v for v in left if v.token == "NUMBER"), key=lambda v: v.cy)
    if len(numbers) != 2 or abs(numbers[1].cy - low) > 3:
        return
    columns = list(anchors.values()) + [numbers[1]]
    parts = []
    for i, label in enumerate(columns):
        offset = (low - top) * 0.27
        y = top + offset if i < 3 else low - offset
        candidates = [
            w for w in left if abs(w.cy - y) < 0.48 * offset and abs(w.left - label.left) < 4
        ]
        if len(candidates) != 1 or (i != 5 and candidates[0].confidence < 68):
            return
        parts.append(candidates[0])
    if not all(a.left < b.left for row in (parts[:3], parts[3:]) for a, b in zip(row, row[1:])):
        return
    rev = [v for v in right if v.token == "REVISION" and v.confidence >= 80]
    if len(rev) != 1:
        return
    issue = [v for v in right if v.cy > rev[0].bottom and revision(v.text) and v.confidence >= 77]
    if len(issue) != 1:
        return
    return parts, issue[0]


def _role(panel, role):
    """A lone character can merge with punctuation. Require two single-character reads."""
    a, t, r, b = panel.bounds
    sx, sy = panel.image.width / (r - a), panel.image.height / (b - t)
    x = round((role.cx - a) * sx)
    y = round((role.cy - t) * sy)
    h = round(role.height * sy)
    if h < 10:
        return
    seen = []
    for i, fraction in ((1, 0.85), (2, 0.85), (2, 0.75), (1, 0.75), (0, 0.68)):
        dy = round(fraction * h)
        rect = (x - 2 * h, y - dy, x + 2 * h, y + dy)
        if min(rect[:2]) < 0 or rect[2] > panel.image.width or rect[3] > panel.image.height:
            return
        letters = panel.line(rect, i, mode=10)
        if (
            len(letters) == 1
            and re.fullmatch("[A-Z]", letters[0].text)
            and letters[0].confidence >= 48
        ):
            seen.append(letters[0])
    if len(seen) >= 2 and len({v.text for v in seen}) == 1:
        return max(seen, key=lambda v: v.confidence)


def _split_number(panel):
    image = panel.image
    w, h = image.size
    x = round(w * 0.8)
    ys = rules(image.crop((x, 0, w, h)), fraction=0.44, gap=4)
    for top, end in reversed(list(zip(ys, ys[1:]))[-5:]):
        if not 32 < (end - top) * 190 / h < 54:
            continue
        row = image.crop((x, top + 4, w, end - 3))
        xs = [x + i for i in rules(row, True, 0.79, 4)]
        if not 3 <= len(xs) <= 9:
            continue
        lft, divider, right = xs[-3:]
        if not (0.085 * w < divider - lft < 0.155 * w and 0.014 * w < right - divider < 0.05 * w):
            continue
        rect = (lft + 6, top + 9, right - 4, end - 6)
        if rect[2] <= rect[0] or rect[3] <= rect[1]:
            continue
        data = []
        observations = []
        for variant in (0, 3, 1):
            words = panel.line(rect, variant, mode=11)
            observations.extend(words)
            res = _components(words, divider * 1000 / w)
            if res:
                data.append(res)
            if len(data) == 2:
                break
        if len(data) != 2:
            if cells := _cell_components(panel, rect, divider, observations):
                return cells
            continue
        (parts, rev), (other, again) = data
        if rev.text != again.text or any(
            a.text != b.text for i, (a, b) in enumerate(zip(parts, other)) if i != 5
        ):
            continue
        results = [hit("revision", rev, "Revision (divided title)", "ocr")]
        if (
            parts[5].text != other[5].text
            or parts[5].confidence < 80
            or not re.fullmatch("[A-Z]", parts[5].text)
        ):
            checked = _role(panel, parts[5])
            if not checked:
                return results
            parts[5] = checked
        code = join(parts, "-")
        if re.fullmatch(
            r"[A-Z]{1,5}\d{3,9}-[A-Z0-9]{2,6}-[A-Z0-9]{2,6}-[A-Z0-9]{2,6}-[A-Z]{2,3}-[A-Z]-\d{4,6}",
            code.text,
        ):
            results.append(hit("drawing_id", code, "Drawing number (divided title)", "ocr"))
        return results
    return []


def status_row(words, *, locate=False):
    """Drawing Status | AS BUILT DRAWING in a single archive panel row."""
    for first in words:
        if first.token != "BUILT" or first.confidence < 86 or first.left < 690:
            continue
        row = sorted(
            (
                w
                for w in words
                if w.token
                and abs(w.cy - first.cy) < 0.60 * first.height
                and w.left > first.left - 100
            ),
            key=lambda w: w.left,
        )
        labels = [w.token for w in row]
        if labels != ["DRAWING", "STATUS", "AS", "BUILT", "DRAWING"] and not (
            locate and labels == ["DRAWING", "STATUE", "AS", "BUILT", "DRAWING"]
        ):
            continue
        if any(
            v.token
            in {
                "NOT",
                "REQUIRED",
                "VOID",
                "DRAFT",
                "REQUEST",
                "FOR",
                "ONLY",
                "CANCELLED",
                "SUPERSEDED",
                "PROPOSED",
                "PRELIMINARY",
                "WITHDRAWN",
            }
            and abs(v.cy - first.cy) < 2.4 * first.height
            and v.cx > row[0].left - 25
            for v in words
        ):
            continue
        if (
            row[0].confidence >= (80 if locate else 55)
            and row[1].confidence >= (70 if locate else 80)
            and min(v.confidence for v in row[2:]) >= 85
            and all(-1 <= b.left - a.right < 1.65 * first.height for a, b in zip(row, row[1:]))
            and row[-1].right < 993
        ):
            mark = join(row[2:])
            return {
                **hit("document_type", mark, "Drawing status (full row)", "ocr", value="as-built"),
                "source_text": mark.text,
            }


def sheet_hint(image, rect, ocr):
    """Flag damaged wording below a sheet caption. Never supplies status.

    The recognition of letters can change with contrast on half-tone
    copies. Require the complete word sequence at two sizes in a framed
    cell. A reviewer still has to read the status and any qualifications.
    """
    rows = rules(image)
    edges = rules(image, True, 0.66)
    if len(edges) != 2 or len(rows) < 6:
        return
    left, right = edges
    width = right - left
    y, bottom = rows[:2]
    if not (
        480 <= width <= 910
        and 0.13 * width <= y <= 0.25 * width
        and 0.075 * width <= bottom - y <= 0.11 * width
        and all(0.03 * width < b - a < 0.05 * width for a, b in zip(rows[1:4], rows[2:5]))
        and 0.1 * width < rows[5] - rows[4] < 0.14 * width
    ):
        return
    panel = Panel(image, rect, ocr)
    offset = round(0.2 * width)
    caption = (left + offset, y - round(0.09 * width), right - offset, y - 6)
    if not any(
        re.fullmatch(
            r"SHEET\d{1,2}\.?[O0]F(?:\d{1,2}|&)", "".join(w.text for w in panel.line(caption, n))
        )
        for n in (0, 3, 1)
    ):
        return
    box = (left + round(0.22 * width), y + 5, right - 10, bottom - 5)
    patch = image.crop(box)
    votes = {}
    for fraction, tone in (
        (0.65, True),
        (0.87, True),
        (0.5, False),
        (0.65, False),
        (0.87, False),
        (1, False),
        (1.23, False),
    ):
        if fraction in votes:
            continue
        scaled = patch.resize(
            tuple(round(a * fraction) for a in patch.size), Image.Resampling.LANCZOS
        )
        sample = (
            ImageOps.autocontrast(scaled, cutoff=2)
            if tone
            else scaled.filter(ImageFilter.UnsharpMask(3, 200, 2))
        )
        words = ocr(ImageOps.expand(sample, 10, 255), rect, 7)
        if not words or "".join(w.text for w in words).strip("|").upper() != "ASBUILT":
            continue
        confidence = min(w.confidence for w in words)
        if confidence < 30:
            continue
        votes[fraction] = confidence
        if len(votes) == 2:
            return {
                "method": "ocr",
                "bbox": bbox(Word("", *panel.box((left, y, right, bottom)))),
                "label": "Blurred status cell below sheet number. Check the original.",
                "confidence": min(votes.values()),
                "review_required": True,
            }


def damaged_hint(words):
    """Uncertain ink beside a short suitability code is only a review pointer."""
    for w in words:
        if w.token != "AS" or w.cy < 700 or w.confidence < 80 or w.left < 750:
            continue
        row = sorted(
            (
                a
                for a in words
                if a.token and abs(a.cy - w.cy) < 0.5 * w.height and a.left > w.left - 42
            ),
            key=lambda v: v.left,
        )
        if (
            len(row) == 3
            and row[1] == w
            and re.fullmatch("A(?:[B18]|TL)?", row[0].token)
            and re.fullmatch(r"B[UVI](?:[A-Z]{1,2}T)?", row[-1].token)
            and 0 <= row[-1].left - w.right < w.height
            and 0 <= w.left - row[0].right < 2 * w.height
        ):
            phrase = join(row)
            return {
                "method": "ocr",
                "label": "Damaged wording in title panel. Check the status on the original.",
                "bbox": bbox(phrase),
                "confidence": phrase.confidence,
                "review_required": True,
            }


def native_footer(words):
    """Read a tightly divided native status / stage / drawing / revision block."""
    tail = [w for w in words if w.left > 675 and w.cy > 800]
    numbers = [w for w in tail if w.token == "DRGNO"]
    if len(numbers) != 1:
        return []
    revisions = [w for w in tail if w.token == "REV" and w.left > numbers[0].right]
    if len(revisions) != 1:
        return []
    name, rev = numbers[0], revisions[0]
    if abs(name.cy - rev.cy) > 2 or not 2 < rev.left - name.right < 30:
        return []
    row = sorted(
        [w for w in tail if w.token and 0 < w.cy - name.cy < 14 and w.right > name.left],
        key=lambda w: w.left,
    )
    if len(row) != 2 or not (
        re.fullmatch(r"[A-Z0-9]{2,12}(?:-[A-Z0-9]{1,9}){5,8}", row[0].text)
        and any(c.isdigit() for c in row[0].text)
        and row[0].left < name.left < row[0].right < rev.left
        and abs(row[1].cx - rev.cx) < 4
        and abs(row[1].cy - row[0].cy) < 2
        and revision(row[1].text)
    ):
        return []
    results = [hit("drawing_id", row[0], "Drawing number (divided footer)", "layout")]
    titles = [
        v
        for v in tail
        if v.token == "STATUS" and abs(v.cx - name.cx) < 4 and 8 < name.cy - v.cy < 34
    ]
    if len(titles) != 1:
        return results
    title = titles[0]
    stage = [
        w
        for w in tail
        if w.token == "STAGE" and abs(w.cy - title.cy) < 3 and abs(w.cx - rev.cx) < 4
    ]
    code = [
        w for w in tail if w.token and abs(w.cx - title.cx) < 6 and title.bottom < w.cy < name.top
    ]
    label = (
        [
            w
            for w in tail
            if w.token and 0 < title.left - w.right < 60 and abs(w.cy - code[0].cy) < 5
        ]
        if len(code) == 1
        else []
    )
    if not (
        stage
        and len(code) == len(label) == 1
        and code[0].text == "AB"
        and re.fullmatch("AS[-‐‑–]BUILT", label[0].text, re.I)
    ):
        return results
    # The adjacent labelled status and the independent stamp must agree.
    marks = []
    for w in tail:
        if w.token != "BUILT" or w.right >= label[0].left or w.cy > title.cy - 24:
            continue
        nearby = sorted(
            [
                p
                for p in tail
                if p.token
                and abs(p.cy - w.cy) < 1.1 * w.height
                and w.left - 55 < p.cx < w.right + 35
            ],
            key=lambda p: p.left,
        )
        if [p.token for p in nearby] == ["AS", "BUILT"] and 0 <= w.left - nearby[
            0
        ].right < w.height:
            marks.append(join(nearby))
    if len(marks) == 1:
        for mark, caption in (
            (label[0], "Status beside stage"),
            (marks[0], "Separate as-built wording"),
        ):
            results.append(
                {
                    **hit("document_type", mark, caption, "layout", value="as-built"),
                    "source_text": mark.text,
                }
            )
    return results


def general_note(panel, table):
    """Look for an unqualified metric note after the amendment columns."""
    image = panel.image
    _, _, start, end = table
    width = end - start
    for left in [n for n in rules(image, True, 0.41, 5) if 0.52 * width < n - end < 1.2 * width][
        :2
    ]:
        x = left + 10
        right = min(image.width, left + int(width * 1.38))
        note_col = image.crop((left + 6, 0, left + int(width * 1.33), image.height))
        bars = rules(note_col, fraction=0.595, gap=5)
        for y, base in zip(bars, bars[1:]):
            if base - y < 0.26 * image.height or y < 0.21 * image.height:
                continue
            section = image.crop((x, y + 5, right, min(base, y + 108)))
            rows = bands(profile(section.point(lambda p: 255 if p < 150 else 0)), 14)
            for t, b in rows[:4]:
                if not 7 <= b - t <= 21:
                    continue
                box = _trim(image, (x, y + 4 + t, right, y + 6 + b))
                if not box or box[2] - box[0] < 0.56 * width:
                    continue
                # Do not complete a clipped unit or silently drop a qualification.
                if box[2] > right - 6:
                    break
                votes = []
                a, u, c, v = box
                for variant in (0, 1, 2, 3):
                    reads = panel.line((a - 5, u, c + 5, v), variant)
                    if not reads:
                        continue
                    reading = join(reads)
                    # Joined 'DI' in condensed capitals can look like 'O'.
                    # Always require the whole unit, twice, and show the OCR.
                    match = re.fullmatch(
                        r"(?:[1I4+]\.? ?)?ALL (?:DI|O)MENSIONS ARE IN (MILLIMETRES|MILLIMETERS|METRES|METERS)\.?",
                        reading.text.strip("| "),
                        re.I,
                    )
                    if match:
                        votes.append(
                            (reading, "mm" if match[1].upper().startswith("MILLI") else "m")
                        )
                    elif re.search(r"\b(?:NOT|OR|EXCEPT|ONLY|METRES|METERS)\b", reading.text, re.I):
                        return
                if len(votes) >= 2 and len({u for _, u in votes}) == 1:
                    best, unit = max(votes, key=lambda v: v[0].confidence)
                    return {
                        "unit": unit,
                        "bbox": bbox(best),
                        "method": "ocr",
                        "raw": best.text,
                        "confidence": best.confidence,
                    }
                break


def wrapped_note(words, check=None):
    """Read a full two-line note, keeping the unit on levels separate."""
    from .title_block import lines

    rows = lines([v for v in words if v.token or v.text in ("+", "-", "±", "/")])
    for first, second in zip(rows, rows[1:]):
        if not second or len(first) < 7:
            continue
        start = next((i for i, v in enumerate(first) if v.token == "DIMENSIONS"), None)
        if start is None:
            continue
        phrase = first[start:]
        if [w.token for w in phrase] != [
            "DIMENSIONS",
            "ON",
            "THESE",
            "DRAWINGS",
            "ARE",
            "SHOWN",
            "IN",
        ]:
            continue
        if start and first[start - 1].token not in {"OTHERWISE", "ALL", "NOTED", "CTHERWISE"}:
            continue
        if any(v.token in {"NOT", "NO", "ONLY", "NEVER", "EXCEPT"} for v in first[:start]):
            continue
        ending = [
            w
            for w in second
            if w.token and max(first[0].left - 10, phrase[0].left - 66) < w.left < phrase[-1].right
        ]
        index = next(
            (i for i, v in enumerate(ending[:3]) if v.token in {"LEVELS", "ELEVATIONS"}), None
        )
        if not index or not 0.7 < (ending[0].cy - phrase[0].cy) / phrase[0].height < 2.7:
            continue
        unit = ending[0]
        if index != 1 or unit.token not in {"MILLIMETRES", "MILLIMETERS", "METRES", "METERS"}:
            if not check or join(phrase).confidence < 65:
                continue
            unit = check(ending[:index], ending[index])
            if not unit:
                continue
        elif join([*phrase, unit]).confidence < 85:
            continue
        phrase = join([*phrase, unit])
        return {
            "unit": "mm" if unit.token.startswith("MILLI") else "m",
            "raw": phrase.text,
            "bbox": bbox(phrase),
            "method": "ocr",
            "confidence": phrase.confidence,
        }


def source_reference(words, hits):
    """A cited drawing in a 'based on' note cannot identify this sheet."""
    for value in hits:
        if value["key"] != "drawing_id" or value["label"] != "Drawing number":
            continue
        x, y, r, b = value["bbox"]
        height = max(3, b - y)
        before = [
            w
            for w in words
            if x - 15 * height <= w.left <= r + 5 * height and y - 3.1 * height <= w.cy < y
        ]
        if not before:
            continue
        from .title_block import lines

        text = " ".join(w.token for row in lines(before) for w in row)
        if re.search(r"\b(?:THIS )?DRAWING (?:IS )?BASED ON\b", text):
            return value["bbox"]
    return None


def spaced_number(words, hits):
    """Keep a spaced serial and terminal letter left of a separate revision cell."""
    codes = [v for v in hits if v["key"] == "drawing_id" and v["label"] == "Drawing number"]
    issues = [v for v in hits if v["key"] == "revision"]
    if (
        len(codes) != 1
        or len(issues) != 1
        or not re.fullmatch(r"[A-Z]{1,5}-[A-Z]{1,4}\d{5,10}", codes[0]["value"])
    ):
        return
    code = codes[0]
    x, t, r, b = code["bbox"]
    h = b - t
    rev = issues[0]["bbox"]
    if rev[0] - r < 0.9 * h or abs((rev[1] + rev[3] - b - t) / 2) > 0.2 * h:
        return
    row = sorted(
        (
            w
            for w in words
            if x - 1 <= w.left and w.right < rev[0] and abs(w.cy - (b + t) / 2) < 0.32 * h
        ),
        key=lambda v: v.left,
    )
    if (
        len(row) == 3
        and row[0].text == code["value"]
        and re.fullmatch(r"\d{2,5}-\d{2,5}", row[1].text)
        and re.fullmatch(r"[A-Z]", row[2].text)
        and all(0.88 * h < w.height < 1.14 * h for w in row)
        and all(0.05 * h < v.left - u.right < 0.32 * h for u, v in zip(row, row[1:]))
        and rev[0] - row[-1].right > 0.55 * h
        and any(
            w.token == "REV" and abs(w.left - rev[0]) < 0.3 * h and 0 < rev[1] - w.cy < h
            for w in words
        )
    ):
        full = join(row)
        code.update(value=full.text, bbox=bbox(full), label="Drawing number (spaced)")


def _split_project(panel, box):
    """A blurred first digit can touch the project prefix. Require a real ink gap."""
    x, t, r, z = box
    ink = panel.image.crop(box).point(lambda v: 255 if v < 160 else 0)
    spans = bands(profile(ink, True), 24)
    if not 7 <= len(spans) <= 10:
        return
    end = spans[1][1]
    start = spans[2][0]
    if not (0.18 * ink.width < end < 0.36 * ink.width and start - end >= 2):
        return
    left = _values(panel, (x - 1, t - 2, x + end + 2, z + 3), r"[A-Z]{2}", 85)
    right = _values(panel, (x + start - 1, t - 3, r + 3, z + 3), r"[0-9]{5,8}", 85)
    if left and right and len(right.text) == len(spans) - 2:
        return join([left, right], "")


def _cell_components(panel, rect, divider, words):
    """If sparse OCR merged the grid, verify its headings and read each printed cell."""
    tokens = {v.token for v in words}
    if not (
        {"DRAWING", "NUMBER", "REVISION", "PROJECT", "ORIGINATOR"} <= tokens
        and len(tokens & {"VOLUME", "LOCATION", "TYPE", "ROLE"}) >= 1
    ):
        return
    left, top, right, end = rect
    image = panel.image.crop((left, top, divider - 5, end))
    ink = image.point(lambda v: 255 if v < 158 else 0)
    spans = bands(profile(ink), 12, 1)
    if len(spans) != 5:
        return
    cells = []
    for idx, n in [(2, 3), (3, 4)]:
        a, b = spans[idx]
        h = b - a
        if not 0.12 * image.height < h < 0.22 * image.height:
            return
        cols = bands(profile(ink.crop((0, a - 4, image.width, b + 4)), True), 22, round(0.57 * h))
        if len(cols) != n or cols[0][0] < 2 or cols[-1][1] > image.width - 4:
            return
        cells.extend((left + i, top + a, left + j, top + b) for i, j in cols)
    if any(abs(cells[i][0] - cells[j][0]) > 0.75 * h for i, j in ((0, 3), (1, 4), (2, 6))):
        return
    parts = []
    patterns = (
        r"[A-Z]{1,5}\d{3,9}",
        r"[A-Z0-9]{2,6}",
        r"[A-Z0-9]{2,6}",
        r"[A-Z0-9]{2,6}",
        r"[A-Z]{2,3}",
        r"[A-Z]",
        r"\d{4,6}",
    )
    for i, (x, t, r, z) in enumerate(cells):
        if i == 5:
            if r - x > 1.15 * h:
                return
            cx, cy = (x + r) // 2, (t + z) // 2
            readings = []
            for variant, f in (
                (2, 0.78),
                (2, 0.90),
                (1, 1),
                (2, 0.68),
                (2, 0.95),
                (1, 0.95),
                (2, 0.73),
            ):
                dy = round(h * f)
                patch = (cx - h - 2, cy - dy, cx + h + 2, cy + dy)
                result = panel.line(patch, variant, mode=10)
                if (
                    len(result) == 1
                    and re.fullmatch(patterns[i], result[0].text)
                    and result[0].confidence >= 50
                ):
                    readings.append(result[0])
            if len(readings) < 2 or len({w.text for w in readings}) > 1:
                return
            part = max(readings, key=lambda w: w.confidence)
        else:
            part = _values(
                panel, (x - 3, t - 4, r + 4, z + 4), patterns[i], 76, variants=(0, 1, 2, 3)
            )
            if i == 0 and not part:
                part = _split_project(panel, (x, t, r, z))
            if i == 4 and not part:
                # At the original scale a rounded capital D can look like O.
                # Require three enlarged crops and independent full-grid reads.
                enlarged = _values(
                    panel, (x - 3, t - 4, r + 4, z + 4), patterns[i], 86, variants=(0, 1, 2)
                )
                if enlarged:
                    same = [
                        v
                        for v in words
                        if abs(v.cx - enlarged.cx) < 3
                        and abs(v.cy - enlarged.cy) < 3
                        and v.confidence >= 70
                        and re.fullmatch(patterns[i], v.text)
                    ]
                    if len(same) >= 2 and all(v.text == enlarged.text for v in same):
                        part = enlarged
            if not part:
                return
        parts.append(part)
    y = (cells[-1][1] + cells[-1][3]) // 2
    issue = _values(
        panel,
        (divider + 5, y - round(1.3 * h), right - 1, end),
        r"[A-Z]\d{2,3}",
        65,
        variants=(0, 1, 2, 3),
    )
    if not issue:
        issue = _values(
            panel, (divider + 5, y - h, right - 1, end), r"[A-Z]\d{2,3}", 72, variants=(0, 1, 2, 4)
        )
    if issue and revision(issue.text):
        return [
            hit("revision", issue, "Revision (divided title)", "ocr"),
            hit("drawing_id", join(parts, "-"), "Drawing number (divided title)", "ocr"),
        ]


def last_issue(words, number):
    """Find the single issue letter in a separate cell after Drawing No."""
    if not re.fullmatch(r"[A-Z]{1,5}/\d{3,7}", number):
        return
    codes = [
        w
        for w in words
        if w.text == number
        and w.confidence >= 85
        and 885 < w.left < w.right < 961
        and 942 < w.cy < 986
        and 5 <= w.height <= 14
    ]
    if len(codes) != 1:
        return
    code = codes[0]
    h = code.height
    upper = sorted(
        (
            w
            for w in words
            if 860 < w.left < 992 and w.token and 0.82 * h < code.cy - w.cy < 2.2 * h
        ),
        key=lambda w: w.left,
    )
    if (
        [w.token for w in upper] != ["DRAWING", "NO", "ISSUE"]
        or min(w.confidence for w in upper) < 83
        or max(w.cy for w in upper) - min(w.cy for w in upper) > 0.28 * h
        or not 0 <= upper[1].left - upper[0].right < 0.6 * h
        or not 0 < code.left - upper[1].right < 1.9 * h
        or not h < upper[2].left - code.right < 4 * h
    ):
        return
    lower = sorted(
        (w for w in words if 860 < w.left < 992 and w.token and abs(w.cy - code.cy) < 0.67 * h),
        key=lambda w: w.left,
    )
    if len(lower) != 2 or lower[0] != code:
        return
    issue = lower[1]
    if (
        re.fullmatch("[A-HJ-NP-Z]", issue.text)
        and issue.confidence >= 90
        and 0.55 * h < issue.height < 1.2 * h
        and abs(issue.cx - upper[2].cx) < 0.24 * h
        and abs(issue.bottom - code.bottom) < 0.2 * h
    ):
        return hit("revision", issue, "Issue (separate cell)", "ocr")


def split_hyphens(words):
    """A three-part number printed between a labelled heading and the scale.

    A dash in the revision cell is separate. Do not fold it into the
    drawing identifier or report it as the revision.
    """
    if not 8 <= len(words) <= 230:
        return
    headers = []
    for name in words:
        if name.token != "DRAWING" or name.left < 690 or not 750 < name.cy < 960:
            continue
        row = sorted(
            (
                w
                for w in words
                if name.left <= w.left < name.left + 125 and abs(w.cy - name.cy) < 2 and w.token
            ),
            key=lambda w: w.left,
        )
        if (
            len(row) >= 3
            and [w.token for w in row[:3]] == ["DRAWING", "NO", "REVISION"]
            and min(w.confidence for w in row[:3]) >= 86
            and 0 <= row[1].left - name.right < 4
            and 62 < row[2].left - name.left < 124
        ):
            headers.append((name, row[2]))
    if len(headers) != 1:
        return
    name, rev = headers[0]
    scales = [
        w
        for w in words
        if w.token == "SCALE"
        and w.confidence >= 85
        and 0 < w.left - name.left < 26
        and 19 < w.cy - name.cy < 47
    ]
    if len(scales) != 1:
        return
    step = scales[0].cy - name.cy
    components = sorted(
        (
            w
            for w in words
            if name.left - 3 <= w.cx < rev.left - 1 and 0.16 * step < w.cy - name.cy < 0.83 * step
        ),
        key=lambda w: w.left,
    )
    if len(components) != 5:
        return
    code = join(components, "")
    if not re.fullmatch(r"[A-Z]{2,5}-[A-Z]{1,4}\d{1,3}-\d{3,5}", code.text) or code.confidence < 83:
        return
    if (
        [w.text for w in components[1::2]] != ["-", "-"]
        or not 0.21 * step < code.height < 0.48 * step
        or not 0.30 * step < code.cy - name.cy < 0.63 * step
        or not 0 <= code.left - name.left < 1.5 * code.height
        or not 0.6 * code.height < rev.left - code.right < 3.1 * code.height
        or any(abs(w.cy - code.cy) > 0.25 * code.height for w in components)
        or any(w.height < 0.80 * code.height for w in components[::2])
        or any(
            not 0 < b.left - a.right < 0.75 * code.height
            for a, b in zip(components, components[1:])
        )
    ):
        return
    return code


def archive_cells(words, crop):
    """Seek a second printed number crop only for separated archive cell layouts."""
    for value in words:
        if not (825 < value.left < 970 and 720 < value.cy < 965 and value.confidence >= 79):
            continue
        # A county drawing can put a short prefix on the same baseline
        # as a double slash code with the label above the complete string.
        if re.fullmatch(r"/[A-Z]\d{2,6}/\d{1,4}", value.text):
            prefix = [
                v
                for v in words
                if abs(v.cy - value.cy) < 2
                and 0 < value.left - v.right < 4
                and re.fullmatch(r"[A-Z]{2,4}", v.text)
                and v.confidence >= 80
            ]
            if len(prefix) != 1 or not any(
                w.token == "DRAWING"
                and abs(w.left - prefix[0].left) < 4
                and 8 < value.cy - w.cy < 33
                for w in words
            ):
                continue
            serial = join([prefix[0], value], "")
            x, y = round(value.left), round(value.cy)
            rect = (x - 35, y - 38, min(999, round(value.right) + 16), y + 17)
            check = crop(rect, 6550)
            headings = sorted(
                [
                    w
                    for w in check
                    if serial.left - 5 < w.left < serial.right and 8 < serial.cy - w.cy < 33
                ],
                key=lambda v: v.left,
            )
            if [v.token for v in headings] != ["DRAWING", "NUMBER"]:
                continue
            line = sorted(
                [w for w in check if abs(w.cy - serial.cy) < 0.6 * serial.height and w.token],
                key=lambda v: v.left,
            )
            if line and join(line, "").text == serial.text and join(line, "").confidence >= 78:
                return [hit("drawing_id", serial, "Drawing number (archive cell)", "ocr")]
        if not re.fullmatch(r"\d{2,5}\.\d{1,3}-\d{4,12}-[A-Z]{2,4}-\d{2,5}", value.text):
            continue
        # A road and chainage can precede a long project serial. Both the
        # chainage and a road prefix must also appear in the title.
        y = round(value.cy)
        x = round(value.left)
        rect = (x - 24, y - 34, min(999, x + 112), min(999, y + 26))
        if rect[2] < value.right + 20:
            continue
        readings = []
        for group in (
            words,
            crop(rect, 5400),
            crop((x - 21, max(y - 99, 0), min(999, x + 120), min(y + 23, 999)), 6200),
        ):
            row = sorted(
                (v for v in group if v.token and abs(v.cy - y) < 4 and rect[0] < v.left < rect[2]),
                key=lambda v: v.left,
            )
            if len(row) != 3:
                continue
            road, code, issue = row
            if (
                code.text != value.text
                or not re.fullmatch(r"[AM]\d{1,4}", road.text)
                or not re.fullmatch("[A-Z]", issue.text)
                or issue.confidence < 88
                or not (0 < code.left - road.right < 5 and 6 < issue.left - code.right < 26)
            ):
                continue
            if not any(
                v.token == "REVISION"
                and v.left - 4 < issue.left < v.right + 4
                and 4 < issue.cy - v.cy < 20
                for v in group
            ):
                continue
            if not any(
                v.token == "NO" and road.left < v.left < code.left + 13 and 4 < road.cy - v.cy < 20
                for v in group
            ):
                continue
            readings.append((join([road, code]), issue))
        if (
            len(readings) == 3
            and len({(c.text, v.text) for c, v in readings}) == 1
            and max(c.confidence for c, _ in readings) >= 70
        ):
            number, issue = max(readings, key=lambda pair: pair[0].confidence)
            road, chain = number.text.split()
            if any(
                w.text == chain.split("-")[0]
                and 20 < y - w.cy < 150
                and any(
                    v.text in {road, road.replace("1", "i")}
                    and 0 < w.left - v.right < 7
                    and abs(v.cy - w.cy) < 3
                    for v in words
                )
                for w in words
            ):
                return [
                    hit("drawing_id", number, "Drawing number (road and chainage)", "ocr"),
                    hit("revision", issue, "Revision (archive cell)", "ocr"),
                ]
    return []
