"""Spatial and OCR evidence, used only in the time-limited document subprocess."""

from __future__ import annotations

import base64
import io
import math
import os
import re
import time
from contextlib import chdir, closing

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import (
    boxed_stamps,
    bridge_sections,
    component_grid,
    outlined_grid,
    printed_codes,
    ruled_scans,
    scan_callouts,
    scan_notes,
    scan_schedules,
    stamp_cells,
    stamps,
)
from . import dimensions as dim
from .issue_cells import history_hint, qualification
from .title_block import (
    Word,
    ambiguous_ocr_number,
    anchors,
    bbox,
    centred_serial,
    competing_issue,
    conflicts_with_history,
    construction_history,
    contractor_disclaimer,
    drawing_number,
    join,
    lines,
    proposed_title,
    recognise,
    reliable,
    revision,
    scan_warnings,
    sheet_column,
    status_hits,
    status_warnings,
    uncertain_stamp,
    wide_footer,
    words_from_glyphs,
)
from .title_block import hit as title_hit

# Coordinates for every format use the visible page, top left to bottom right.
CORNER = (780, 610, 1000, 1000)
FOOT = (580, 822, 1000, 1000)
DETAIL = (780, 850, 1000, 985)
LOWER = (510, 875, 1000, 955)
WIDE = (450, 740, 1000, 1000)
MAX_PIXELS = 72_000_000
MAX_OCR_PAGES = 4
MAX_PREVIEWS = 5
MAX_GLYPHS = 80000


def transform(rect, bounds, rotation):
    """Convert PDF user space to displayed page coordinates, including non-zero crop origins."""
    left, bottom, right, top = bounds
    x1, y1, x2, y2 = rect
    x0, r = (x1 - left) / (right - left), (x2 - left) / (right - left)
    t, b = (top - y2) / (top - bottom), (top - y1) / (top - bottom)
    if rotation == 90:
        x0, t, r, b = 1 - b, x0, 1 - t, r
    elif rotation == 180:
        x0, t, r, b = 1 - r, 1 - b, 1 - x0, 1 - t
    elif rotation == 270:
        x0, t, r, b = t, 1 - r, b, 1 - x0
    return (1000 * x0, 1000 * t, 1000 * r, 1000 * b)


def _diagonal_marks(text, raw, bounds, rotation):
    """Follow a complete diagonal PDF line that cannot be grouped into horizontal words.

    A mark alone is a review hint. Do not infer a revision, override a
    status cell or use the transparency of a watermark to decide authority.
    """
    import pypdfium2 as pdf

    pattern = re.compile(r"(?im)^[ \t]*(as[ -‐‑–]?(?:built|constructed))[ \t]*\r?$")
    for n, m in enumerate(pattern.finditer(raw)):
        if n >= 8:
            break
        if re.search(
            r"\b(?:not|void|proposed|draft|superseded|for|provide|submit)\s*$",
            raw[max(0, m.start() - 48) : m.start()],
            re.I,
        ) or re.match(
            r"\s*(?:required|only|request|superseded|void|cancelled|withdrawn|survey)\b",
            raw[m.end() : m.end() + 48],
            re.I,
        ):
            continue
        indices = [i for i in range(*m.span(1)) if raw[i].isalpha()]
        first = pdf.raw.FPDFText_GetCharAngle(text, indices[0])
        if not math.isfinite(first) or not 15 <= math.degrees(first) % 90 <= 75:
            continue
        glyphs = []
        for i in indices:
            if abs(pdf.raw.FPDFText_GetCharAngle(text, i) - first) > 0.04:
                break
            obj = pdf.raw.FPDFText_GetTextObject(text, i)
            if not obj or pdf.raw.FPDFTextObj_GetTextRenderMode(obj) in {
                pdf.raw.FPDF_TEXTRENDERMODE_CLIP,
                pdf.raw.FPDF_TEXTRENDERMODE_INVISIBLE,
            }:
                break
            try:
                box = transform(text.get_charbox(i), bounds, rotation)
            except pdf.PdfiumError:
                break
            if min(box) < 0 or max(box) > 1000 or box[3] - box[1] < 12:
                break
            glyphs.append(Word(raw[i], *box))
        if len(glyphs) != len(indices):
            continue
        dx, dy = glyphs[-1].cx - glyphs[0].cx, glyphs[-1].cy - glyphs[0].cy
        if min(abs(dx), abs(dy)) < 38 or any(
            (b.cx - a.cx) * dx <= 0 or (b.cy - a.cy) * dy <= 0 for a, b in zip(glyphs, glyphs[1:])
        ):
            continue
        mark = title_hit(
            "document_type", join(glyphs), "Diagonal as-built watermark", "layout", value="as-built"
        )
        yield {**mark, "separate_mark": True, "source_text": m[1]}


def _vertical_headers(text, raw, bounds, rotation):
    """Collect fully printed, upright-page schedule headers reading bottom-to-top."""
    import pypdfium2 as pdf

    if rotation:
        return
    pattern = r"(?i)(?<![\w-])(width|length|height|depth)\s*\(mm\)"
    for n, m in enumerate(re.finditer(pattern, raw)):
        if n >= 48:
            break
        if re.search(
            r"(?i)\b(?:x|minimum|maximum|min|max|nominal|clearance|mounting|post)\.?\s*$",
            raw[max(0, m.start() - 20) : m.start()],
        ):
            continue
        glyphs = []
        for j in range(*m.span()):
            if raw[j].isspace():
                continue
            angle = pdf.raw.FPDFText_GetCharAngle(text, j)
            if not math.isfinite(angle) or abs(math.degrees(angle) - 270) > 1:
                break
            obj = pdf.raw.FPDFText_GetTextObject(text, j)
            if not obj or pdf.raw.FPDFTextObj_GetTextRenderMode(obj) in {
                pdf.raw.FPDF_TEXTRENDERMODE_CLIP,
                pdf.raw.FPDF_TEXTRENDERMODE_INVISIBLE,
            }:
                break
            try:
                v = Word(raw[j], *transform(text.get_charbox(j, loose=True), bounds, rotation))
            except pdf.PdfiumError:
                break
            if (
                v.left < 0
                or v.bottom > 1000
                or v.right > 1000
                or v.top < 0
                or not 1 < v.right - v.left < 24
            ):
                break
            if glyphs and (
                abs(v.cx - glyphs[0].cx) > 1.5
                or not 0 < glyphs[-1].cy - v.cy < 2.6 * (v.right - v.left)
            ):
                break
            glyphs.append(v)
        else:
            if glyphs:
                yield m[1].lower(), join(glyphs, "")


def _profile_line(text, line, hidden, bounds, rotation):
    """PDFium sometimes groups a visible result with distant slope labels.

    Preserve only an entire, painted chainage/result line. Never bridge a
    gap within a figure or use the unpainted labels as numbers or units.
    """
    m = re.match(
        r" *AT CH\.? \d{1,6}(?:\.\d{1,3})?M = \d{1,3}(?:\.\d{1,3})?M(?= )",
        line[0],
        re.I,
    )
    if not m or len(line[0]) > 384:
        return False
    top = bottom = None
    for j, char in enumerate(line[0]):
        if char.isspace():
            continue
        i = line.start() + j
        if (j < m.end()) == (i in hidden):
            return False
        _, y, _, b = transform(text.get_charbox(i, loose=True), bounds, rotation)
        if not 0 <= y < b <= 1000:
            return False
        if j < m.end():
            top = y if top is None else min(top, y)
            bottom = b if bottom is None else max(bottom, b)
        elif top is None or not (b < top - 24 or y > bottom + 24):
            return False
    return True


def _isolated_minimum(text, raw, hidden, bounds, rotation, aspect):
    """Keep a complete, painted bridge caption at the end of a mixed PDF run.

    Some plotters put *all* the title fields and a distant bridge callout
    on one PDFium line. Only restore a self-contained two-line block to the
    horizontal dimension stream. No drawing number or issue can use it.
    """
    import pypdfium2 as pdf

    if len(raw) > 12000 or len(hidden) > 256:
        return []
    m = re.search(
        r"\b(Minimum Headroom(?: Clearance)? = [1-9]\d?\.\d{1,3}m) *\Z",
        raw.rstrip("\r\n"),
        re.I,
    )
    if not m:
        return []
    start = max(raw.rfind("\n", 0, m.start()), raw.rfind("\r", 0, m.start())) + 1
    if not any(start <= j < m.start() for j in hidden):
        return []
    if any(j >= m.start() for j in hidden):
        return []

    def letter(i):
        return Word(raw[i], *transform(text.get_charbox(i, loose=True), bounds, rotation))

    run = [letter(i) for i in range(*m.span(1)) if not raw[i].isspace()]
    first = run[0]
    h = first.height
    if not 2 < h < 14 or any(
        abs(c.cy - first.cy) > 0.14 * h or a.cx >= c.cx or c.left - a.right > 0.7 * h
        for a, c in zip(run, run[1:])
    ):
        return []
    heading = []
    for i, char in enumerate(raw):
        if char.isspace():
            continue
        c = letter(i)
        if (
            max(c.left - run[-1].right, first.left - c.right) > 5 * h
            or abs(c.cy - first.cy) > 3.5 * h
        ):
            continue
        obj = pdf.raw.FPDFText_GetTextObject(text, i)
        a = pdf.raw.FPDFText_GetCharAngle(text, i)
        if (
            i < start
            or i in hidden
            or not obj
            or pdf.raw.FPDFTextObj_GetTextRenderMode(obj) not in (0, 1, 2)
            or not math.isfinite(a)
            or abs(math.remainder(math.degrees(a) + rotation, 360)) > 1
            or not 0.85 < c.height / h < 1.15
            or not (0 < c.left < c.right < 1000 and 0 < c.top < c.bottom < 1000)
        ):
            return []
        if i < m.start():
            heading.append(c)
    if (
        not 7 <= len(heading) <= 48
        or abs(heading[0].left - first.left) > h / 3
        or any(not 0.9 < (first.cy - c.cy) / h < 1.65 for c in heading)
        or any(a.cx >= c.cx or c.left - a.right > 0.7 * h for a, c in zip(heading, heading[1:]))
    ):
        return []
    caption = " ".join(v.text for v in words_from_glyphs(heading, aspect))
    if re.search(
        r"\b(?:not|no|draft|approx\w*|var\w*|subject|add|less|omit|superseded)\b", caption, re.I
    ):
        return []
    if not re.fullmatch(r"(?:[a-z'-]+ ){1,5}(?:over|under|foot)?bridge", caption, re.I):
        return []
    return heading + run


def _glyphs(
    page,
    watermarks=None,
    columns=None,
    title_spaces=None,
    horizontal=None,
    oblique=None,
    upright=None,
    issues=None,
    search_spots=None,
    detail_areas=None,
    profile_bands=None,
    vertical_areas=None,
    painted_title=None,
    raster_sections=None,
    panel_hints=None,
):
    import pypdfium2 as pdf

    bounds = page.get_bbox()
    rotation = page.get_rotation()
    chars = []
    with closing(page.get_textpage()) as text:
        if text.count_chars() > MAX_GLYPHS:
            raise ValueError("Too many glyphs")
        raw = "".join(chr(pdf.raw.FPDFText_GetUnicode(text, i)) for i in range(text.count_chars()))
        if issues is not None:
            # Keep the original character indices for PDFium. An invisible or
            # clip-only text object is not a painted caption, number or mark.
            # The independent, flattened form reader still needs a warning.
            hidden = [
                i
                for i, char in enumerate(raw)
                if not char.isspace()
                and (obj := pdf.raw.FPDFText_GetTextObject(text, i))
                and pdf.raw.FPDFTextObj_GetTextRenderMode(obj) in (3, 7)
            ]
            if hidden:
                issues.append("verify_image_text")
                if panel_hints is not None:
                    from . import mixed_panels

                    try:
                        panel_hints.update(
                            mixed_panels.locate(text, raw, hidden, bounds, rotation, transform)
                        )
                    except (ValueError, pdf.PdfiumError):
                        panel_hints.clear()
                if (
                    painted_title is not None
                    and len(hidden) < sum(not s.isspace() for s in raw)
                    and re.search(r"\bOriginator\b", raw, re.I)
                    and re.search(r"\bSuitability\b", raw, re.I)
                ):
                    from . import sheet_reference

                    try:
                        painted_title.extend(
                            sheet_reference.painted_corner(
                                text, raw, hidden, bounds, rotation, transform
                            )
                        )
                    except pdf.PdfiumError:
                        painted_title.clear()
                if profile_bands is not None:
                    from . import profile_ink

                    profile_bands.extend(
                        profile_ink.areas(text, raw, hidden, bounds, rotation, transform)
                    )
                if search_spots is not None and len(hidden) == sum(not s.isspace() for s in raw):
                    from . import outlined_notes

                    if raster_sections is not None:
                        from . import raster_sections as scanned

                        try:
                            if hints := scanned.locate(text, raw, bounds, rotation, transform):
                                raster_sections.append(hints)
                        except pdf.PdfiumError:
                            pass

                    if vertical_areas is not None:
                        from . import profile_vertical

                        vertical_areas.extend(
                            profile_vertical.areas(text, raw, bounds, rotation, transform)
                        )
                    search_spots.extend(
                        outlined_notes.locations(text, raw, bounds, rotation, transform)
                    )
                    if detail_areas is not None:
                        detail_areas.extend(
                            outlined_notes.areas(text, raw, bounds, rotation, transform)
                        )
                # In a mixed run, removing only a digit or a negative prefix
                # could create a different number or status. Suppress that row.
                remove = set(hidden)
                if horizontal is not None:
                    try:
                        w, h = page.get_size()
                        horizontal.extend(
                            _isolated_minimum(text, raw, remove, bounds, rotation, h / w)
                        )
                    except pdf.PdfiumError:
                        pass
                for line in re.finditer(r"[^\n\r]+", raw):
                    if any(i in remove for i in range(line.start(), line.end())):
                        try:
                            if _profile_line(text, line, remove, bounds, rotation):
                                continue
                        except pdf.PdfiumError:
                            pass
                        remove.update(range(line.start(), line.end()))
                raw = "".join(" " if i in remove else s for i, s in enumerate(raw))
        if watermarks is not None:
            watermarks.extend(_diagonal_marks(text, raw, bounds, rotation))
        if columns is not None:
            columns.extend(_vertical_headers(text, raw, bounds, rotation))
        if oblique is not None:
            width, height = page.get_size()
            oblique.extend(
                bridge_sections.oriented(text, raw, bounds, rotation, transform, height / width)
            )
        if title_spaces is not None:
            # Loose glyph boxes can swallow a real space. Retain it only
            # for a short printed prefix and its serial, in the title area.
            for m in re.finditer(r"(?<!\w)([A-Z]{2,4}) ([0-9]{3,6})(?!\w)", raw):
                i = m.end(1)
                if len(title_spaces) >= 50:
                    break
                if pdf.raw.FPDFText_IsGenerated(text, i) != 0:
                    continue
                try:
                    x, y, r, b = transform(text.get_charbox(i, loose=True), bounds, rotation)
                except pdf.PdfiumError:
                    continue
                if 430 <= x < r < 1001 and 530 <= y < b < 1001 and 1 < b - y < 70:
                    title_spaces.append(Word(m[0], x, y, r, b))
        for i, char in enumerate(raw):
            if not char.isprintable() or char.isspace():
                continue
            try:
                x, y, r, b = transform(text.get_charbox(i, loose=True), bounds, rotation)
            except pdf.PdfiumError:
                continue
            if -1 <= x < r <= 1001 and -1 <= y < b <= 1001 and b - y < 70:
                chars.append(Word(char, x, y, r, b))
                if horizontal is not None:
                    # A diagonal spot level can pass through the loose box of
                    # a horizontal dimension and contribute a plausible digit.
                    # Keep the untouched stream for title and status context.
                    a = pdf.raw.FPDFText_GetCharAngle(text, i)
                    if (
                        math.isfinite(a)
                        and abs(math.remainder(math.degrees(a) + rotation, 360)) <= 2
                    ):
                        horizontal.append(chars[-1])
                    elif upright is not None and math.isfinite(a):
                        # Assemble vertical words in their reading direction.
                        # Labels can be separate runs in arbitrary PDF order.
                        direction = math.remainder(math.degrees(a) + rotation, 360)
                        if abs(direction + 90) <= 2:
                            upright[270].append(Word(char, 1000 - b, x, 1000 - y, r))
                        elif abs(direction - 90) <= 2:
                            upright[90].append(Word(char, y, 1000 - r, b, 1000 - x))
    w, h = page.get_size()
    return chars, h / w


def region(source, rect, edge=6000):
    """Render only the requested crop. Never rasterise a sheet at its native physical scale."""
    x0, t, r, b = (v / 1000 for v in rect)
    if not (0 <= x0 < r <= 1 and 0 <= t < b <= 1):
        raise ValueError("Outside page")
    if edge**2 * (r - x0) * (b - t) > 5_000_000:
        raise ValueError("Crop too large")
    if isinstance(source, Image.Image):
        w, h = source.size
        patch = source.crop((round(x0 * w), round(t * h), round(r * w), round(b * h))).convert("L")
        scale = edge / max(w, h)
        return patch.resize((max(1, int(scale * w * (r - x0))), max(1, int(scale * h * (b - t)))))
    w, h = source.get_size()
    if not (1 < w < 100000 and 1 < h < 100000) or not 0.12 < w / h < 9:
        raise ValueError("Unsupported page")
    with closing(
        source.render(
            scale=edge / max(w, h),
            crop=(x0 * w, (1 - b) * h, (1 - r) * w, t * h),
            grayscale=True,
            may_draw_forms=False,
            draw_annots=True,
        )
    ) as bmp:
        return bmp.to_pil().copy()


class _TimeLimit(ValueError):
    """Stop optional OCR without discarding completed, independent checks."""


class _DenseArea(ValueError):
    """The text count in a crop exceeds the per-area budget."""


def _time_left(started):
    wall, cpu = started
    left = 19 - (time.monotonic() - wall)
    if os.name == "posix":
        left = min(left, 12 - (time.process_time() - cpu))
    return left


class _OCRSession:
    """Give all crops in a pack one budget inside the worker's hard limits."""

    def __init__(self, engine, started):
        self.engine = engine
        self.started = started
        self.stopped = False

    def read(self, img, mode):
        # Leave time for layout, evidence mapping and returning the result.
        left = _time_left(self.started)
        if self.stopped or left < 0.15:
            self.stopped = True
            raise _TimeLimit("OCR budget exhausted")
        api = self.engine
        api.SetPageSegMode(mode)
        api.SetImage(img)
        api.SetSourceResolution(250)
        if not api.Recognize(timeout=int(1000 * left)):
            # Fetching TSV after cancellation would retry without a deadline.
            self.stopped = True
            raise _TimeLimit("OCR interrupted")
        return api.GetTSVText(0)


def tess_words(api, img, rect, mode=11):
    x0, t, r, b = rect
    sx, sy = (r - x0) / img.width, (b - t) / img.height
    if mode == 11 and img.mode == "L" and img.width * img.height > 250_000:
        # Sparse OCR can turn mottled copier paper into hundreds of
        # plausible words. Whiten only noisy, light backgrounds without
        # a significant dark stroke. Faded pages are enhanced upstream.
        counts = img.histogram()
        size = img.width * img.height
        if (
            sum(counts[224:249]) > 0.20 * size
            and sum(counts[:145]) < 0.001 * size
            and sum(counts[:200]) < 0.015 * size
        ):
            img = img.point([min(255, round(n * 255 / 207)) for n in range(256)])
    result = []
    for line in api.read(img, mode).splitlines():
        cols = line.split("\t")
        if len(cols) != 12 or cols[0] != "5" or not (0 < len(cols[-1]) <= 100):
            continue
        x, y, w, h = map(int, cols[6:10])
        if w > 0 and h > 0:
            result.append(
                Word(
                    cols[-1],
                    x0 + x * sx,
                    t + y * sy,
                    x0 + (x + w) * sx,
                    t + (y + h) * sy,
                    round(float(cols[10])),
                )
            )
        if len(result) >= 1000:
            raise _DenseArea("Dense OCR area")
    return result


def enhance(img, *, light_paper=False):
    """Flatten a varying paper background, stretching faint ink without binary thresholding."""
    # Ignore dark edge strips and isolated dirt only when estimating the
    # paper level. Keep the actual ink in the OCR input, including black
    # additions or cancellation stamps on a pale scan.
    if light_paper:
        paper = img.point([max(224, i) for i in range(256)])
        paper.thumbnail((960, 960), Image.Resampling.BOX)
        # Close fine strokes in the paper estimate. The matching minimum
        # prevents a bright band around a shadow edge on folded sheets.
        paper = paper.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))
    else:
        paper = img.copy()
        paper.thumbnail((65, 65))
        paper = paper.filter(ImageFilter.MaxFilter(5))
    paper = paper.resize(img.size, Image.Resampling.BILINEAR)
    grey = ImageChops.subtract(img, paper, offset=255)
    # A very small fraction of dust must not consume the entire contrast range.
    counts = grey.histogram()
    ink = 0
    floor = 215 if light_paper else 0
    for level, freq in enumerate(counts[floor:], floor):
        ink += freq
        if ink > grey.width * grey.height * 0.001:
            break
    lo = min(level, 249)
    white = 254 if light_paper else 255
    return grey.point([min(255, max(0, round(255 * (i - lo) / (white - lo)))) for i in range(256)])


def deskew(img, *, full_page=False):
    """Find a near-horizontal ruling using projection sharpness in a small copy."""
    small = ImageOps.invert(img)
    small.thumbnail((940, 940) if full_page else (640, 360))
    if min(small.size) < 35:
        return 0

    def score(angle):
        sample = small.rotate(angle, resample=Image.Resampling.BILINEAR)
        rows = sample.resize((1, sample.height), Image.Resampling.BOX).tobytes()
        if full_page:
            # Differences between adjacent projections emphasise ruled borders.
            # On a dense map, total row darkness barely changes when rotated.
            cols = sample.resize((sample.width, 1), Image.Resampling.BOX).tobytes()
            return sum(
                (a - b) ** 2 for data in (rows[3:-3], cols[3:-3]) for a, b in zip(data, data[1:])
            )
        return sum(v * v for v in rows[3:-3])

    initial = score(0)
    if not initial:
        return 0
    strongest = max(range(-6, 7), key=lambda x: score(x / 2)) / 2
    if not strongest or score(strongest) < initial * (1.35 if full_page else 1.09):
        return 0
    return max(
        [strongest + i / 10 for i in (-2, -1, 0, 1, 2) if abs(strongest + i / 10) <= 3], key=score
    )


def restore_box(box, rect, size, angle):
    """Enclose all corners on the unmodified image, even for a non-square crop."""
    x, y, r, b = box
    left, t, u, v = rect
    sx, sy = (u - left) / size[0], (v - t) / size[1]
    cx, cy = (u + left) / 2, (t + v) / 2
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    pts = [
        (cx + (a - cx) * ca - (z - cy) * sa * sx / sy, cy + (z - cy) * ca + (a - cx) * sa * sy / sx)
        for a in (x, r)
        for z in (y, b)
    ]
    xs, ys = zip(*pts)
    return [
        max(0, min(999, math.floor(min(xs)))),
        max(0, min(999, math.floor(min(ys)))),
        min(1000, max(1, math.ceil(max(xs)))),
        min(1000, max(1, math.ceil(max(ys)))),
    ]


PAGE = (0, 0, 1000, 1000)


def _isolated_dust(image):
    """Reduce scattered, single-pixel dirt on a uniformly pale original.

    Never median-filter the lettering. Retain marks with any neighbouring
    ink and do nothing for sparse punctuation, lines, or clusters.
    """
    n = image.width * image.height
    dark = sum(image.histogram()[:120])
    if not 0.0005 * n < dark < 0.007 * n or n < 1_000_000:
        return image
    # Protect nearby letters and decimal points, including very pale
    # strokes. A true isolated speck differs sharply from its neighbours.
    background = image.point([max(224, i) for i in range(256)])
    background = background.filter(ImageFilter.BoxBlur(5))
    ink = ImageChops.subtract(background, image).point([0] * 4 + [1] * 252)
    neighbourhood = ink.filter(ImageFilter.Kernel((5, 5), (1,) * 12 + (0,) + (1,) * 12, scale=1))
    single = ImageChops.multiply(
        neighbourhood.point([255] + [0] * 255), image.point([255] * 120 + [0] * 136)
    )
    if single.histogram()[255] < max(800, dark * 0.80):
        return image
    # Nearly all dark pixels are isolated. Require noise across the
    # sheet, not a small patch such as a dotted convention in a key.
    zones = single.resize((10, 10), Image.Resampling.BOX)
    if sum(v > 0 for v in zones.tobytes()) < 18:
        return image
    # Protect single dark punctuation near the remaining ink. Dilation
    # runs only on the working copy. The source and previews stay untouched.
    marks = ImageChops.subtract(ink, single).point([0] + [255] * 255)
    mask = ImageChops.subtract(
        single, marks.filter(ImageFilter.BoxBlur(5)).point([0] + [255] * 255)
    )
    del neighbourhood, ink, marks, background
    clean = image.copy()
    clean.paste(255, mask=mask)
    return clean


def _prepare_scan(source):
    """Recover faint ink before discarding seemingly empty title or detail crops."""
    if isinstance(source, Image.Image):
        # Avoid a second full-size allocation for large, high-contrast originals.
        if source.mode == "1":
            return source, 0, False
        scale = min(1, 1200 / max(source.size))
        small = source.resize(
            tuple(max(1, round(n * scale)) for n in source.size), Image.Resampling.BOX
        )
        small = small.convert("L")
    else:
        small = region(source, PAGE, 1200)
    counts = small.histogram()
    lo, hi = small.getextrema()
    if lo == hi:
        return source, 0, False
    dark = sum(counts[:185])
    area = small.width * small.height
    faint = hi > 200 and dark < area * 0.0005
    # A black copier rim can dominate the histogram of an almost white
    # sheet. A few dark marks outside the rim must not hide faded ink.
    light_paper = False
    if hi >= 222 and min(small.size) > 100 and dark < 0.10 * area:
        x, y = small.width // 28, small.height // 28
        inside = small.crop((x, y, small.width - x, small.height - y)).histogram()
        ink = sum(inside[:185])
        if ink < 0.003 * sum(inside) and sum(inside[218:]) > 0.986 * sum(inside):
            light_paper = not faint or (hi - lo > 55 and sum(counts[:220]) > 0.001 * area)
            faint = True
    # The preview may have lost a few very fine lines. Check the source
    # histogram as well before adjusting a TIFF.
    if isinstance(source, Image.Image) and source.mode in {"L", "1"}:
        ink, paper = source.getextrema()
        faint = faint or 170 < ink < paper and paper >= 210
    if not faint:
        return source, 0, False
    if isinstance(source, Image.Image):
        if source.width * source.height > 16_000_000:
            # Reduce first, including for 3-channel TIFFs. Keep a single
            # bounded working image at the same aspect as the original.
            factor = min(
                4350 / max(source.size), (15_500_000 / (source.width * source.height)) ** 0.5
            )
            size = tuple(round(n * factor) for n in source.size)
            patch = source.resize(size, Image.Resampling.BOX).convert("L")
        else:
            patch = source.convert("L")
    else:
        patch = _scan_image(source)
    # The full-resolution image can contain dark specks that disappear
    # from a small preview. They should not set the white/black points.
    light_paper = light_paper or (
        patch.getextrema()[0] < 130
        and sum(patch.histogram()[:160]) > 0.001 * patch.width * patch.height
    )
    adjusted = enhance(_isolated_dust(patch), light_paper=True) if light_paper else enhance(patch)
    guide = adjusted
    if light_paper:
        # Estimate tilt on the interior to avoid locking onto the page
        # edges. The original frame is retained when applying the angle.
        x, y = adjusted.width // 28, adjusted.height // 28
        guide = adjusted.crop((x, y, adjusted.width - x, adjusted.height - y))
    angle = deskew(guide, full_page=True)
    if angle:
        adjusted = adjusted.rotate(angle, Image.Resampling.BICUBIC, fillcolor=255)
    return adjusted, angle, True


def _scan_image(page):
    """Render a bounded working copy for a faded image-only PDF."""
    raster = isinstance(page, Image.Image)
    w, h = page.size if raster else page.get_size()
    scale = min(4350 / max(w, h), (15_500_000 / (w * h)) ** 0.5)
    if raster:
        return page.convert("L").resize((max(1, round(w * scale)), max(1, round(h * scale))))
    with closing(
        page.render(scale=scale, grayscale=True, may_draw_forms=False, draw_annots=True)
    ) as bmp:
        return bmp.to_pil().copy()


def _original(item, size, angle):
    """Restore the figure, its label, note and witnesses to the original page."""
    if item["method"] != "ocr":
        return
    item["contrast_adjusted"] = True
    if not angle:
        return
    item["page_deskew_degrees"] = angle
    for k in ("bbox", "line_bbox", "label_bbox"):
        if k in item:
            item[k] = restore_box(item[k], PAGE, size, angle)
    for k in ("unit_note", "record_note", "issue_cell"):
        if k in item and item[k].get("method", "ocr") == "ocr":
            item[k] = {**item[k], "bbox": restore_box(item[k]["bbox"], PAGE, size, angle)}


def _map_mark(item, mapping):
    item["bbox"] = mapping(item["bbox"])
    for field in ("record_note", "issue_cell"):
        if field in item:
            note = item[field]
            item[field] = {**note, "bbox": mapping(note["bbox"])}


def _footer_pair(words, stamps):
    """A degraded, stamped title cell may retain the large codes but lose the fine headings.

    Restrict this fallback to one isolated, structured number aligned with one
    revision beneath an explicit stamp. Require confirmation on a second pass.
    """
    if not stamps:
        return []
    codes = [
        w
        for w in words
        if w.left > 715
        and 845 < w.cy < 984
        and reliable(w, 80)
        and drawing_number(w.text)
        and re.fullmatch(r"[A-Z0-9_]{2,16}(?:-[A-Z0-9_]{1,18}){0,6}-\d{3,7}", w.text)
        and not ambiguous_ocr_number(w.text)
    ]
    if len(codes) != 1:
        return []
    code = codes[0]
    # A split prefix can leave a convincing but incomplete serial on two
    # different passes. Require clear space to the left of the number.
    if any(
        w is not code
        and w.token
        and -2 <= code.left - w.right < max(3, code.height * 0.85)
        and abs(w.cy - code.cy) <= 0.65 * max(code.height, w.height)
        for w in words
    ):
        return []
    short = code.text.count("-") == 1
    if short and not (
        re.fullmatch(r"[A-Z]{2,8}-\d{3,7}", code.text)
        and any(
            w.token == "NUMBER"
            and reliable(w, 65)
            and code.left <= w.left <= code.right
            and 0 < code.cy - w.cy < 24
            for w in words
        )
    ):
        return []
    stamps = [
        v
        for v in stamps
        if 6 < code.cy - v["bbox"][3] < (145 if short else 65)
        and code.left - 5 <= v["bbox"][0] <= code.right + (4 if short else 40)
    ]
    if not stamps:
        return []
    result = [title_hit("drawing_id", code, "Stamped title cell", "ocr")]
    values = [
        w
        for w in words
        if w.left > code.right
        and w.left > 905
        and abs(w.cy - code.cy) < 0.55 * max(w.height, code.height)
        and reliable(w, 80)
        and revision(w.text)
        and (
            re.fullmatch(r"[A-Z]|\d\d|[A-Z]\d\d", w.text)
            or (
                w.text == "AB"
                and code.text.count("-") == 6
                and any(
                    v.text == code.text.split("-")[0]
                    and reliable(v, 85)
                    and 15 < code.cy - v.cy < 65
                    and code.left < v.cx < code.right
                    for v in words
                )
            )
        )
    ]
    if len(values) == 1:
        result.append(title_hit("revision", values[0], "Stamped title cell", "ocr"))
    return result


def _safe_stamps(reads, issues):
    """If any crop contains choices, keep only a distinct record mark."""
    if "check_status_options" not in issues:
        return reads
    return [h for h in reads if h["key"] != "document_type" or h.get("separate_mark")]


def _grey_overprint(source, api, status):
    """Locate a large grey overprint only alongside explicit, independent status text."""
    x, y, r, b = status["bbox"]
    rect = max(0, x - 60), max(0, y - 80), min(1000, r + 78), min(1000, b + 55)
    if (rect[2] - rect[0]) * (rect[3] - rect[1]) > 95_000:
        return
    images = []
    for edge in (6000, 4350):
        image = region(source, rect, edge)
        hist = image.histogram()
        shade = max(range(95, 225), key=hist.__getitem__)
        if hist[shade] < 0.014 * sum(hist):
            return
        # Isolate the ink of the overprint behind black table rules.
        image = image.point(lambda p: 0 if abs(p - shade) <= 7 else 255)
        words = tess_words(api, image, rect)
        matches = [
            h
            for h in _in_context(status_hits(words, anchors(words)[2], "ocr"), rect)
            if h["confidence"] >= 85
            and h["bbox"][3] - h["bbox"][1] > max(12, b - y + 4)
            and h["bbox"][0] < r
            and h["bbox"][2] > x
            and h["bbox"][3] < y
        ]
        if len(matches) != 1 or status_warnings(words):
            return
        images.append(matches[0])
    if _same_hit(*images, tolerance=7):
        return {**images[0], "label": "Grey as-built overprint", "separate_mark": True}


def _sheet_row(source, api):
    """Confirm the complete sheet number twice within a labelled footer."""
    row = (783, 890, 990, 994)
    readings = []
    for edge in (3350, 3450, 4400, 5100):
        candidates = printed_codes.sheet_row(tess_words(api, region(source, row, edge), row))
        if candidates:
            readings.append(candidates)
        if len(readings) >= 2 and all(len(v) == 2 for v in readings):
            break
    if len(readings) < 2:
        return []
    found = []
    for key in ("drawing_id", "revision"):
        values = [v for group in readings for v in group if v["key"] == key]
        if len(values) < 2 or not all(_same_hit(values[0], v, 6) for v in values):
            break
        if max(v["confidence"] for v in values) < 80:
            break
        found.append(min(values, key=lambda v: v["confidence"]))
    return found


def _inset_code(words):
    """Read a seven-part, two-line number with all six printed dividers.

    At small scales the component headings can be too faint to recognise.
    Require an independent Number heading, aligned row ends and a separate
    adjacent revision cell. The caller repeats both reads at another scale.
    """
    if not 16 <= len(words) <= 160:
        return
    starts = [
        w
        for w in words
        if re.fullmatch(r"[A-Z]{1,4}\d{4,8}", w.text)
        and w.left > 490
        and w.cy > 600
        and reliable(w, 82)
    ]
    if len(starts) != 1:
        return
    first = starts[0]
    h = first.height
    if not 2.5 <= h <= 15 or not any(
        v.token == "NUMBER"
        and reliable(v, 85)
        and 1.45 * h < first.cy - v.cy < 3.6 * h
        and -4 * h < v.left - first.left < h
        for v in words
    ):
        return
    if any(
        v.token and -0.25 * h <= first.left - v.right < 2.5 * h and abs(first.cy - v.cy) < 0.5 * h
        for v in words
    ):
        return

    # Keep hyphens even though their boxes are much shorter than letters.
    def sequence(y):
        return sorted(
            (
                v
                for v in words
                if first.left - h < v.cx < first.left + 24 * h
                and abs(v.cy - y) < 0.55 * h
                and v.text != "|"
            ),
            key=lambda v: v.left,
        )

    top = sequence(first.cy)
    lower = [
        v for v in words if abs(v.left - first.left) < h and 1.1 * h < v.cy - first.cy < 2.5 * h
    ]
    if len(top) != 7 or len(lower) != 1 or top[0] is not first:
        return
    bottom = sequence(lower[0].cy)
    if len(bottom) != 8 or bottom[0] is not lower[0]:
        return
    heading, issue = top.pop(), bottom.pop()
    if not (
        heading.token == "REVISION"
        and reliable(heading, 70)
        and abs(heading.cx - issue.cx) < 2 * h
        and 1.2 * h < heading.left - top[-1].right < 8 * h
        and 1.2 * h < issue.left - bottom[-1].right < 9 * h
        and re.fullmatch(r"[A-Z]\d{2,3}", issue.text)
        and reliable(issue, 72)
        and 0.7 * h < issue.height < 1.8 * h
    ):
        return
    for row in [top, bottom]:
        if any(v.text != "-" for v in row[1::2]) or any(
            not -0.2 * h < b.left - a.right < 1.35 * h for a, b in zip(row, row[1:])
        ):
            return
    parts = top[::2] + bottom[::2]
    if any(not reliable(v, 45) or not 0.65 * h < v.height < 1.6 * h for v in parts):
        return
    code = join(parts, "-")
    if not re.fullmatch(
        r"[A-Z]{1,4}\d{4,8}-[A-Z0-9]{2,8}-[A-Z0-9]{1,8}-[A-Z0-9_]{1,16}-"
        r"[A-Z]{2}-[A-Z]{1,3}-\d{3,7}",
        code.text,
    ) or ambiguous_ocr_number(code.text):
        return
    return (
        title_hit("drawing_id", code, "Inset drawing number", "ocr"),
        title_hit("revision", issue, "Inset revision", "ocr"),
        parts,
    )


def _inset_fields(source, api, frame):
    x, y, r, b = frame
    box = (round(r - (r - x) * 0.18), round(b - (b - y) * 0.106), r, b)
    readings = []
    for edge, blur in ((9400, 0.8), (8500, 0)):
        image = region(source, box, edge)
        if blur:
            image = image.filter(ImageFilter.GaussianBlur(blur))
        words = tess_words(api, image, box)
        result = _inset_code(words)
        if not result:
            return [], []
        if readings and not all(_same_hit(a, b, 2) for a, b in zip(readings[0][:2], result[:2])):
            return [], ["check_ocr_conflict"]
        readings.append(result)
    a, b = readings
    if max(a[1]["confidence"], b[1]["confidence"]) < 85 or any(
        max(i.confidence, j.confidence) < 74 for i, j in zip(a[2], b[2])
    ):
        return [], []
    return [
        {**hit, "confidence": min(hit["confidence"], other["confidence"]), "pass": "table"}
        for hit, other in zip(a[:2], b[:2])
    ], []


def _inset_record(source, api, frame, hints):
    fields, warnings = _inset_fields(source, api, frame)
    marks, flags = _inset_status(source, api, frame, hints)
    return fields + marks, warnings + flags


def _inset_title(source, api, frame):
    r, b = frame[2:]
    rect = (r - 158, b - 142, r, b)
    readings = []
    for edge in (2540, 3030):
        image = region(source, rect, edge)
        words = tess_words(api, image, rect)
        if status_warnings(words):
            return
        label = stamp_cells.inset_title(image, rect, words, _rulings(image, 0.60))
        if not label:
            return
        entry = title_hit(
            "document_type", label, "As-built drawing title in inset", "ocr", value="as-built"
        )
        entry["source_text"] = label.text
        readings.append(entry)
    if _same_hit(*readings, 3):
        return min(readings, key=lambda v: v["confidence"])


def _inset_status(source, api, frame, hints):
    """A drawing embedded in a report may contain an unlabelled mark at a smaller scale."""
    x, y, r, b = frame
    # Where the separate office mark at the top left and the labelled
    # status at the foot both explicitly agree, retain both locations.
    if (r - x) * (b - y) >= 380_000:
        pair = _inset_pair(source, api, frame)
        if pair:
            return pair, []
    rect = round(r - (r - x) * 0.38), round(b - (b - y) * 0.23), r, b
    matches = []
    flags = []
    for edge in (4850, 5530):
        words = tess_words(api, region(source, rect, edge), rect)
        flags.extend(status_warnings(words))
        if flags:
            break
        marks = []
        for row in lines(words):
            for first, second in zip(row, row[1:]):
                if first.text.upper() != "AS" or second.text.upper() != "BUILT":
                    continue
                w = join([first, second])
                if (
                    w.height >= 3.5
                    and reliable(w, 90)
                    and 0 < second.left - first.right < w.height
                    and w.top - rect[1] >= 12
                    and b - w.bottom >= 20
                    and w.left - rect[0] >= 35
                    and r - w.right >= 25
                    and not any(
                        q not in (first, second)
                        and q.token
                        and w.left - 19 < q.cx < w.right + 19
                        and abs(q.cy - w.cy) < 1.6 * w.height
                        for q in words
                    )
                ):
                    marks.append(w)
        if len(marks) != 1:
            break
        matches.append(marks[0])
    # A small 'as built' on an inset with an unreadable suitability label
    # could be in a history table. Keep it only as a pointer for review.
    if (
        len(matches) == 2
        and abs(matches[0].cx - matches[1].cx) < 2
        and abs(matches[0].cy - matches[1].cy) < 2
    ):
        hints.append(
            {
                "method": "ocr",
                "bbox": title_hit("document_type", matches[0], "Inset", "ocr")["bbox"],
                "confidence": min(m.confidence for m in matches),
                "review_required": True,
                "label": "Small as-built wording in an embedded drawing",
            }
        )
    return [], sorted(set(flags))


def _inset_pair(source, api, frame):
    x, y, r, b = frame
    regions = [
        (x, y, round(x + (r - x) * 0.4), round(y + (b - y) * 0.17)),
        (round(r - (r - x) * 0.33), round(b - (b - y) * 0.23), r, b),
    ]
    values = []
    for index, rect in enumerate(regions):
        ws = tess_words(api, region(source, rect, 7100), rect)
        if status_warnings(ws):
            return
        found = []
        for row in lines(ws):
            for i in range(len(row) - 2):
                group = row[i : i + 3]
                if [v.text.upper() for v in group] != ["AS", "BUILT", "DRAWING"]:
                    continue
                mark = join(group)
                if not reliable(mark, 87) or mark.height < 3:
                    continue
                if any(not 0 <= v.left - u.right < mark.height for u, v in zip(group, group[1:])):
                    continue
                if any(
                    v.token
                    and v not in group
                    and mark.left - 2.0 * mark.height < v.cx < mark.right + 2.0 * mark.height
                    and abs(v.cy - mark.cy) < 0.74 * mark.height
                    for v in ws
                ):
                    continue
                if any(
                    v.token
                    in {
                        "NOT",
                        "VOID",
                        "FOR",
                        "REQUIRED",
                        "DRAFT",
                        "EXAMPLE",
                        "CANCELLED",
                        "PROVIDE",
                        "SUPERSEDED",
                        "PRELIMINARY",
                        "PROPOSED",
                        "PLEASE",
                        "REQUEST",
                        "SUBMIT",
                    }
                    and mark.left - 30 < v.cx < mark.right + 30
                    and abs(v.cy - mark.cy) < 3 * mark.height
                    for v in ws
                ):
                    continue
                if index and not any(
                    v.token == "STATUS"
                    and reliable(v, 83)
                    and 0 < mark.cy - v.cy < 2.4 * mark.height
                    and abs(v.cx - mark.cx) < 28
                    for v in ws
                ):
                    continue
                if min(mark.left - rect[0], rect[2] - mark.right) < 9 or mark.top - rect[1] < 9:
                    continue
                found.append(mark)
        if len(found) != 1:
            return
        h = title_hit(
            "document_type",
            found[0],
            "Inset drawing status" if index else "Inset as-built stamp",
            "ocr",
            value="as-built",
        )
        values.append(
            {**h, "pass": "stamp", "source_text": found[0].text, "separate_mark": not index}
        )
    return values


def _repeated_mark(page, api, box, edges, read, warnings):
    verified = []
    for edge in edges:
        ws = tess_words(api, region(page, box, edge), box)
        warnings.extend(status_warnings(ws))
        if any(w.token == "DRAFT" and reliable(w, 85) for w in ws):
            warnings.append("check_draft_text")
        if not (mark := read(ws)):
            return
        verified.append(mark)
    if _same_hit(*verified) and max(v["confidence"] for v in verified) >= 81:
        return min(verified, key=lambda v: v["confidence"])


def _outlined_status(page, api):
    """Read the visible corner when text elsewhere hides an outlined title."""
    rect = (825, 839, 1000, 995)
    patch = region(page, rect, 7300)
    if patch.getextrema()[0] >= 244:
        return [], []
    words = tess_words(api, patch, rect)
    labels = [
        v
        for v in anchors(words)[2]
        if v.token in {"STATUS", "SUITABILITY", "STAGE"} and reliable(v, 85)
    ]
    warnings = scan_warnings(words)
    titles = []
    if any(
        w.token in {"DRAWINGNO", "DRAWINGNUMBER", "DWGNO", "DRGNO"} and reliable(w, 85)
        for w in anchors(words)[0]
    ):
        # Only keep a number that repeats, in full, in a wider context.
        initial = _in_context(recognise(words, "ocr"), rect)
        if any(h["key"] == "drawing_id" and h["confidence"] >= 85 for h in initial):
            wide = (760, 820, 1000, 1000)
            other = tess_words(api, region(page, wide, 6000), wide)
            warnings.extend(scan_warnings(other))
            repeated = recognise(other, "ocr")
            for item in initial:
                k = item["key"]
                if k == "document_type" or item["confidence"] < 80:
                    continue
                if k == "drawing_id" and (
                    ambiguous_ocr_number(item["value"]) or item["bbox"][0] < rect[0] + 6
                ):
                    continue
                if k == "revision" and "check_ocr_revision" in warnings:
                    continue
                vals = [h for h in repeated if h["key"] == k]
                if len(vals) == 1 and vals[0]["confidence"] >= 80 and _same_hit(item, vals[0]):
                    titles.append({**item, "pass": "outline"})
            if not any(h["key"] == "drawing_id" for h in titles):
                titles.clear()
    if not labels:
        # A clipped outlined heading can span the boundary of the corner.
        # Confirm the entire title row, including the nearby number label.
        tokens = {w.token for w in words}
        mark = None
        if "DRAWING" in tokens and "NUMBER" in tokens and not warnings:
            mark = _repeated_mark(
                page, api, (704, 820, 999, 994), (3900, 4600), stamps.outlined_title, warnings
            )
        elif {"PROJECT", "DRAWING", "REVISION", "NO"} <= tokens and not warnings:
            mark = _repeated_mark(
                page, api, (400, 861, 689, 995), (3600, 4600), stamps.stacked_title, warnings
            )
        if mark:
            titles.append(mark)
        return titles, warnings
    items = _in_context(status_hits(words, labels, "ocr"), rect)
    return titles + [
        {**item, "pass": "outline"}
        for item in _safe_stamps(items, warnings)
        if item["confidence"] >= 85
        and any(
            0 < item["bbox"][0] - v.left < 65 and -v.height < item["bbox"][1] - v.cy < 16
            for v in labels
        )
    ], warnings


def _same_hit(a, b, tolerance=4):
    return (
        a["key"] == b["key"]
        and a["value"] == b["value"]
        and max(abs(x - y) for x, y in zip(a["bbox"], b["bbox"])) <= tolerance
    )


def _divided_pair(words):
    """A compact seven-part code and issue may survive where tiny headers do not.

    Require a visible divider, an aligned issue, and independent repeat
    readings. Never split off the trailing component as a revision.
    """
    codes = [
        w
        for w in words
        if w.left > 620
        and 845 < w.cy < 985
        and reliable(w, 85)
        and re.fullmatch(r"[A-Z0-9]{3,10}-(?:[A-Z0-9_]{1,14}-){5}\d{4,7}", w.text)
        and not ambiguous_ocr_number(w.text)
    ]
    if len(codes) != 1:
        return []
    code = codes[0]
    if any(
        w.token
        and abs(w.cy - code.cy) < 0.55 * code.height
        and -2 < code.left - w.right < max(9, 1.5 * code.height)
        for w in words
    ):
        return []
    issues = [
        w
        for w in words
        if 0 < w.left - code.right < 35
        and w.left > 865
        and reliable(w, 85)
        and abs(w.cy - code.cy) < 0.45 * code.height
        and 0.7 < w.height / code.height < 1.5
        and re.fullmatch(r"[ACFPS]\d{1,2}", w.text)
        and any(
            v.text == "|"
            and code.right <= v.cx <= w.left
            and v.top <= code.cy <= v.bottom
            and v.height > 1.2 * code.height
            for v in words
        )
    ]
    if len(issues) != 1:
        return []
    return [
        title_hit("drawing_id", code, "Divided title cell", "ocr"),
        title_hit("revision", issues[0], "Divided title cell", "ocr"),
    ]


def _in_context(reads, rect):
    """Require enough of the surrounding line to see a negation or trailing note."""
    left, top, right, bottom = rect
    result = []
    for hit in reads:
        if hit["key"] == "document_type":
            x, y, r, b = hit["bbox"]
            if "record_note" in hit:
                a, z, u, v = hit["record_note"]["bbox"]
                if a - left < 3 or right - u < 3 or z - top < 3 or bottom - v < 3:
                    continue
            if (
                (left and x - left < max(19, min(38, 2.6 * (b - y))))
                or (right < 1000 and right - r < max(10, b - y))
                or (top and y - top < max(9, b - y))
                or (bottom < 1000 and bottom - b < 5)
            ):
                continue
        result.append(hit)
    return result


def rescue(source, api, hits, warnings, turn=0, initial=(), hints=None):
    """Retry missing fields on a wider or contrast-corrected footer, never overwrite a value."""
    present = {h["key"] for h in hits}
    if {"drawing_id", "revision"} <= present:
        return
    votes = {}
    observed = list(initial)
    stamped = "document_type" in present
    if stamped and initial and not turn:
        for h in _footer_pair(initial, [h for h in hits if h["key"] == "document_type"]):
            if h["key"] not in present:
                votes[h["key"]] = {h["value"]: [(CORNER, h)]}
    passes = [
        ((770, 820, 992, 979), 4100, "footer"),
        ((670, 840, 1000, 995), 7800, "footer"),
        ((590, 780, 996, 992), 4400, "footer"),
        ((430, 815, 1000, 995), 5700, "footer"),
        ((700, 820, 1000, 1000), 6600, "enhanced"),
    ]
    if stamped:
        passes.append(((750, 800, 1000, 980), 6800, "smooth"))
    if "drawing_id" not in present:
        passes.append((WIDE, 5200, "sharpen"))
    # A dense schedule can surround a very small corner title. Bound repeated
    # sparse-text recognition and avoid re-reading the entire schedule.
    if len(initial) > 165 or "ocr_detail_limit" in warnings:
        passes = [p for p in passes if p[0][0] >= 700]
        warnings.append("ocr_detail_limit")
    for rect, edge, treatment in passes:
        crop = region(source, _turned_box(rect, turn) if turn else rect, edge)
        if turn:
            crop = crop.transpose(
                Image.Transpose.ROTATE_90 if turn == 90 else Image.Transpose.ROTATE_270
            )
        if crop.getextrema()[0] >= 251:
            continue
        if not turn and treatment in {"enhanced", "sharpen", "smooth"}:
            counts = crop.histogram()
            if (
                sum(counts[224:249]) > 0.20 * crop.width * crop.height
                and sum(counts[:145]) < 0.001 * crop.width * crop.height
            ):
                # No usable stroke in the original. Sharpening paper
                # grain alone will exhaust the worker's OCR budget.
                continue
        angle = 0
        if treatment != "footer":
            crop = enhance(crop)
            angle = deskew(crop) if treatment == "enhanced" else 0
            if angle:
                crop = crop.rotate(angle, Image.Resampling.BICUBIC, fillcolor=255)
            crop = crop.filter(
                ImageFilter.UnsharpMask(5, 190, 3)
                if treatment == "sharpen"
                else ImageFilter.GaussianBlur(1.1 if treatment == "smooth" else 0.8)
            )
        ws = tess_words(api, crop, rect)
        if hints is not None and not (stamped or angle or turn or hints):
            if hint := uncertain_stamp(ws):
                hints.append(hint)
        observed.extend(w for w in ws if w.top > 785 and w.confidence >= 55 and "-" in w.text)
        flags = scan_warnings(ws)
        warnings.extend(s for s in flags if s.startswith("check_status"))
        reads = _in_context(recognise(ws, "ocr"), rect)
        if "drawing_id" not in present and not any(h["key"] == "drawing_id" for h in reads):
            for item in _divided_pair(ws):
                if not any(x["key"] == item["key"] for x in reads):
                    reads.append(item)
        marks = _in_context(status_hits(ws, anchors(ws)[2], "ocr"), rect)
        contextual = marks or (
            [h for h in hits if h["key"] == "document_type"] if not (turn or angle) else []
        )
        for h in _footer_pair(ws, contextual):
            if not any(k["key"] == h["key"] for k in reads):
                reads.append(h)
        if marks and not any(r["key"] == "document_type" for r in reads):
            reads.extend(marks[:1])
        for item in reads:
            k, v = item["key"], item["value"]
            if (k in present and not item.get("separate_mark")) or item["confidence"] < 76:
                continue
            if k == "drawing_id" and (
                ambiguous_ocr_number(v)
                or not re.search(r"[-_/.]", v)
                or len(v) < 6
                or v.endswith("-")
                or re.search(r"-[A-Z]$", v)
                and v.count("-") >= 3
            ):
                continue
            if k == "revision" and ("check_ocr_revision" in flags or re.fullmatch("[A-Z]{2}", v)):
                continue
            if k == "revision" and any(old["key"] == "drawing_id" for old in hits):
                previous = {old["value"] for old in hits if old["key"] == "drawing_id"}
                if {r["value"] for r in reads if r["key"] == "drawing_id"} == previous:
                    item["matched_number"] = True
            if angle:
                _map_mark(item, lambda box: restore_box(box, rect, crop.size, angle))
                item["deskew_degrees"] = angle
            if turn:
                _map_mark(item, lambda box: _turned_box(box, turn))
                item["rotate_ccw"] = turn
            item["pass"] = treatment
            choices = votes.setdefault(k, {}).setdefault(v, [])
            if not choices or choices[-1][0] != rect:
                choices.append((rect, item))
    for key, candidates in votes.items():
        if len(candidates) != 1:
            warnings.append("check_ocr_conflict")
            continue
        items = [h for _, h in next(iter(candidates.values()))]
        best = max(items, key=lambda x: x["confidence"])
        if (
            key == "drawing_id"
            and best["label"] in {"Stamped title cell", "Divided title cell"}
            and not turn
        ):
            x, y, r, b = best["bbox"]
            if any(
                len(w.text) > len(best["value"])
                and (w.text.endswith(best["value"]) or w.text.startswith(best["value"]))
                and abs(w.cy - (y + b) / 2) <= max(5, b - y)
                and min(w.right, r) > max(w.left, x)
                for w in observed
            ):
                warnings.append("check_ocr_conflict")
                continue
        if (
            len(items) > 1
            or best.get("separate_mark")
            or (
                best.get("label") not in {"Stamped title cell", "Divided title cell"}
                and (
                    (best["confidence"] >= 90 and (key == "drawing_id" or "drawing_id" in present))
                    or (best.get("matched_number") and best["confidence"] >= 80)
                )
            )
        ):
            hits.append(best)
            present.add(key)


def scan_stamp(source, api, turn=0):
    """Search outside the number box, including stamps drawn as outlines over native text."""
    rect = (770, 543, 1000, 810)
    im = region(source, _turned_box(rect, turn) if turn else rect, 5200)
    if turn:
        im = im.transpose(Image.Transpose.ROTATE_90 if turn == 90 else Image.Transpose.ROTATE_270)
    if im.getextrema()[0] >= 250:
        return [], []
    im = ImageOps.autocontrast(im, cutoff=(0, 2)).filter(ImageFilter.GaussianBlur(0.83))
    words = tess_words(api, im, rect)
    stamps = _in_context(status_hits(words, anchors(words)[2], "ocr"), rect)
    flags = status_warnings(words)
    # Sparse-text mode can skip lettering inside a double-lined box.
    # Retry page segmentation by a revision table, but only accept a
    # two-line AS BUILT / DRAWING with a centred second line here.
    if (
        not stamps
        and not flags
        and any(w.token in {"BUILT", "AMENDMENT", "REVISION"} for w in words)
    ):
        detail = tess_words(api, im, rect, mode=3)
        flags.extend(status_warnings(detail))
        for candidate in _in_context(status_hits(detail, anchors(detail)[2], "ocr"), rect):
            left, top, right, bottom = candidate["bbox"]
            if candidate["confidence"] >= 70 and any(
                w.token in {"DRAWING", "DRAWINGS"}
                and reliable(w, 85)
                and abs(w.cx - (left + right) / 2) <= max(5, (right - left) * 0.22)
                and 0 < w.cy - bottom < 1.4 * (bottom - top)
                for w in detail
            ):
                stamps.append(candidate)
    for h in stamps:
        if turn:
            _map_mark(h, lambda box: _turned_box(box, turn))
            h["rotate_ccw"] = turn
        h["pass"] = "stamp"
    return stamps, sorted(set(flags))


def component_pass(api, im, words):
    """Re-segment a multi-cell number below the detected label, before the revision column."""
    ids, revs, _ = anchors(words)
    x0, t, r, b = CORNER
    for label in ids:
        if label.token in ("DRAWING", "DRAWI"):
            continue
        right = [w for w in revs if abs(w.cy - label.cy) < 6 and w.left > label.right]
        if not right:
            continue
        end = min(w.left for w in right)
        nearby = [
            w for w in words if label.left - 4 < w.cx < end and label.cy < w.cy < label.cy + 36
        ]
        if sum(w.token in {"LOCATION", "ROLE", "TYPE", "ORIGINATOR", "VOLUME"} for w in nearby) < 2:
            continue
        rect = (
            max(x0, label.left - 2),
            max(t, label.top - 1),
            min(r, end - 2),
            min(b, label.top + 30),
        )
        x, y, u, v = rect
        if u - x < 30 or v - y < 12:
            continue
        patch = im.crop(
            (
                round((x - x0) * im.width / (r - x0)),
                round((y - t) * im.height / (b - t)),
                round((u - x0) * im.width / (r - x0)),
                round((v - t) * im.height / (b - t)),
            )
        )
        return tess_words(api, patch.resize((2 * patch.width, 2 * patch.height)), rect, 6)
    return []


def _turned_box(box, turn):
    """Return a box on the supplied sheet, before our reading rotation."""
    x, y, r, b = box
    if turn == 90:
        return [1000 - b, x, 1000 - y, r]
    if turn == 270:
        return [y, 1000 - r, b, 1000 - x]
    raise ValueError("Unsupported reading rotation")


def _component_revision(words):
    """Recognise the revision cell to the right of a split drawing number."""
    if len(words) > 160 or scan_warnings(words):
        return
    top = []
    for token in ("PROJECT", "ORIGINATOR", "VOLUME"):
        labels = [w for w in words if w.token == token and reliable(w, 85)]
        if len(labels) != 1:
            return
        top.append(labels[0])
    project, middle, end = top
    if not (
        project.top > 830
        and project.right < middle.left < middle.right < end.left
        and max(w.cy for w in top) - min(w.cy for w in top) < 3
        and any(
            w.token == "LOCATION"
            and reliable(w, 80)
            and abs(w.cx - project.cx) < 12
            and 16 < w.cy - project.cy < 50
            for w in words
        )
        and any(
            w.token == "NUMBER"
            and reliable(w, 85)
            and abs(w.cx - end.cx) < 12
            and 16 < w.cy - end.cy < 50
            for w in words
        )
    ):
        return
    heads = [
        w
        for w in words
        if w.token == "REVISION"
        and reliable(w, 87)
        and 3 < w.left - end.right < 40
        and 8 < w.cy - end.cy < 32
    ]
    if len(heads) != 1:
        return
    header = heads[0]
    values = [
        w
        for w in words
        if header.bottom < w.cy < header.cy + 24 and abs(w.cx - header.cx) < 15 and w.token
    ]
    if (
        len(values) == 1
        and reliable(values[0], 85)
        and abs(values[0].cx - header.cx) < 5
        and re.fullmatch(r"[A-Z]\d{2,3}", values[0].text)
    ):
        return title_hit("revision", values[0], "Revision", "ocr")


def _sideways_revision(source, api, angle, words):
    tokens = {w.token for w in words if reliable(w, 75)}
    if not {"DRAWING", "NUMBER", "PROJECT", "ORIGINATOR", "VOLUME", "LOCATION"} <= tokens:
        return
    box = (778, 875, 998, 998)
    checks = []
    for edge in (5600, 6500):
        ws = tess_words(api, _upright(source, box, edge, angle), box)
        if not (item := _component_revision(ws)):
            return
        checks.append(item)
    if _same_hit(*checks) and any(
        w.text == checks[0]["value"]
        and reliable(w, 80)
        and _same_hit(title_hit("revision", w, "Revision", "ocr"), checks[0])
        for w in words
    ):
        return {**min(checks, key=lambda h: h["confidence"]), "pass": "sideways"}


def _proposal_heading(words):
    """Strong orientation evidence even if the serial and revision are illegible."""
    if len(words) > 220:
        return False
    if any(sum(w.token == key for w in words) != 1 for key in ("APPROVAL", "REPLACEMENT")):
        return False
    bridge = [w for w in words if w.token == "BRIDGE" and reliable(w, 85)]
    approvals = []
    subjects = []
    for line in lines(words):
        for i, w in enumerate(line):
            if w.token == "FOR":
                phrase = ("FOR", "APPROVAL")
            elif w.token == "PROPOSED":
                phrase = ("PROPOSED", "DECK", "REPLACEMENT")
            else:
                continue
            if (
                i
                and w.left - line[i - 1].right < 6
                and line[i - 1].token in {"NOT", "NO", "VOID", "CANCELLED"}
            ):
                return False
            part = line[i : i + len(phrase)]
            if (
                tuple(v.token for v in part) == phrase
                and all(reliable(v, 85) for v in part)
                and all(-1 <= b.left - a.right < 6 for a, b in zip(part, part[1:]))
            ):
                (approvals if w.token == "FOR" else subjects).append(join(part))
    return (
        len(approvals) == len(subjects) == 1
        and approvals[0].right < subjects[0].left
        and 8 < subjects[0].cy - approvals[0].cy < 100
        and any(
            subjects[0].left < v.cx < subjects[0].right and 5 < subjects[0].cy - v.cy < 45
            for v in bridge
        )
    )


def _reading_turn(hits, warnings):
    for h in hits:
        if h.get("rotate_ccw"):
            return h["rotate_ccw"]
    if "check_turn_clockwise" in warnings:
        return 270
    if "check_turn_anticlockwise" in warnings:
        return 90
    return 0


def _sideways(source, api):
    """Read sideways landscape scans stored on portrait pages. Keep page coordinates."""
    width, height = source.size if isinstance(source, Image.Image) else source.get_size()
    if height < 1.13 * width:
        return [], []
    rect = (680, 790, 1000, 1000)
    for angle, rotation in ((90, Image.Transpose.ROTATE_90), (270, Image.Transpose.ROTATE_270)):
        patch = region(source, _turned_box(rect, angle), 6000)
        if patch.getextrema()[0] >= 244:
            continue
        upright = patch.transpose(rotation).filter(ImageFilter.GaussianBlur(1.05))
        words = tess_words(api, upright, rect)
        readings = _in_context(recognise(words, "ocr"), rect)
        if {"STATUS", "DRAWING", "AS", "BUILT"} <= {v.token for v in words} and not any(
            v["key"] == "document_type" for v in readings
        ):
            # A page stored sideways can place the status at the very
            # edge of the crop. Read the whole heading twice, in context.
            stamps = []
            wide = (630, 865, 998, 998)
            for edge in (4650, 6250):
                wr = tess_words(api, _upright(source, wide, edge, angle), wide)
                if status_warnings(wr):
                    break
                confirmed = _headed_status(wr)
                if not confirmed:
                    break
                stamps.append(confirmed)
            if len(stamps) == 2 and _same_hit(*stamps):
                readings.append({**stamps[0], "pass": "sideways"})
        if not readings and any(w.token in {"ASBUILT", "BUILT"} for w in words):
            # A sideways scan can retain the large print but lose every
            # fine heading. Require the same mark with an aligned serial
            # and issue in separate crops before inferring the orientation.
            def footer(im, box):
                ws = tess_words(api, im, box)
                if status_warnings(ws):
                    return []
                marks = _in_context(status_hits(ws, anchors(ws)[2], "ocr"), box)
                pair = _footer_pair(ws, marks)
                if len(marks) == 1:
                    if len(pair) == 2:
                        return [*pair, *marks]
                    # Preserve a repeated clear mark even when a character
                    # in a long, aligned serial is unreadable. The uncertain
                    # serial and neighbouring issue must both stay unknown.
                    x, y, r, b = marks[0]["bbox"]
                    codes = [
                        w
                        for w in ws
                        if re.fullmatch(r".{1,12}-(?:[A-Z0-9]{1,12}-){5}\d{4,7}", w.text)
                        and w.left < x < r < w.right
                        and 8 < w.cy - b < 80
                    ]
                    if (
                        len(codes) == 1
                        and marks[0]["confidence"] >= 90
                        and any(
                            w.token == "AB"
                            and reliable(w, 90)
                            and 0 < w.left - codes[0].right < 25
                            and abs(w.cy - codes[0].cy) < 4
                            for w in ws
                        )
                    ):
                        return marks
                return []

            first = footer(patch.transpose(rotation), rect)
            if first:
                smaller = (815, 830, 1000, 995)
                second = footer(_upright(source, smaller, 7400, angle), smaller)
                if len(second) == len(first) and all(
                    a["value"] == b["value"]
                    and max(abs(x - y) for x, y in zip(a["bbox"], b["bbox"])) < 5
                    for a, b in zip(first, second)
                ):
                    readings = [{**h, "pass": "sideways"} for h in first]
        # A complete component grid and three readings of its issue cell
        # can establish orientation even if part of the serial is missing.
        grid = _sideways_revision(source, api, angle, words) if not readings else None
        if grid:
            readings.append(grid)
        # No guessing orientation from a stray revision or note alone.
        readings = [
            item
            for item in readings
            if item["key"] != "drawing_id" or not _struck_serial(source, item, angle)
        ]
        flags = []
        if _proposal_heading(words):
            flags = [
                "check_proposed_drawing",
                "check_turn_clockwise" if angle == 270 else "check_turn_anticlockwise",
            ]
        if grid or any(
            (h["key"] == "drawing_id" and h["confidence"] >= 80)
            or (h["key"] == "document_type" and h.get("pass") == "sideways")
            for h in readings
        ):
            for item in readings:
                _map_mark(item, lambda box: _turned_box(box, angle))
                item["rotate_ccw"] = angle
            return readings, [*scan_warnings(words), "check_orientation", *flags]
        if flags:
            # Use the orientation for another look at dimensions only. Never
            # turn the approval heading into a status, serial or revision.
            return [], flags
    return [], []


def _rotated_inset(source, api, words):
    """Some archives place a portrait block sideways on a landscape sheet."""
    width, height = source.size if isinstance(source, Image.Image) else source.get_size()
    if (
        width < 1.15 * height
        or len(words) < 7
        or len(words) > 65
        or sum(reliable(v, 83) and len(v.token) > 2 for v in words) > 2
    ):
        return
    rect = (25, 822, 376, 976)
    pair = []
    for edge in (4650, 5050):
        patch = _upright(source, rect, edge, 270)
        text = tess_words(api, patch, rect)
        if scan_warnings(text) or not (v := stamp_cells.rotated_title(text)):
            return
        pair.append(v)
    a, b = pair
    if a.text != b.text or abs(a.cy - b.cy) > 2 or abs(a.cx - b.cx) > 3:
        return
    item = title_hit("document_type", a, "Rotated as-constructed title", "ocr", value="as-built")
    item.update(
        source_text=a.text,
        confidence=min(a.confidence, b.confidence),
        rotate_ccw=270,
        bbox=_turned_box(item["bbox"], 270),
        **{"pass": "sideways"},
    )
    return item


def _rulings(image, fraction):
    rows = image.point(lambda p: 255 if p < 150 else 0).resize(
        (1, image.height), Image.Resampling.BOX
    )
    mask = bytes(int(x > 255 * fraction) for x in rows.tobytes())
    return [(m.start(), m.end()) for m in re.finditer(rb"\x01+", mask) if m.end() - m.start() <= 16]


def _headed_status(words):
    for label in anchors(words)[2]:
        if label.token != "STATUS" or not reliable(label, 85):
            continue
        heads = [
            w
            for w in words
            if w.token == "DRAWING"
            and reliable(w, 85)
            and abs(label.cy - w.cy) < label.height * 0.45
            and 0 <= label.left - w.right < label.height
        ]
        if len(heads) != 1:
            continue
        near = [
            v
            for v in words
            if heads[0].left - 20 < v.left < label.right + 23 and abs(v.cy - label.cy) < 32
        ]
        if any(
            v.token
            in {
                "NOT",
                "REQUIRED",
                "VOID",
                "PROPOSED",
                "WITHDRAWN",
                "FOR",
                "DRAFT",
                "REVIEW",
                "SUBMIT",
                "PRELIMINARY",
                "SUPERSEDED",
                "REQUEST",
                "OBSOLETE",
            }
            for v in near
        ):
            continue
        for row in lines(near):
            for j, w in enumerate(row[:-1]):
                other = row[j + 1]
                if w.text.upper() != "AS" or other.text.upper() != "BUILT":
                    continue
                mark = join([w, other])
                if (
                    reliable(mark, 89)
                    and 0 <= other.left - w.right < mark.height
                    and abs(w.left - heads[0].left) < 4
                    and other.right <= label.right + 2
                    and 0.7 * mark.height < mark.cy - label.cy < 2.2 * mark.height
                    and not any(
                        v.token and v not in (w, other) and w.left - 16 < v.cx < other.right + 12
                        for v in row
                    )
                ):
                    h = title_hit("document_type", mark, "Drawing status", "ocr", value="as-built")
                    return {**h, "source_text": mark.text}


def _framed_hint(source, api):
    """Locate damaged stamp text in wide ruled cells. Never sets document_type."""
    sheet = (802, 820, 962, 945)
    if hint := ruled_scans.sheet_hint(
        region(source, sheet, 5280), sheet, lambda *args: tess_words(api, *args)
    ):
        return hint
    rect = (745, 770, 1000, 996)
    image = enhance(region(source, rect, 4000))
    width, height = image.size
    bars = _rulings(image, 0.28)
    if not 3 <= len(bars) <= 34:
        return
    attempts = 0
    for (u, top), (bottom, v) in zip(bars, bars[1:]):
        if not 24 <= bottom - top <= 100 or top > height * 0.7:
            continue
        band = image.crop((0, top, width, bottom))
        sides = _rulings(band.transpose(Image.Transpose.TRANSPOSE), 0.75)
        for (_, left), (right, _) in zip(sides, sides[1:]):
            if right - left < max(width * 0.33, 6 * band.height):
                continue
            if any(
                image.crop((left, y, right, b))
                .resize((1, 1), Image.Resampling.BOX)
                .getpixel((0, 0))
                >= 188
                for y, b in ((u, top), (bottom, v))
            ):
                continue
            if attempts >= 3:
                return
            attempts += 1
            box = (left + 2, top + 2, right - 2, bottom - 2)
            crop = ImageOps.expand(image.crop(box), border=6, fill=255)
            bounds = (
                rect[0] + (box[0] - 6) * 255 / width,
                rect[1] + (box[1] - 6) * 226 / height,
                rect[0] + (box[2] + 6) * 255 / width,
                rect[1] + (box[3] + 6) * 226 / height,
            )
            for mode in (6, 11):
                words = tess_words(api, crop, bounds, mode)
                hint = uncertain_stamp(words)
                if hint:
                    return hint


def _confirm_cell(source, api, rect, *, tone=False, expect=None, caption=False):
    """Both fresh renders must show complete lettering at the same location."""
    pairs = []
    for edge in (4750, 5400) if tone else (3850, 4650):
        image = region(source, rect, edge)
        zone = rect
        if tone:
            # Exclude black grid lines and isolate the mid-tone overprint.
            # Map the added white margins back into page coordinates.
            image = image.point(lambda v: 0 if 90 < v < 205 else 255)
            image = image.filter(ImageFilter.MedianFilter(3)).filter(ImageFilter.GaussianBlur(0.9))
            x, t, r, b = rect
            a, z = 12 * (r - x) / image.width, 12 * (b - t) / image.height
            zone = (x - a, t - z, r + a, b + z)
            image = ImageOps.expand(image, border=12, fill=255)
        row = tess_words(api, image, zone, 7)
        if caption and len(row) == 3 and row[0].right < rect[0] + 0.2 * (rect[2] - rect[0]):
            if row[0].token in stamp_cells.NEGATIVE or (
                reliable(row[0], 65) and row[0].token != "STATUS"
            ):
                return
            row = row[1:]
        if (
            len(row) != 2
            or not re.fullmatch(r"AS BUILT", join(row).text, re.I)
            or not reliable(join(row), 85 if tone else 90)
        ):
            return
        pair = join(row)
        if expect and (abs(expect.cy - pair.cy) > 2 or abs(expect.cx - pair.cx) > 4):
            return
        if (
            pair.height < 5
            or abs(row[0].cy - row[1].cy) > 0.3 * pair.height
            or row[1].left - row[0].right > 1.7 * pair.height
        ):
            return
        pairs.append(pair)
    a, b = pairs
    if max(abs(v - w) for v, w in zip(bbox(a), bbox(b))) > 3:
        return
    label = "Grey as-built overprint" if tone else "As-built status in a ruled cell"
    item = title_hit("document_type", a, label, "ocr", value="as-built")
    return {
        **item,
        "confidence": min(a.confidence, b.confidence),
        "source_text": a.text,
        "pass": "stamp",
    }


def _ruled_record(source, api, img, rect, words, hits):
    """Recover outlined or faint cells separately from selectable legends and issue logs."""
    if "check_status_options" in status_warnings(words):
        return
    boxes = list(stamp_cells.framed(img, rect, words, _rulings(img, 0.55)))
    for box, position, note in boxes[:2]:
        item = _confirm_cell(source, api, box, expect=position, caption=not note)
        if not item:
            continue
        if note:
            item.update(label="Outlined as-built stamp", record_note=note)
        if not any(_same_hit(item, h) for h in hits if h["key"] == "document_type"):
            hits.append(item)
        return
    if any(h["key"] == "document_type" for h in hits):
        return
    if entry := stamp_cells.issue_row(words):
        zone = (820, entry.cy + 12, 980, min(962, entry.cy + 207))
        raw = region(source, zone, 4500)
        for box in list(stamp_cells.overprints(raw, zone))[:2]:
            if any(
                v.token in stamp_cells.NEGATIVE
                and box[0] - 50 < v.cx < box[2] + 40
                and box[1] - 25 < v.cy < box[3] + 15
                for v in words
            ):
                continue
            if item := _confirm_cell(source, api, box, tone=True):
                hits.append(item)
                return


def _check_record_panels(source, api, hits, warnings, words, turn):
    """A contractor disclaimer may sit well above a separate status cell."""
    if any(h.get("record_note") for h in hits):
        return
    status = any(h["key"] == "document_type" for h in hits)
    suspect = {w.token for w in words if 795 < w.left < 993}
    if not (
        status
        or "check_status_options" in warnings
        or suspect & {"ASBUILT", "ASBUILTS", "BUILT"}
        or ({"STATUS", "AS"} <= suspect)
        or ({"CONSTRUCTION", "AB"} <= suspect)
        or ({"CONSTRUCTION", "TITLE", "SHEET"} <= suspect)
        or any(v.get("value") == "AB" and v["key"] == "revision" for v in hits)
    ):
        return
    # Require a complete statement including its subject and limitation.
    rect = (825, 365, 1000, 869)
    img = _upright(source, rect, 6800, turn)
    if img.getextrema()[0] >= 245:
        return
    image = enhance(img)
    text = tess_words(api, image, rect)
    candidates = _in_context(status_hits(text, anchors(text)[2], "ocr"), rect)
    for item in candidates:
        if not item.get("record_note"):
            continue
        if turn:
            _map_mark(item, lambda box: _turned_box(box, turn))
            item["rotate_ccw"] = turn
        item["pass"] = "stamp"
        hits.append(item)
        return
    if not turn and "check_status_options" not in warnings:
        _ruled_record(source, api, image, rect, text, hits)


def _boxed_marks(img, rect, words):
    """Isolated lettering between two rules in an otherwise unlabelled cell."""
    if not any(w.token in {"AS", "ASBUILT", "ASCONSTRUCTED"} for w in words):
        return []
    if "check_status_options" in status_warnings(words):
        return []
    x, y, r, b = rect
    hits = _in_context(status_hits(words, anchors(words)[2], "ocr", framed=True), rect)
    result = []
    for h in hits[:3]:
        left, top, right, bottom = h["bbox"]
        height = bottom - top
        if height < 10 or h["confidence"] < 85 or h["label"] != "As-built stamp":
            continue
        if any(
            w.token
            and abs(w.cy - (top + bottom) / 2) < 0.8 * height
            and (left - 3 * height < w.right < left or right < w.left < right + 3 * height)
            for w in words
        ):
            continue
        a = max(0, round((left - height - x) * img.width / (r - x)))
        z = min(img.width, round((right + height - x) * img.width / (r - x)))
        bars = [
            y + (b - y) * (u + v) / (2 * img.height)
            for u, v in _rulings(img.crop((a, 0, z, img.height)), 0.7)
        ]
        if any(0 <= top - v <= height for v in bars) and any(
            0 <= v - bottom <= height for v in bars
        ):
            result.append(h)
    return result


def _left_stamp(source, api, words, hits, issues):
    """Look opposite the title panel, outside a conventional right-hand footer."""
    if "check_status_options" in issues or any(h["key"] == "document_type" for h in hits):
        return
    rect = (0, 820, 560, 1000)
    patch = region(source, rect, 4200)
    if len(_rulings(patch, 0.14)) < 2 and not any(w.token == "AB" for w in words):
        return
    first = _boxed_marks(patch, rect, tess_words(api, patch, rect))
    for h in first[:2]:
        x, t, r, b = h["bbox"]
        wide = (max(0, x - 115), max(0, t - 75), min(1000, r + 115), min(1000, b + 65))
        if (wide[2] - wide[0]) * (wide[3] - wide[1]) > 150_000:
            continue
        img = region(source, wide, 5500)
        other = tess_words(api, img, wide)
        for found in _boxed_marks(img, wide, other):
            if _same_hit(h, found):
                issues.extend(status_warnings(other))
                hits.append({**found, "pass": "stamp"})
                return


def _upper_stamp(source, api, hits, issues):
    """A boxed issue stamp may sit above the drawing, away from the title."""
    if "check_status_options" in issues or any(h["key"] == "document_type" for h in hits):
        return
    rect = (725, 0, 1000, 185)
    patch = region(source, rect, 3570)
    if len(_rulings(patch, 0.22)) < 2:
        return
    wide = tess_words(api, patch, rect)
    for mark in _boxed_marks(patch, rect, wide)[:2]:
        x, y, r, b = mark["bbox"]
        if mark["confidence"] < 90:
            continue
        # Confirm at a second scale. Leave room for a qualifier on either
        # side or immediately above the mark, even when the frame is tight.
        box = (max(0, x - 62), max(0, y - 34), min(1000, r + 62), min(1000, b + 34))
        detail = tess_words(api, region(source, box, 4870), box)
        flags = status_warnings(detail)
        if "check_status_options" in flags or any(
            w.token in {"NOT", "NO", "VOID", "CANCELLED", "SUPERSEDED", "DRAFT", "PROPOSED"}
            and x - 62 <= w.cx <= r + 62
            and y - 34 <= w.cy <= b + 34
            for w in [*wide, *detail]
        ):
            continue
        other = status_hits(detail, anchors(detail)[2], "ocr", framed=True)
        if any(
            h["label"] == mark["label"] and h["confidence"] >= 90 and _same_hit(h, mark)
            for h in _in_context(other, box)
        ):
            issues.extend(flags)
            hits.append({**mark, "pass": "stamp"})
            return


def _check_disclaimer(source, api, hits, words):
    """Associate a separate contractor qualification only with an actual mark."""
    mark = next((h for h in hits if h["key"] == "document_type"), None)
    if not mark or any(h.get("record_note") for h in hits):
        return
    x, y, r, b = mark["bbox"]
    if y < 610 or not (
        any(v.token in {"AB", "CONTRACTOR", "VERIFIED", "INDEPENDENTLY"} for v in words) or x < 530
    ):
        return
    # The limitation can sit above a stamp or to its left on the same row.
    rects = [
        (max(0, x - 250), max(0, y - 276), min(1000, x + 40), y - 45),
        (max(0, x - 265), y - 84, min(1000, x + 30), min(1000, b + 48)),
    ]
    for rect in rects:
        patch = region(source, rect, 7600)
        if patch.getextrema()[0] >= 240:
            continue
        note = contractor_disclaimer(tess_words(api, patch, rect))
        if note:
            mark["record_note"] = note
            return


def _confirm_components(source, api, hit):
    """Verify a weak multi-cell serial. Do not correct glyphs by substitution."""
    x, y, r, b = hit["bbox"]
    rect = max(0, x - 42), max(0, y - 38), min(1000, r + 39), min(1000, b + 28)
    if (rect[2] - rect[0]) * (rect[3] - rect[1]) > 92000:
        return False
    if (
        hit["label"] == "Drawing number"
        and hit["confidence"] >= 70
        and hit["value"].count("-") >= 5
        and re.fullmatch(r"[A-Z0-9._]+(?:-[A-Z0-9._]+){5,8}-[0-9]{1,7}[A-Z]?", hit["value"])
        and r - x < 300
        and b - y < 22
        and x > 18
        and r < 984
    ):
        # A full-line read with its heading can be sensitive to the
        # surrounding table grid. Verify the complete token at two scales.
        tight = (x - 14, max(0, y - 10), r + 12, min(1000, b + 10))
        checks = []
        for edge in (4000, 4900):
            words = tess_words(api, region(source, tight, edge), tight)
            tokens = [v for v in words if abs(v.cy - (y + b) / 2) < max(2, (b - y) / 2) and v.token]
            if (
                len(tokens) != 1
                or not reliable(tokens[0], 72)
                or not _same_hit(hit, title_hit("drawing_id", tokens[0], "Drawing number", "ocr"))
            ):
                break
            checks.append(tokens[0].confidence)
        if len(checks) == 2 and max(checks) >= 82:
            return True
    small = (rect[2] - rect[0]) * (rect[3] - rect[1]) < 49000
    if small and hit["confidence"] >= 75 and x >= 840 and y > 850:
        corroborated, _ = _outlined_status(source, api)
        if any(_same_hit(h, hit) for h in corroborated):
            return True
    for edge in (5100, 6900):
        img = enhance(region(source, rect, edge)).filter(ImageFilter.GaussianBlur(0.8))
        words = tess_words(api, img, rect)
        confirmed = [v for v in recognise(words, "ocr") if v["key"] == "drawing_id"]
        if not confirmed or any(
            v["value"] != hit["value"]
            or v["confidence"] < 70
            or max(abs(a - b) for a, b in zip(v["bbox"], hit["bbox"])) > 7
            for v in confirmed
        ):
            return False
    return True


def _issue_cell(words):
    """Current issue beneath a Status / Revision pair above a separate Date cell."""
    labels, revisions, status = anchors(words)
    for rev in revisions[:8]:
        if rev.token != "REVISION" or rev.top < 725 or not reliable(rev, 85):
            continue
        if not any(
            w.token in {"DRAWINGNO", "DRAWINGNUMBER", "DWGNO"}
            and reliable(w, 80)
            and 0 < w.cy - rev.cy < 100
            and 12 < rev.left - w.left < 200
            for w in labels
        ):
            continue
        if not any(
            w.token in {"STATUS", "SUITABILITY"}
            and reliable(w, 85)
            and abs(w.cy - rev.cy) <= 3
            and 15 < rev.left - w.left < 120
            for w in status
        ):
            continue
        dates = [
            w
            for w in words
            if w.token == "DATE"
            and reliable(w, 75)
            and abs(w.left - rev.left) < 6
            and 9 < w.cy - rev.cy < 32
        ]
        if len(dates) != 1:
            continue
        values = [
            w
            for w in words
            if rev.bottom < w.cy < dates[0].top
            and abs(w.left - rev.left) < 6
            and w.right < rev.right + 10
            and w.token
        ]
        if (
            len(values) == 1
            and re.fullmatch(r"[A-Z]\d{2,3}", values[0].text)
            and reliable(values[0], 82)
        ):
            return title_hit("revision", values[0], "Revision", "ocr")


def _grid_serial(words):
    """Current row headed Volume, Location, Type, Role and Number, in that order."""
    for head in anchors(words)[0][:6]:
        if head.top < 800 or head.token != "DRAWINGNUMBER" or not reliable(head, 80):
            continue
        columns = sorted(
            [w for w in words if head.right < w.left and abs(w.cy - head.cy) < 3 and w.token],
            key=lambda w: w.left,
        )
        if [w.token for w in columns] != ["VOLUME", "LOCATION", "TYPE", "ROLE", "NUMBER"]:
            continue
        values = [
            w
            for w in words
            if head.bottom < w.cy < head.cy + 22
            and abs(w.left - columns[0].left) < 6
            and w.right > columns[-1].cx
            and re.fullmatch(
                r"[A-Z0-9_]{1,12}-[A-Z0-9_]{1,22}-[A-Z]{1,4}-[A-Z]{1,4}-\d{3,7}", w.text
            )
        ]
        if len(values) == 1:
            return values[0]


def _grid_fields(source, api, words, hits, issues):
    """Verify components and issue independently. Never infer a serial from the project PIN."""
    code = _grid_serial(words)
    rev = _issue_cell(words)
    if not code and not rev:
        return
    rect = (780, 835, 995, 993)
    check = tess_words(api, region(source, rect, 7100), rect)
    if rev and not any(h["key"] == "revision" for h in hits):
        other = _issue_cell(check)
        if other and _same_hit(rev, other):
            hits.append({**rev, "pass": "footer"})
        elif other:
            issues.append("check_ocr_revision")
    if not code or any(h["key"] == "drawing_id" for h in hits):
        return
    again = _grid_serial(check)
    if not again or abs(code.cy - again.cy) > 3:
        return
    x, y, r, b = (
        round(v)
        for v in (code.left, min(code.top, again.top), code.right, max(code.bottom, again.bottom))
    )
    if r - x > 220 or b - y > 19 or b > 996:
        return
    box = (x - 6, y - 2, min(1000, r + 5), b + 2)
    found = []
    for edge in (6000, 6850):
        patch = region(source, box, edge).filter(ImageFilter.GaussianBlur(1.4))
        result = [w for w in tess_words(api, patch, box, 7) if w.token]
        if len(result) != 1 or not reliable(result[0], 75) or abs(result[0].cy - code.cy) > 3:
            break
        found.append(result[0])
    if (
        len(found) == 2
        and found[0].text == found[1].text
        and max(w.confidence for w in found) >= 82
        and found[0].text in {code.text, again.text}
        and all(v.text == found[0].text or not reliable(v, 60) for v in (code, again))
    ):
        item = title_hit(
            "drawing_id",
            min(found, key=lambda w: w.confidence),
            "Drawing number (components)",
            "ocr",
        )
        hits.append({**item, "pass": "detail"})
    else:
        issues.append("check_ocr_number")


def _struck_serial(source, item, turn):
    """Suppress a candidate with a continuous ink stroke through its centre."""
    a, t, b, v = item["bbox"]
    if not 2 < b - a <= 335 or not 2 < v - t <= 32:
        return False
    rect = (max(0, a - 2), t, min(1000, b + 2), v)
    im = _upright(source, rect, 5400, turn)
    # A solid background has no contrasting stroke. Inverted lettering
    # requires a different detector, so leave it to the existing OCR checks.
    if im.getextrema()[1] < 175:
        return False
    patch = im.crop((0, int(0.28 * im.height), im.width, max(1, round(0.72 * im.height))))
    rows = (
        patch.point(lambda p: 255 if p < 157 else 0)
        .filter(ImageFilter.MaxFilter(3))
        .resize((1, patch.height), Image.Resampling.BOX)
    )
    return max(rows.tobytes(), default=0) > 212


def _serial_extent(source, api, hit):
    """Veto a clipped identifier when a second scale shows it continues in the same cell."""
    value = hit["value"]
    x, y, r, b = hit["bbox"]
    if not hit.get("rotate_ccw") and source is not None and _struck_serial(source, hit, 0):
        return False
    if (
        hit.get("rotate_ccw")
        or hit["label"] != "Drawing number"
        or len(value) < 7
        or value.count("/") < 2
        and value.count("-") < 3
        and not value.isdigit()
        and not re.fullmatch(r"[A-Z]{1,5}\d{3,8}[A-Z]{1,5}", value)
        or b - y > 24
        or r - x > 330
    ):
        return True
    rect = max(0, x - 54), max(0, y - 37), min(1000, r + 94), min(1000, b + 26)
    verified = None
    if value.count("-") >= 5 and (hit.get("confidence") or 0) < 90 and 4 <= b - y <= 18:
        patch = max(0, x - 4), max(0, y - 5), min(1000, r + 3), min(1000, b + 4)

        def view(edge):
            image = region(source, patch, edge)
            return image, tess_words(api, image, patch, 7)

        views = [view(i) for i in (5550, 8200)]
        if any(printed_codes.conflicting_run(value, extra) for _, extra in views):
            if not any(re.search(r"-\d{2}z-", w.text) for _, extra in views for w in extra):
                return False
            verified = printed_codes.lower_case(
                value, [*views, view(9700)], lambda crop: tess_words(api, crop, patch, 7)
            )
            if not verified or not drawing_number(verified.text):
                return False
    for edge in (4900, 6850):
        ws = tess_words(api, region(source, rect, edge), rect)
        row = [
            w
            for w in ws
            if abs(w.cy - (y + b) / 2) < max(2, (b - y) * 0.45)
            and 0.55 < w.height / max(1, b - y) < 1.8
            and reliable(w, 40)
        ]
        if value.isdigit():
            # A project number in the first of several divided cells is
            # insufficient. Withhold the result even when it reads cleanly.
            parts = sorted((w for w in row if w.left > r + 2), key=lambda w: w.left)
            if (
                len(parts) >= 2
                and re.fullmatch("[A-Z]{2,6}", parts[0].token)
                and parts[1].token.isdigit()
            ):
                return False
        if any(
            (0 <= x - w.right < 39 and re.fullmatch(r"(?:[A-Z0-9]{1,10}[-_/]){1,5}", w.text))
            or (
                abs(w.left - x) < 4
                and w.right > r + 2
                and w.text.startswith(value)
                and drawing_number(w.text)
            )
            or (
                -1 <= w.left - r <= 0.85 * (b - y)
                and re.fullmatch(r"[A-Z]?[0-9]{1,4}|[-/]?[A-Z0-9_]+(?:[-/][A-Z0-9_]+)+", w.text)
            )
            for w in row
        ):
            return False
    if verified:
        hit.update(
            value=verified.text,
            label="Drawing number (verified component)",
            confidence=min(hit["confidence"] or 100, verified.confidence),
            **{"pass": "detail"},
        )
    return True


def _ruled_number(source, api, words, hits, warnings):
    """Cross-check slash-separated legacy serials against the ruled revision column.

    The main pass may split the number at a slash or return only its first
    characters. Require the full printed run in two independent crops. A
    readable revision stays independent of whether the serial is recovered.
    """
    labels, revisions, _ = anchors(words)
    pairs = [
        (label, rev)
        for label in labels
        for rev in revisions
        if label.token in {"DRAWINGNUMBER", "DRAWINGNO", "DWGNO", "DRGNO"}
        and 900 < label.cy < 975
        and label.left > 800
        and reliable(label, 82)
        and 53 < rev.left - label.left < 165
        and abs(label.cy - rev.cy) < 4
        and 2.5 <= label.height <= 11
        and reliable(rev, 82)
    ]
    if len(pairs) != 1:
        return
    label, rev = pairs[0]
    below = [
        w
        for w in words
        if label.left - 3 < w.left
        and w.right < rev.left
        and label.cy + 0.9 * label.height < w.cy < label.cy + 4.0 * label.height
        and w.height > 0.85 * label.height
        and w.token
    ]
    if not 1 <= len(below) <= 4:
        return
    first = join(sorted(below, key=lambda w: w.left), "")
    # A right-hand rule can appear as punctuation attached to the final glyph.
    printed = first.text.rstrip("|}]")
    if not re.fullmatch(r"[A-Z0-9]{1,12}(?:/[A-Z0-9]{1,12}){2,6}", printed):
        return
    if not drawing_number(printed) or ambiguous_ocr_number(printed):
        return
    previous = [v for v in hits if v["key"] == "drawing_id"]
    if previous and any(
        not printed.startswith(v["value"])
        or abs(v["bbox"][0] - first.left) > 4
        or abs(v["bbox"][1] - first.top) > 5
        for v in previous
    ):
        return
    if previous and all(v["value"] == printed for v in previous):
        return
    if previous:
        hits[:] = [v for v in hits if v["key"] != "drawing_id"]
        warnings.append("check_ocr_number")
    # Locate the divider and the rule below the value, not a fixed
    # template. Stay inside the cell and out of the revision column.
    x = max(0, round(label.left) - 1)
    y = max(0, round(label.cy) - 10)
    r = min(1000, round(rev.right) + 5)
    b = min(1000, round(label.cy) + 28)
    band = region(source, (x, y, r, b), 5600)
    edges = [
        x + (u + v) * (r - x) / (2 * band.width)
        for u, v in _rulings(band.transpose(Image.Transpose.TRANSPOSE), 0.36)
    ]
    sides = [z for z in edges if first.right < z < rev.left and rev.left - z < 10]
    if len(sides) != 1:
        return
    right = round(sides[0]) - 1
    if right <= x + 30:
        return
    band = band.crop((0, 0, round((right - x) * band.width / (r - x)), band.height))
    edges = [
        y + u * (b - y) / band.height
        for u, v in _rulings(band, 0.52)
        if y + u * (b - y) / band.height > first.cy + 2
    ]
    if not edges:
        return
    box = x, round(label.bottom) + 1, right, math.floor(edges[0] - 0.4)
    if not (7 <= box[3] - box[1] <= 24 and box[1] < first.cy < box[3]):
        return
    verified = []
    for scale, smooth in ((7450, False), (8700, False), (5300, True), (6200, True)):
        crop = region(source, box, scale)
        if smooth:
            crop = crop.filter(ImageFilter.GaussianBlur(1.3))
        # Extend the OCR coordinate system by the same amount as the
        # white margin. Returned boxes remain on the original page.
        dx, dy = 9 * (right - x) / crop.width, 9 * (box[3] - box[1]) / crop.height
        padded = (x - dx, box[1] - dy, right + dx, box[3] + dy)
        row = [
            w
            for w in tess_words(api, ImageOps.expand(crop, border=9, fill=255), padded, 7)
            if w.token
        ]
        if len(row) != 1 or not reliable(row[0], 78):
            continue
        value = row[0]
        if value.text != printed:
            if drawing_number(value.text) and "/" in value.text:
                return
            continue
        if (
            abs(value.left - first.left) > 4
            or abs(value.cy - first.cy) > 3
            or abs(value.right - first.right) > 4
        ):
            continue
        verified.append(value)
        if len(verified) >= 2 and max(w.confidence for w in verified) >= 85:
            hit = title_hit(
                "drawing_id",
                min(verified, key=lambda w: w.confidence),
                "Drawing number (ruled cell)",
                "ocr",
            )
            hits.append({**hit, "pass": "detail"})
            return


def _location_code(words):
    """Read one row of named cells with a hyphenated location.

    Use the column positions, since a hyphen inside the location must not
    shift the type, role or serial into the adjacent column. The revision
    cell is a boundary, never a source of characters for the number.
    """
    pins = [w for w in words if w.token == "PIN" and w.cy > 835 and reliable(w, 85)]
    if len(pins) != 1:
        return
    pin = pins[0]
    h = pin.height
    if not 2.4 < h < 12:
        return
    headers = sorted(
        [w for w in words if w.token and pin.left - h < w.cx and abs(w.cy - pin.cy) < h * 0.62],
        key=lambda w: w.cx,
    )
    if len(headers) != 7 or headers[0] is not pin:
        return
    _, author, volume, place, kind, role, number = headers
    if (
        [volume.token, place.token, kind.token, role.token, number.token]
        != ["VOLUME", "LOCATION", "TYPE", "ROLE", "NUMBER"]
        or not all(reliable(w, 64) for w in (volume, kind, role, number))
        or author.token not in {"ORIGINATOR", "ONGINATOR"}
        or not reliable(author, 70)
    ):
        return
    above = [w for w in words if 0.8 * h < pin.cy - w.cy < 3.2 * h and reliable(w, 76)]
    if not any(
        a.token == "DRAWING"
        and abs(a.left - pin.left) < h
        and any(
            b.token in {"NO", "NUMBER"} and 0 <= b.left - a.right < h and abs(a.cy - b.cy) < h * 0.5
            for b in above
        )
        for a in above
    ):
        return
    bounds = [w for w in above if w.token == "REVISION" and 0 < w.left - number.right < 3 * h]
    if len(bounds) != 1:
        return
    values = sorted(
        [
            w
            for w in words
            if pin.left - h < w.cx < bounds[0].left
            and 1.1 * h < w.cy - pin.cy < 3.3 * h
            and w.token
        ],
        key=lambda w: w.left,
    )
    if len(values) != 7 or max(w.cy for w in values) - min(w.cy for w in values) > 0.55 * h:
        return
    for i, (v, label, pattern) in enumerate(
        zip(
            values,
            headers,
            (
                r"\d{4,8}",
                r"[A-Z]{2,6}",
                r"[A-Z0-9]{2,6}",
                r"[A-Z0-9]{2,8}(?:-[A-Za-z][A-Za-z0-9_]{1,20}){1,4}",
                r"[A-Z]{2}",
                r"[A-Z]{1,3}",
                r"\d{3,7}",
            ),
        )
    ):
        if (
            not re.fullmatch(pattern, v.text.strip("-"))
            or not reliable(v, 60)
            or not 0.65 * h < v.height < 2 * h
            or (abs(v.left - label.left) > 1.6 * h and abs(v.cx - label.cx) > 1.6 * h)
            or i
            and v.left < values[i - 1].right - 0.2 * h
        ):
            return
    if values[0].text.startswith("-") or values[-1].text.endswith("-"):
        return
    code = "-".join(v.text.strip("-") for v in values)
    if not drawing_number(code) or ambiguous_ocr_number(code):
        return
    return title_hit(
        "drawing_id", join(values), "Drawing number (location)", "ocr", value=code
    ), values


def _location_pair(words, fine):
    first, second = _location_code(words), _location_code(fine)
    if not first or not second or not _same_hit(first[0], second[0], 2):
        return
    if any(
        max(a.confidence, b.confidence) < 78 or abs(a.cx - b.cx) > 2
        for a, b in zip(first[1], second[1])
    ):
        return
    # Require the independent project reference above this table, with
    # the same digits and its own label. Never use it to fill a gap.
    pin = first[1][0]
    labels = [
        w
        for w in words
        if w.token == "REFERENCE"
        and reliable(w, 80)
        and abs(w.left - pin.left) < 12
        and 32 < pin.cy - w.cy < 155
    ]
    if len(labels) != 1:
        return
    label = labels[0]
    refs = [
        v
        for v in words
        if v.text.isdigit()
        and label.right < v.cx < first[1][-1].right
        and 0 < v.cy - label.cy < 20
        and reliable(v, 85)
    ]
    if len(refs) != 1 or refs[0].text != pin.text:
        return
    return {
        **first[0],
        "confidence": min(first[0]["confidence"], second[0]["confidence"]),
        "pass": "table",
    }


def _slash_fields(source, api, words, hits, warnings):
    """Confirm a separated serial and the independent title or sheet status."""
    if not printed_codes.suspect(words):
        return
    crops = [words]
    samples = []
    area = (734, 820, 987, 986)
    for edge in (4950, 6700):
        patch = region(source, area, edge)
        extra = tess_words(api, patch, area)
        crops.append(extra)
        warnings.extend(scan_warnings(extra))
        if pair := printed_codes.fields(extra):
            samples.append(pair)
    partial = [h for h in hits if any(printed_codes.fragment(h, ws) for ws in crops)]
    for h in partial:
        hits.remove(h)
    if len(samples) != 2:
        if partial:
            warnings.append("check_ocr_number")
        return
    (a, name, box), (b, other, confirm) = samples
    if max(abs(a.cx - b.cx), abs(a.cy - b.cy)) > 3 or a.text != b.text:
        if partial:
            warnings.append("check_ocr_number")
        return
    code = None
    if reliable(a, 78) and reliable(b, 78):
        code = title_hit("drawing_id", a, "Drawing number (slash-separated)", "ocr")
        code["confidence"] = min(a.confidence, b.confidence)
    elif a.text[0].isdigit() and min(a.confidence, b.confidence) >= 25:
        # Small slashes are low-confidence, even when the adjoining
        # characters are clear. Read the whole text as a single line.
        centre = (a.cy + b.cy) / 2
        rect = (a.left - 2.4, centre - 0.78 * a.height, a.right + 1.4, centre + 0.72 * a.height)
        if rect[2] < 1000 and rect[3] < 1000:
            same = []
            for edge in (5600, 7250):
                small = tess_words(api, region(source, rect, edge), rect, 7)
                if small and join(small, "").text == a.text and reliable(join(small), 80):
                    same.append(join(small, ""))
            if len(same) == 2:
                code = title_hit("drawing_id", a, "Drawing number (slash-separated)", "ocr")
                code["confidence"] = min(w.confidence for w in same)
    if code and not any(_same_hit(code, v) for v in hits if v["key"] == "drawing_id"):
        hits.append({**code, "pass": "detail"})
    elif partial and not code:
        warnings.append("check_ocr_number")
    if "check_status_options" in warnings or any(v["key"] == "document_type" for v in hits):
        return
    if mark := printed_codes.printed_title(name, other):
        hits.append(mark)
    elif box and confirm and max(abs(v - w) for v, w in zip(box, confirm)) < 4:
        pair = []
        for edge in (5600, 7950):
            found = tess_words(api, region(source, box, edge), box, 7)
            if (
                len(found) != 2
                or join(found).text.upper() != "AS BUILT"
                or not reliable(join(found), 90)
            ):
                return
            pair.append(join(found))
        if mark := printed_codes.printed_title(*pair):
            hits.append({**mark, "label": "As-built beside sheet number"})


def scan(source, api, hints=None, notes=None):
    im = region(source, CORNER)
    try:
        words = tess_words(api, im, CORNER) if im.getextrema()[0] < 244 else []
    except _DenseArea:
        # Photographs and text-heavy conditions can overflow the corner.
        # Restrict the retry to the lower grid. Do not use status text or
        # treat a partial area as confirmation of the document.
        warnings = ["check_dense_title", "ocr_detail_limit"]
        try:
            words = tess_words(api, region(source, DETAIL, 4800), DETAIL)
            cells = _in_context(recognise(words, "ocr"), DETAIL)
        except _DenseArea:
            return [], warnings
        checked = [v for v in cells if v["key"] in {"drawing_id", "revision"}]
        if len(checked) != 2 or len({v["key"] for v in checked}) != 2:
            return [], warnings
        repeat = tess_words(api, region(source, DETAIL, 6200), DETAIL)
        again = _in_context(recognise(repeat, "ocr"), DETAIL)
        if all(any(_same_hit(a, b) for b in again) for a in checked):
            return checked, warnings
        return [], warnings
    hits = _in_context(recognise(words, "ocr", component_pass(api, im, words)), CORNER)
    clipped = []
    if not any(h["key"] == "document_type" for h in hits):
        candidates = status_hits(words, anchors(words)[2], "ocr")
        hits.extend(_in_context(candidates, CORNER))
        clipped.extend(h for h in candidates if h not in hits)
    warnings = scan_warnings(words)
    incomplete = set()
    for current in hits[:]:
        if current["key"] != "drawing_id":
            continue
        hits.remove(current)
        if checked := printed_codes.wrapped_code(
            current, words, lambda rect, edge: tess_words(api, region(source, rect, edge), rect)
        ):
            hits.append(checked)
        else:
            incomplete.add(current["value"])
            warnings.append("check_ocr_number")
    if len(words) > 12:
        _grid_fields(source, api, words, hits, warnings)
        _ruled_number(source, api, words, hits, warnings)
        if (
            not incomplete
            and not warnings
            and not any(v["key"] == "drawing_id" for v in hits)
            and {"DIRECTION", "PW", "STAGE", "CODE"} <= {w.token for w in words}
        ):
            pair = component_grid.direction_pair(
                words,
                lambda rect, edge: region(source, rect, edge),
                lambda *args: tess_words(api, *args),
            )
            for cell in pair:
                if _struck_serial(source, cell, 0):
                    continue
                existing = [v for v in hits if v["key"] == cell["key"]]
                if not existing:
                    hits.append({**cell, "pass": "detail"})
                elif any(not _same_hit(v, cell) for v in existing):
                    warnings.append("check_ocr_revision")
                    hits[:] = [v for v in hits if v["key"] != cell["key"]]
        if not any(v["key"] == "document_type" for v in hits) and (
            mark := stamps.level_title(words)
        ):
            rect = (765, 699, 1000, 996)
            extra_words = tess_words(api, region(source, rect, 5200), rect)
            if (other := stamps.level_title(extra_words)) and _same_hit(mark, other):
                hits.append(min([mark, other], key=lambda v: v["confidence"]))
        if (
            not incomplete
            and not warnings
            and not any(v["key"] in {"drawing_id", "revision"} for v in hits)
            and any(w.token == "ORIGINATOR" for w in words)
        ):
            pair = component_grid.printed_pair(
                words,
                lambda rect, edge: region(source, rect, edge),
                lambda *args: tess_words(api, *args),
            )
            if pair and not any(_struck_serial(source, cell, 0) for cell in pair):
                hits.extend({**cell, "pass": "detail"} for cell in pair)
        if not incomplete and not any(v["key"] == "drawing_id" for v in hits):
            number = component_grid.printed_number(
                words,
                lambda rect, edge, mode: tess_words(api, region(source, rect, edge), rect, mode),
            )
            if number:
                hits.append({**number, "pass": "detail"})
            elif not any(v["key"] == "revision" for v in hits):
                hits.extend(
                    {**item, "pass": "detail"}
                    for item in component_grid.pin_cells(
                        words,
                        lambda rect, edge: region(source, rect, edge),
                        lambda *args: tess_words(api, *args),
                    )
                )
        if (
            {"CLASSIFICATION", "AS", "BUILT"} <= {w.token for w in words}
            and not any(v["key"] == "document_type" for v in hits)
            and not warnings
        ):
            mark = _repeated_mark(
                source, api, (785, 910, 994, 999), (6500, 8100), stamps.classification, warnings
            )
            if mark:
                hits.append(mark)
    if hints is not None and (hint := uncertain_stamp(words)):
        hints.append(hint)

    def has(name):
        return any(v["key"] == name for v in hits)

    # Give small ruled cells priority over repeated, expensive whole-footer
    # passes. A revision-history entry can only be a pointer for the reader.
    if any(printed_codes.fragment(v, words) and v["label"] == "Drawing number" for v in hits):
        hits = [
            v
            for v in hits
            if not (printed_codes.fragment(v, words) and v["label"] == "Drawing number")
        ]
        warnings.append("check_ocr_number")
    if (
        isinstance(source, Image.Image)
        and not incomplete
        and not {"check_ocr_conflict", "check_drawing_references"}.intersection(warnings)
        and not any(h.get("rotate_ccw") for h in hits)
    ):
        from . import serial_cells

        for cell in serial_cells.read(source, api, words, hits, warnings):
            if not _struck_serial(source, cell, 0):
                hits[:] = [v for v in hits if v["key"] != cell["key"]]
                hits.append(cell)
        if not has("document_type") and (panel := stamps.suitability_description(words)):
            x, y, c, b = panel["bbox"]
            rect = (max(0, x - 22), max(0, y - 8), min(1000, c + 11), min(1000, b + 2))
            mark = _repeated_mark(
                source, api, rect, (5800, 7600), stamps.suitability_description, warnings
            )
            if mark and _same_hit(panel, mark) and not warnings:
                hits.append(mark)
                if not has("revision") and (
                    issue := serial_cells.issue_below(source, api, words, mark)
                ):
                    if not _struck_serial(source, issue, 0):
                        hits.append(issue)
    if len(words) > 5 and (
        not has("drawing_id")
        or any(
            v["key"] == "drawing_id" and re.fullmatch(r"\d+/[A-Z]{1,4}", v["value"]) for v in hits
        )
    ):
        try:
            title, history = ruled_scans.footer(
                region(source, ruled_scans.FOOTER, 4320),
                lambda *args: tess_words(api, *args),
                notes,
                retry=lambda: region(source, ruled_scans.FOOTER, 4720),
            )
            if any(item["label"] == "Drawing number (condensed cell)" for item in title):
                warnings.append("check_ocr_revision")
            for item in title:
                if item["key"] == "drawing_id" and item["label"] == "Drawing number (ruled cell)":
                    hits[:] = [
                        v
                        for v in hits
                        if not (
                            v["key"] == "drawing_id"
                            and item["value"].startswith(v["value"] + "/")
                            and abs(item["bbox"][0] - v["bbox"][0]) < 4
                            and abs(item["bbox"][1] - v["bbox"][1]) < 4
                        )
                    ]
                if not has(item["key"]):
                    hits.append(item)
            if history and hints is not None and not has("document_type"):
                hints.insert(0, history)
                warnings.append("check_revision_history")
        except ValueError:
            warnings.append("ocr_detail_limit")
    if not has("drawing_id") and (code := ruled_scans.split_hyphens(words)):
        rect = (
            max(0, round(code.left) - 47),
            max(0, round(code.top) - 65),
            min(1000, round(code.right) + 55),
            min(1000, round(code.bottom) + 49),
        )
        repeat = tess_words(api, region(source, rect, 4700), rect)
        again = ruled_scans.split_hyphens(repeat)
        if (
            again
            and code.text == again.text
            and abs(code.cx - again.cx) < 1.5
            and abs(code.cy - again.cy) < 1.5
        ):
            hits.append(
                title_hit(
                    "drawing_id",
                    min([code, again], key=lambda w: w.confidence),
                    "Drawing number (separate hyphens)",
                    "ocr",
                )
            )
        else:
            warnings.append("check_ocr_number")
    if has("drawing_id") and not has("revision") and "check_ocr_revision" not in warnings:
        numbers = {v["value"] for v in hits if v["key"] == "drawing_id"}
        if len(numbers) == 1 and (issue := ruled_scans.last_issue(words, next(iter(numbers)))):
            box = (860, 912, 992, 997)
            repeat = tess_words(api, region(source, box, 5250), box)
            confirmed = ruled_scans.last_issue(repeat, next(iter(numbers)))
            if confirmed and _same_hit(issue, confirmed, 2):
                hits.append(min([issue, confirmed], key=lambda v: v["confidence"]))
            else:
                warnings.append("check_ocr_revision")
    if not has("drawing_id") and not has("revision") and 4 < len(words) <= 165:
        hits.extend(
            ruled_scans.archive_cells(
                words, lambda rect, edge: tess_words(api, region(source, rect, edge), rect)
            )
        )
    if not has("document_type") and "check_status_options" not in warnings:
        if status := ruled_scans.status_row(words, locate=True):
            a, t, b, u = status["bbox"]
            rect = (max(0, a - 72), max(0, t - 57), min(1000, b + 54), min(1000, u + 54))
            for edge in (7500, 8600):
                if (rect[2] - rect[0]) * (rect[3] - rect[1]) * edge**2 > 5_000_000_000_000:
                    break
                check = tess_words(api, region(source, rect, edge), rect)
                warnings.extend(scan_warnings(check))
                again = ruled_scans.status_row(check)
                if again and _same_hit(status, again):
                    hits.append(again)
                    if len(words) > 100 and not anchors(words)[0]:
                        warnings.append("ocr_detail_limit")
                    break
        if hints is not None and not hints and (weak := ruled_scans.damaged_hint(words)):
            hints.append(weak)
            if len(words) > 80 and sum(v.confidence >= 82 for v in words) < 0.25 * len(words):
                warnings.append("ocr_detail_limit")

    def inspect(rect, edge):
        patch = region(source, rect, edge)
        if patch.getextrema()[0] >= 244:
            return []
        extra = tess_words(api, patch, rect)
        warnings.extend(scan_warnings(extra))
        candidates = recognise(extra, "ocr")
        if not has("drawing_id") and (serial := centred_serial(extra)):
            tight = tuple(
                max(0, min(1000, n))
                for n in (
                    round(serial.left) - 16,
                    round(serial.top) - 7,
                    round(serial.right) + 16,
                    round(serial.bottom) + 7,
                )
            )
            if (tight[2] - tight[0]) * (tight[3] - tight[1]) <= 55_000:
                verification = tess_words(api, region(source, tight, 7200), tight, 7)
                if (
                    verification
                    and join(verification, "").text == serial.text
                    and reliable(join(verification), 82)
                    and abs(join(verification).cx - serial.cx) <= 4
                ):
                    candidates.append(
                        title_hit("drawing_id", serial, "Drawing number (continued)", "ocr")
                    )
        if not has("document_type") and any(
            v.token in {"ASBUILT", "ASBUILTS", "BUILT"} for v in extra
        ):
            candidates.extend(
                h
                for h in status_hits(extra, anchors(extra)[2], "ocr")
                if h["label"] == "As-built drawing title" and h not in candidates
            )
        valid = _in_context(candidates, rect)
        clipped.extend(h for h in candidates if h not in valid)
        for item in valid:
            if item.get("separate_mark") or not any(
                (x["key"], x["value"]) == (item["key"], item["value"]) for x in hits
            ):
                hits.append(item)
        if "check_status_options" in warnings and not any(h.get("separate_mark") for h in hits):
            hits.extend(
                h
                for h in _in_context(status_hits(extra, anchors(extra)[2], "ocr"), rect)
                if h.get("separate_mark")
            )
        return extra

    if (
        not has("drawing_id")
        and not has("revision")
        and (area := printed_codes.faded_locator(words))
    ):
        samples = []
        for edge in (5230, 6200):
            image = region(source, area, edge).point(lambda q: max(0, (q - 223) * 8))
            sample = tess_words(api, image, area)
            samples.append(sample)
            warnings.extend(scan_warnings(sample))
        hits.extend(printed_codes.faded_title(*samples))

    if not has("drawing_id"):
        if (
            not incomplete
            and isinstance(source, Image.Image)
            and not getattr(api, "stopped", False)
        ):
            from . import ruled_footer

            paired = ruled_footer.read(source, api)
            if paired:
                if len({v["value"] for v in hits + paired if v["key"] == "revision"}) > 1:
                    warnings.append("check_ocr_revision")
                    hits[:] = [v for v in hits if v["key"] != "revision"]
                else:
                    hits.extend(v for v in paired if not has(v["key"]))
    if not has("drawing_id"):
        # First try small labels at higher resolution, then a wide footer.
        # A wide template starting outside this crop must not contribute a
        # truncated revision. A complete drawing heading is required.
        fine = inspect(DETAIL, 8500)
        if not has("drawing_id") and (location := _location_pair(words, fine)):
            hits.append(location)
        if not has("drawing_id") and len(words) <= 165 and "ocr_detail_limit" not in warnings:
            wide = inspect(WIDE, 5200)
            if not has("drawing_id"):
                # Re-read compact divided blocks within a tighter crop.
                labels = anchors(words)[0] + anchors(fine)[0] + anchors(wide)[0]
                headings = [
                    w for w in labels if w.top > 865 and w.token not in ("DRAWING", "DRAWI")
                ]
                if headings and any(
                    w.token in {"ORIGINATOR", "VOLUME", "LOCATION"} for w in words + wide + fine
                ):
                    name = min(headings, key=lambda w: w.left)
                    if name.left < 740:
                        inspect(LOWER, 9500)
                    else:
                        x = max(0, round(name.left) - 8)
                        y = max(0, round(name.cy) - 8)
                        inspect((x, y, min(1000, x + 170), min(1000, y + 49)), 8400)
        if not has("drawing_id") and 5 <= len(words) <= 165 and not incomplete:
            from . import title_ink

            if code := title_ink.read(source, api, words, hits):
                hits.append(code)
                if not has("revision"):
                    warnings.append("check_missing_issue")
    if not has("drawing_id") and not has("revision"):
        rotated, flagged = _sideways(source, api)
        if rotated:
            hits = rotated
            warnings.extend(flagged)
        elif flagged:
            warnings.extend(flagged)
        elif not hits and not warnings and (side := _rotated_inset(source, api, words)):
            hits.append(side)
            warnings.append("check_orientation")
    if has("drawing_id") and not has("document_type") and "check_orientation" not in warnings:
        # Older record stamps are often to the left of the drawing number.
        foot = tess_words(api, region(source, FOOT), FOOT)
        candidates = status_hits(foot, anchors(foot)[2], "ocr")
        hits.extend(_in_context(candidates, FOOT))
        clipped.extend(h for h in candidates if h not in hits)
        warnings.extend(status_warnings(foot))
    turn = _reading_turn(hits, warnings)
    components = any(
        v["label"] == "Drawing number (components)" and v.get("pass") == "detail" for v in hits
    )
    if not turn and not components:
        _slash_fields(source, api, words, hits, warnings)
    if len(words) > 165 and not turn and not has("document_type"):
        extra, flags = _outlined_status(source, api)
        hits.extend(extra)
        warnings.extend(flags)
    cell = None if turn else component_grid.raised_cell(words, hits)
    if cell and not has("revision") and "check_ocr_conflict" not in warnings:
        if complete := component_grid.complete_issue(
            cell,
            lambda rect, edge: region(source, rect, edge),
            lambda *args: tess_words(api, *args),
        ):
            hits.append({**complete, "pass": "detail"})
    rescue(source, api, hits, warnings, turn, words, hints)
    if cell:
        # The wider footer can crop the prefix off a small raised issue.
        # A repeat of the same two digits does not establish the full code.
        _, value = cell
        for item in hits[:]:
            if item["key"] != "revision" or not item["value"].isdigit():
                continue
            left, top, right, bottom = item["bbox"]
            if (
                abs((top + bottom) / 2 - value.cy) < 3
                and value.left < left < right <= value.right + 2
            ):
                hits.remove(item)
                warnings.append("check_ocr_revision")
    if not turn and not has("revision") and "check_ocr_conflict" not in warnings:
        if raised := component_grid.printed_issue(
            words,
            hits,
            lambda rect, edge: region(source, rect, edge),
            lambda *args: tess_words(api, *args),
        ):
            hits.append({**raised, "pass": "detail"})
    if clipped and not turn and not has("document_type") and "check_status_options" not in warnings:
        _confirm_stamps(source, api, clipped, hits, warnings, turn)
    if not has("document_type") and "check_status_options" not in warnings:
        stamp_hits, flags = scan_stamp(source, api, turn)
        hits.extend(stamp_hits)
        warnings.extend(flags)
    if (
        len(words) <= 165
        or has("document_type")
        or ({"AS", "BUILT", "REVISIONS"} <= {v.token for v in words})
    ):
        _check_record_panels(source, api, hits, warnings, words, turn)
    if not turn:
        try:
            _left_stamp(source, api, words, hits, warnings)
            _upper_stamp(source, api, hits, warnings)
            _check_disclaimer(source, api, hits, words)
        except ValueError:
            warnings.append("ocr_detail_limit")
    hits = _safe_stamps(hits, warnings)
    if not turn and (conflict := competing_issue(words, "ocr")):
        for item in hits:
            if item["key"] == "document_type":
                item["issue_cell"] = conflict
                break
    if not turn and has("document_type") and proposed_title(words):
        for item in hits:
            if item["key"] == "document_type":
                item["mixed_title"] = True
                break
    if not turn and has("document_type") and construction_history(words):
        warnings.append("check_construction_history")
    if "check_drawing_references" in warnings:
        hits = [h for h in hits if h["key"] not in {"drawing_id", "revision"}]
    weak = [
        h
        for h in hits
        if h["key"] == "drawing_id"
        and h["label"] != "Drawing number (divided title)"
        and h["label"] != "Drawing number (printed cells)"
        and h["label"] != "Drawing number (location)"
        and (
            h["label"] == "Drawing number (components)"
            and h["confidence"] < 75
            or h["value"].count("-") >= 5
            and h["confidence"] < 83
        )
    ]
    if weak and (turn or len(weak) != 1 or not _confirm_components(source, api, weak[0])):
        warnings.append("check_ocr_number")
        hits = [h for h in hits if h["key"] != "drawing_id"]
    if (
        len(words) > 165
        and "ocr_detail_limit" not in warnings
        and any(h["label"] == "Drawing number (divided title)" for h in hits)
    ):
        warnings.append("ocr_detail_limit")
    if hints is not None and not (
        hints or turn or has("document_type") or "check_status_options" in warnings
    ):
        if hint := _framed_hint(source, api):
            hints.append(hint)
        elif (
            not components
            and not any(v["label"] == "Drawing number (divided title)" for v in hits)
            and (hint := _footer_hint(source, api, words))
        ):
            hints.append(hint)
    serials = [h for h in hits if h["key"] == "drawing_id"]
    if len(serials) > 4 or any(
        ambiguous_ocr_number(item["value"])
        or item["value"] in incomplete
        or re.fullmatch(r"\d+/[A-Z]{1,4}", item["value"])
        or (not turn and printed_codes.fragment(item, words))
        or not _serial_extent(source, api, item)
        for item in serials
    ):
        warnings.append("check_ocr_number")
        hits = [item for item in hits if item["key"] != "drawing_id"]
    if (
        not turn
        and not has("drawing_id")
        and any(
            w.cy > 915
            and w.cx > 810
            and re.match(r"[A-Z]{1,4}\d{2,5}(?:-[A-Z0-9]{2,7}){3,}", w.text)
            for w in words
        )
    ):
        warnings.append("check_marked_title")
    if "check_ocr_revision" in warnings:
        hits = [item for item in hits if item["key"] != "revision"]
    elif not turn and len(serials) == 1 and not has("revision") and has("drawing_id"):
        if rev := printed_codes.adjacent_revision(
            serials[0],
            lambda box, size, mode: tess_words(api, region(source, box, size), box, mode),
        ):
            if not _struck_serial(source, rev, 0):
                hits.append(rev)
    return hits, sorted(set(warnings))


def _upright(source, rect, edge, turn):
    if not turn:
        return region(source, rect, edge)
    return region(source, _turned_box(rect, turn), edge).transpose(
        Image.Transpose.ROTATE_90 if turn == 90 else Image.Transpose.ROTATE_270
    )


def _figure_words(source, api, x, y, edge, turn):
    rect = (max(0, x - 32), max(0, y - 14), min(1000, x + 32), min(1000, y + 1))
    img = _upright(source, rect, edge, turn)
    if img.getextrema()[0] >= 240:
        return []
    return tess_words(api, img, rect, 6)


def _check_figure(source, api, x, y, turn, note, rule):
    """Require two consistent, isolated OCR readings at different scales."""
    broad = _figure_words(source, api, x, y, 7000, turn)
    a = dim.centre_word(broad, x, y)
    if a:
        other = _figure_words(source, api, x, y, 8600, turn)
        b = dim.centre_word(other, x, y)
        if b:
            if a.text == b.text:
                return dim.callout(min((a, b), key=lambda h: h.confidence), note, rule, "ocr")
            return
        broad = [*broad, *other]
    # A short dimension chain can run through the next numeral. Retry
    # *inside* the two witnesses, leaving the rule out of the crop. Do not
    # drop a qualifier, digit or decimal point at the edge of the new crop.
    span = rule[2] - rule[0]
    if (
        not 30 <= span < 68
        or y < 13
        or any(
            v.token in {"MIN", "MAX", "MINIMUM", "MAXIMUM", "APPROX", "NOMINAL", "TYP", "NOT"}
            or re.search(r"[*±≈~≤≥<>]|\d[.,]\d", v.text)
            for v in broad
        )
    ):
        return
    inset = span * 0.43
    rect = (x - inset, y - 12, x + inset, y - 1.2)
    repeated = []
    for edge in (7000, 8600):
        patch = _upright(source, rect, edge, turn)
        ws = tess_words(api, patch, rect, 6)
        v = dim.centre_word(ws, x, y)
        if (
            not v
            or len(ws) != 1
            or v.left <= rect[0] + 2
            or v.right >= rect[2] - 2
            or v.top <= rect[1] + 0.3
            or (a and a.text != v.text)
        ):
            return
        repeated.append(v)
    if repeated[0].text == repeated[1].text:
        fig = min(repeated, key=lambda h: h.confidence)
        return dim.callout(fig, note, rule, "ocr")


def _isolated_conflict(source, api, turn, reading):
    """A broad line read can repeat a substitution at both magnifications.

    Check a tight crop independently of the neighbouring symbols. Only use
    conflicting results to withhold a candidate, never to correct a digit.
    """
    from ..bridge_check.linework import agreed, votes

    if not isinstance(api, _OCRSession) or reading["method"] != "ocr":
        return
    x, t, r, b = reading["bbox"]
    if not (2 < x < r < 998 and 2 < t < b < 998 and 2 <= b - t <= 22 and 3 <= r - x <= 60):
        return
    # Use an independent resampling of the source, not the ruled-line patch.
    rect = (x - 1, t - 1, r + 1, b + 1)
    crop = _upright(source, rect, 4200, turn)
    if min(crop.size) < 8 or crop.getextrema()[0] > 190:
        return
    token = agreed(votes(crop, (2, 1, crop.width - 2, crop.height - 1), api))
    if token and token != reading["raw"] and token.isdigit() and len(token) == len(reading["raw"]):
        return token


def _confirmed_figure(source, api, x, y, turn, note, rule, disputes, issues):
    reading = _check_figure(source, api, x, y, turn, note, rule)
    if not reading or not (other := _isolated_conflict(source, api, turn, reading)):
        return reading
    if disputes is not None:
        disputes.append(
            {
                "method": "ocr",
                "bbox": _turned_box(reading["bbox"], turn) if turn else reading["bbox"],
                "rotate_ccw": turn,
                "wide_read": reading["raw"],
                "isolated_read": other,
                "review_required": True,
            }
        )
    if "check_dimension_conflict" not in issues:
        issues.append("check_dimension_conflict")


def _disputed(box, disputes, turn):
    """An alternative detection at the same position cannot resolve a conflict."""
    x, y, r, b = _turned_box(box, turn) if turn else box
    for item in disputes:
        a, t, end, z = item["bbox"]
        if min(r, end) >= max(x, a) and min(b, z) >= max(y, t):
            return True
    return False


def _lower_units(source, api, turn):
    """Confirm general notes at the foot of older section drawings."""
    rect = (6, 731, 279, 949)
    first = _upright(source, rect, 5500, turn)
    if first.getextrema()[0] >= 244:
        return []
    notes = dim.unit_notes(tess_words(api, first, rect), "ocr")
    if not notes:
        return []
    second = _upright(source, rect, 7000, turn)
    check = dim.unit_notes(tess_words(api, second, rect), "ocr")
    if len({n["unit"] for n in notes + check}) > 1:
        return notes + check  # report a conflict, never select just one
    return [
        n
        for n in notes
        if any(
            n["raw"].casefold() == m["raw"].casefold()
            and max(abs(a - b) for a, b in zip(n["bbox"], m["bbox"])) <= 3
            for m in check
        )
    ]


def _faint_rules(overview, rules):
    """Join strokes that alternate between adjacent rows in a downsampled scan."""
    if len(rules) >= 6 or sum(overview.histogram()[237:]) < 0.73 * overview.width * overview.height:
        return []
    ink = ImageChops.darker(overview, ImageChops.offset(overview, 0, -1))
    additional = dim.rules(ink.point(lambda v: 0 if v < 237 else 255))
    return [
        (x, y, r)
        for x, y, r in additional
        if not any(abs(x - u) < 4 and abs(y - v) < 4 for u, v, _ in rules)
    ][:6]


def _read_labels(source, api, words, note, turn):
    """Recheck marginal digits against a closer crop, requiring the same value AND unit."""
    retries = 0
    for item in dim.labelled(words, "ocr", note, threshold=65):
        if item["confidence"] >= 85 or (
            item["unit_basis"] == "table_heading" and item["confidence"] >= 78
        ):
            yield item
            continue
        if retries >= 4:
            continue
        retries += 1
        x, y, r, b = item["bbox"]
        u, t, _, v = item["label_bbox"]
        bounds = (
            max(0, u - 47),
            max(0, min(t, y) - 20),
            min(1000, r + 70),
            min(1000, max(b, v) + 20),
        )
        patch = enhance(_upright(source, bounds, 4600, turn))
        closer = tess_words(api, patch, bounds)
        choices = [
            other
            for other in dim.labelled(
                closer, "ocr", note, threshold=78 if item["confidence"] >= 78 else 85
            )
            if other["kind"] == item["kind"]
            and other["printed_unit"] == item["printed_unit"]
            and other["unit_basis"] == item["unit_basis"]
            and other["value_mm"] == item["value_mm"]
            and max(abs(a - b) for a, b in zip(other["bbox"], item["bbox"])) < 12
            and abs(sum(other["bbox"][1::2]) - sum(item["bbox"][1::2])) < 9
        ]
        if len(choices) == 1:
            yield {**choices[0], "pass": "detail"}


def _focused_dimensions(source, api, words, turn):
    """Recover small print only from repeatable, named details in the same position."""
    areas = []
    for w in words:
        if w.token == "THICK" and reliable(w, 45):
            if not any(
                re.fullmatch(r"\d{1,3}(?:\.\d+)?mm", v.text, re.I)
                and reliable(v, 65)
                and abs(w.cy - v.cy) < v.height
                and 0 < w.left - v.left < 5 * v.height
                for v in words
            ):
                continue
            offsets = (-74, -38, 91, 36)
            kinds = {"thickness"}
        elif w.token == "OVERALL" and reliable(w, 25) and w.height < 10:
            # A low-quality heading is just a search location. Never use
            # its associated digits as corroboration.
            if not any(
                re.fullmatch(r"\d+\.\d{2,3}m", v.text, re.I)
                and reliable(v, 55)
                and abs(w.cy - v.cy) < 3 * w.height
                and 12 < v.left - w.right < 155
                for v in words
            ):
                continue
            offsets = (-30, -35, 185, 51)
            kinds = {"length", "width", "height"}
        elif (
            w.token == "WIDTH"
            and w.text.endswith(":")
            and reliable(w, 80)
            and any(
                v.token == "DIMENSIONS"
                and abs(v.left - w.left) < 3 * w.height
                and 0 < w.cy - v.cy < 4 * w.height
                and reliable(v, 85)
                for v in words
            )
        ):
            offsets = (-48, -66, 202, 60)
            kinds = {"width", "height"}
        else:
            continue
        x, y = round(w.left), round(w.cy)
        if any(abs(x - a) < 14 and abs(y - b) < 32 for a, b in areas):
            continue
        if len(areas) >= 3:
            break
        areas.append((x, y))
        a, b, c, d = offsets
        rect = (max(0, x + a), max(0, y + b), min(1000, x + c), min(1000, y + d))

        def read(edge):
            patch = enhance(_upright(source, rect, edge, turn))
            detail = tess_words(api, patch, rect)
            return [
                item
                for item in dim.labelled(detail, "ocr", threshold=85)
                if item["kind"] in kinds
                and item["confidence"] >= 85
                and abs(item["label_bbox"][0] - x) < 14
                and abs(item["label_bbox"][1] - y) < 36
                and rect[0] + 5 < item["bbox"][0]
                and item["bbox"][2] < rect[2] - 4
                and rect[1] + 4 < item["bbox"][1]
                and item["bbox"][3] < rect[3] - 4
            ]

        first = read(5500)
        if not first:
            continue
        second = read(7600)
        for item in first:
            if any(
                (v["kind"], v["value_mm"], v["printed_unit"], v["label"])
                == (item["kind"], item["value_mm"], item["printed_unit"], item["label"])
                and max(abs(a - b) for a, b in zip(item["bbox"], v["bbox"])) <= 3
                and max(abs(a - b) for a, b in zip(item["label_bbox"], v["label_bbox"])) <= 4
                for v in second
            ):
                yield {**item, "pass": "detail"}


def _sign_schedule(source, api, words, turn):
    tokens = {w.token for w in words if reliable(w, 80)}
    if not {"POSTS", "FOUNDATIONS", "DIAMETER", "LENGTH", "MM"} <= tokens:
        return
    posts = [w for w in words if w.token == "POSTS"]
    if len(posts) != 1:
        return
    x, y = round(posts[0].left), round(posts[0].cy)
    rect = max(0, x - 50), max(0, y - 107), min(1000, x + 422), min(1000, y + 127)
    confirmed = []
    for edge in (3800, 4600):
        patch = enhance(_upright(source, rect, edge, turn))
        detailed = tess_words(api, patch, rect)
        confirmed.append(list(dim.sign_grid(detailed)))
    # The overview may supply the second reading for a weak row.
    initial = list(dim.sign_grid(words))
    for item in max(confirmed, key=len):

        def agrees(candidate):
            return (
                item["label"] == candidate["label"]
                and item["raw"] == candidate["raw"]
                and all(
                    max(abs(a - b) for a, b in zip(one, two)) <= 4
                    for one, two in (
                        (item["bbox"], candidate["bbox"]),
                        (item["label_bbox"], candidate["label_bbox"]),
                        (item["unit_note"]["bbox"], candidate["unit_note"]["bbox"]),
                    )
                )
            )

        batches = [initial, *confirmed]
        if any(
            v["label"] == item["label"] and v["raw"] != item["raw"]
            for batch in batches
            for v in batch
        ):
            continue
        if sum(any(agrees(v) for v in batch) for batch in batches) >= 2:
            yield {**item, "pass": "table"}


def _detail_tables(source, api, words, readings, turn):
    """Recover faint schedules from an overview label. Require two agreeing readings."""
    anchors = []
    for w in words:
        if w.token not in {"WIDTH", "OVERALL"} or not 3 < w.height < 22:
            continue
        if w.token == "OVERALL":
            if not any(
                (
                    other.token == "LENGTH"
                    and 0 <= other.left - w.right < w.height
                    and abs(other.cy - w.cy) < w.height * 0.55
                )
                or (
                    other.token == "OVERALL"
                    and abs(w.left - other.left) < w.height
                    and w.height * 0.6 < other.cy - w.cy < w.height * 2.5
                )
                for other in words
            ):
                continue
        elif not any(
            (other.token in {"MM", "CM"} or re.fullmatch(r"\d+(?:\.\d+)?mm[.,]?", other.text, re.I))
            and 0 <= other.left - w.right < 4 * w.height
            and abs(other.cy - w.cy) < w.height * 0.6
            or (
                other.token == "HEIGHT"
                and abs(other.left - w.left) < w.height
                and 0.65 * w.height < other.cy - w.cy < 2.7 * w.height
            )
            for other in words
        ):
            continue
        if any(
            h["kind"] == ("width" if w.token == "WIDTH" else "length")
            and abs(h["label_bbox"][0] - w.left) < 6
            and abs(h["label_bbox"][1] - w.top) < 6
            for h in readings
        ) and any(
            h["kind"] == ("height" if w.token == "WIDTH" else "width")
            and abs(h["label_bbox"][0] - w.left) < 6
            and w.top <= h["label_bbox"][1] < w.top + 40
            for h in readings
        ):
            continue
        if any(abs(v.left - w.left) < 9 and abs(v.cy - w.cy) < 30 for v in anchors):
            continue
        anchors.append(w)
        if len(anchors) == 3:
            break
    for w in anchors:
        x, y = round(w.left), round(w.cy)
        rect = (max(0, x - 30), max(0, y - 25), min(1000, x + 190), min(1000, y + 45))

        def read(edge):
            crop = _upright(source, rect, edge, turn)
            detail = tess_words(api, enhance(crop), rect)
            return [
                h
                for h in dim.labelled(detail, "ocr", threshold=82)
                if h["kind"] in {"length", "width", "height"}
                and abs(h["label_bbox"][0] - w.left) < 9
                and y - 12 <= h["label_bbox"][1] < rect[3] - 7
                and h["bbox"][2] < rect[2] - 3
            ]

        first = read(3800)
        if not first:
            first = read(5100)
            if not first:
                continue
        second = read(4600)
        for h in first:
            if any(
                (k["kind"], k["printed_unit"], k["unit_basis"], k["value_mm"])
                == (h["kind"], h["printed_unit"], h["unit_basis"], h["value_mm"])
                and max(abs(u - v) for u, v in zip(k["bbox"], h["bbox"])) <= 5
                for k in second
            ) or any(
                v.text == h["raw"]
                and reliable(v, 78)
                and abs(v.left - h["bbox"][0]) < 5
                and abs(v.top - h["bbox"][1]) < 5
                for v in words
            ):
                yield {**h, "pass": "table"}


def _overview_stamp(source, api, words, hits, issues, turn):
    """Confirm isolated display lettering away from the conventional title area."""
    if not words or any(h["key"] == "document_type" for h in hits):
        return
    flags = status_warnings(words)
    issues.extend(v for v in flags if v not in issues)
    if "check_status_options" in issues:
        return
    candidates = status_hits(words, anchors(words)[2], "ocr")
    _confirm_stamps(source, api, candidates, hits, issues, turn)


def _confirm_stamps(source, api, candidates, hits, issues, turn):
    """Require the same lettering and position inside a wider crop."""
    for item in candidates[:2]:
        x, y, r, b = item["bbox"]
        if item["confidence"] < 85 or b - y < 10:
            continue
        rect = (max(0, x - 100), max(0, y - 60), min(1000, r + 100), min(1000, b + 60))
        if (rect[2] - rect[0]) * (rect[3] - rect[1]) > 250_000:
            continue
        crop = _upright(source, rect, 4200, turn)
        detail = tess_words(api, enhance(crop), rect)
        flags = status_warnings(detail)
        issues.extend(v for v in flags if v not in issues)
        valid = _in_context(status_hits(detail, anchors(detail)[2], "ocr"), rect)
        for h in _safe_stamps(valid, issues):
            if h["confidence"] < 85 or max(abs(a - b) for a, b in zip(item["bbox"], h["bbox"])) > 7:
                continue
            if turn:
                _map_mark(h, lambda box: _turned_box(box, turn))
                h["rotate_ccw"] = turn
            hits.append({**h, "pass": "stamp"})
            return


def _stack_details(source, api, turn):
    """Dense cross sections can exceed the whole-sheet word budget."""
    rect = (16, 115, 355, 299)

    def read(edge):
        im = _upright(source, rect, edge, turn)
        words = tess_words(api, im, rect)
        return list(dim.course_stack(words))

    first = read(6200)
    if not first:
        return []
    second = read(7200)
    return [
        a
        for a in first
        if any(
            a["label"] == b["label"]
            and a["raw"] == b["raw"]
            and max(abs(x - y) for x, y in zip(a["bbox"], b["bbox"])) <= 3
            and max(abs(x - y) for x, y in zip(a["label_bbox"], b["label_bbox"])) <= 4
            for b in second
        )
    ]


def _figure_visible(overview, item):
    """Reject an empty text-layer box. Ink alone cannot confirm the numeral."""
    rect = tuple(round(v * overview.size[i % 2] / 1000) for i, v in enumerate(item["bbox"]))
    left, top, right, bottom = rect
    if not (0 <= left < right <= overview.width and 0 <= top < bottom <= overview.height):
        return False
    dark, light = overview.crop(rect).getextrema()
    return light - dark >= 8


def _same_figure(a, b):
    """Coalesce one printed occurrence and preserve separate measurements."""
    if a["kind"] != b["kind"]:
        if "unassigned" not in {a["kind"], b["kind"]}:
            return False
        return all(
            min(z, d) - max(x, lft) >= 0.8 * max(z - x, d - lft)
            for x, z, lft, d in ((*a["bbox"][axis::2], *b["bbox"][axis::2]) for axis in (0, 1))
        )
    # A vertical row and an oriented PDF text run can locate the exact
    # same figure. Their explanatory notes may differ. Compare the values
    # downstream so conflicting digits still suppress both readings.
    if a["bbox"] == b["bbox"]:
        return True
    if (
        a.get("pass") == b.get("pass") == "detail"
        and a.get("method") == b.get("method") == "ocr"
        and max(abs(x - y) for x, y in zip(a["bbox"], b["bbox"])) <= 1
    ):
        return True
    if a["method"] != b["method"]:
        for axis in (0, 1):
            x, r = a["bbox"][axis::2]
            u, z = b["bbox"][axis::2]
            if min(r, z) - max(x, u) < 0.72 * min(r - x, z - u):
                break
        else:
            return True
    return (
        max(abs(x - y) for x, y in zip(a["bbox"], b["bbox"])) < 5
        and abs(sum(a["bbox"][1::2]) - sum(b["bbox"][1::2])) < 4
        and a.get("context") == b.get("context")
    )


def _dimensions(
    source,
    words,
    api,
    issues,
    turn=0,
    hits=None,
    columns=(),
    oblique=(),
    scan_units=(),
    inset=None,
    inset_api=None,
    vector_only=None,
    disputes=None,
    vertical_text=None,
    direct_paths=None,
    search_spots=(),
    detail_areas=(),
    vertical_areas=(),
    outline_figures=(),
    plotted=(),
    repeated_widths=(),
):
    """Keep visual annotations independent of the fields used to compare records."""
    if turn:
        # A sideways image may carry a text layer in the original orientation.
        # Never mix that layer with the transformed crops.
        words = []
    native = dim.unit_notes(words, "layout")
    notes = list(native)
    if turn:
        plotted = ()
    plotted_notes = [h["unit_note"] for h in plotted if h.get("unit_note")]
    # A note from an outlined view must never supply a missing unit to
    # a different extraction path. Compare it with all other visible notes.
    if not turn:
        notes.extend(scan_units)
    scan_words = []
    details = []
    rules = []
    overview = None
    profile = []
    if api is not None:
        if detail_areas and not (words or turn or plotted_notes):
            from . import outlined_notes

            try:
                details.extend(outlined_notes.details(source, api, detail_areas))
            except (ValueError, OverflowError):
                issues.append("ocr_detail_limit")
        # A fully outlined section with a confirmed stack can contain
        # thousands of strokes. Keep the broad status and unit check but
        # leave the small lettering to the paired detail reads.
        stack = sum(v["kind"] == "thickness" for v in details) >= 3
        overview = _upright(source, (0, 0, 1000, 1000), 1600 if stack else 2100, turn)
        if (
            not words
            and not turn
            and any(
                v["label"] == "Drawing number (components)" and v.get("pass") == "detail"
                for v in hits or ()
            )
        ):
            from . import profile_pipes

            profile.extend(profile_pipes.read(source, overview, api))
        rules = dim.rules(overview)
        # Find printed labels, including those outside the title block, at a bounded scale.
        # Dense map symbols are not useful input to whole-page label OCR.
        corrected = enhance(overview)
        ink = sum(corrected.histogram()[:210]) / (overview.width * overview.height)
        if (
            overview.getextrema()[0] < 250
            and ink < 0.225
            and (
                len(words) < 300
                or (len(words) < 1600 and sum(len(w.text) == 1 for w in words) > 0.80 * len(words))
            )
            and "ocr_detail_limit" not in issues
        ):
            try:
                scan_words = tess_words(api, corrected, (0, 0, 1000, 1000))
                notes.extend(dim.unit_notes(scan_words, "ocr"))
                if hits is not None:
                    _overview_stamp(source, api, scan_words, hits, issues, turn)
            except ValueError:
                issues.append("ocr_detail_limit")
        split_title = any(
            h["label"] in {"Drawing number (divided title)", "Revision (divided title)"}
            for h in hits or ()
        )
        if (
            not words
            and not stack
            and (
                ("ocr_detail_limit" in issues and not scan_words and not split_title)
                or any(
                    w.token in {"SUBBASE", "BINDER", "COURSE", "CAPPING"}
                    and w.left < 350
                    and w.top < 300
                    for w in scan_words
                )
            )
        ):
            try:
                details.extend(_stack_details(source, api, turn))
            except ValueError:
                if "ocr_detail_limit" not in issues:
                    issues.append("ocr_detail_limit")
        if (
            not native
            and not plotted_notes
            and not profile
            and (
                rules or ("ocr_detail_limit" not in issues and len(scan_words) < 200) or split_title
            )
        ):
            for rect in ((760, 16, 997, 218), (15, 16, 260, 218)):
                img = _upright(source, rect, 7100, turn)
                if img.getextrema()[0] < 244:
                    try:
                        corner = tess_words(api, img, rect)
                        notes.extend(dim.unit_notes(corner, "ocr"))
                        if wrapped := ruled_scans.wrapped_note(
                            corner,
                            lambda pieces, levels: scan_callouts.verified_unit(
                                img, rect, lambda *args: tess_words(api, *args), pieces, levels
                            ),
                        ):
                            notes.append(wrapped)
                        if pipes := list(dim.pipe_details(corner, "ocr")):
                            second = tess_words(
                                api, enhance(_upright(source, rect, 5800, turn)), rect
                            )
                            repeated = list(dim.pipe_details(second, "ocr"))
                            for item in pipes:
                                a, t, b, u = item["label_bbox"]
                                if min(a - rect[0], t - rect[1], rect[2] - b, rect[3] - u) < 8:
                                    continue
                                if any(
                                    other["value_mm"] == item["value_mm"]
                                    and other["printed_unit"] == item["printed_unit"]
                                    and max(abs(i - j) for i, j in zip(item["bbox"], other["bbox"]))
                                    <= 3
                                    for other in repeated
                                ):
                                    details.append({**item, "pass": "detail"})
                    except ValueError:
                        issues.append("ocr_detail_limit")
                        # A further unit note may disagree with the first one.
                        notes.clear()
                        break
    if (
        api is not None
        and rules
        and not words
        and not profile
        and not plotted_notes
        and "ocr_detail_limit" not in issues
    ):
        try:
            notes.extend(_lower_units(source, api, turn))
        except ValueError:
            # If we cannot inspect an additional unit note, don't assign
            # that unit to an unlabelled number.
            issues.append("ocr_detail_limit")
            notes.clear()
    note = notes[0] if notes else None
    if len({n["unit"] for n in notes + plotted_notes}) > 1:
        note = None
        issues.append("check_dimension_units")
    results = list(dim.labelled(words, "layout", note))
    if not turn and note and note["unit"] == "m":
        results.extend(repeated_widths)
    results.extend(profile)
    results.extend(outline_figures)
    results.extend(
        v for v in plotted if not v.get("unit_note") or "check_dimension_units" not in issues
    )
    if (
        api is not None
        and not turn
        and hits
        and not words
        and "check_dimension_units" not in issues
        and not getattr(api, "stopped", False)
    ):
        from . import scan_widths

        try:
            results.extend(scan_widths.read(source, api, hits, note))
        except (ValueError, OverflowError):
            issues.append("ocr_detail_limit")
    if (
        (search_spots or vertical_areas)
        and api is not None
        and not plotted_notes
        and not turn
        and source is not None
        and "check_dimension_units" not in issues
        and not getattr(api, "stopped", False)
    ):
        from . import outlined_notes, profile_vertical

        try:
            if not words and vertical_areas:
                results.extend(profile_vertical.read(source, api, vertical_areas, note, issues))
            if not words and search_spots and "check_dimension_units" not in issues:
                results.extend(outlined_notes.read(source, api, search_spots, note, issues))
        except ValueError:
            issues.append("ocr_detail_limit")
    if not turn and words and len(words) <= 2600:
        from . import route_notes, section_callouts

        if note is None:
            dim.check_large_sizes(words, vertical_text, issues)
        if any(
            re.fullmatch(r"\d{7,}", v.text)
            and v.cx < 820
            and v.height >= 3
            and v.right - v.left < len(v.text) * 0.34 * v.height
            and any(
                z.token in {"VERGE", "LANE", "CARRIAGEWAY"}
                and abs(v.cx - z.cx) < 2 * v.height
                and abs(z.cy - v.cy) < 3 * v.height
                for z in words
            )
            for v in words
            if 2 <= v.height <= 11
        ):
            issues.append("check_crowded_widths")
        results.extend(section_callouts.read(words, vertical_text, note, results, _turned_box))
        results.extend(route_notes.read(words, vertical_text, note, results, _turned_box))
        if source is not None and not isinstance(source, Image.Image):
            from . import profile_lines

            try:
                results.extend(
                    profile_lines.read(
                        source, words, vertical_text, note, results, transform, _turned_box
                    )
                )
            except (ArithmeticError, ValueError, RuntimeError, OSError):
                issues.append("check_dimension_unreadable")
        if source is not None and any(
            v["label"] == "Minimum internal bridge width" for v in results
        ):
            from . import deck_details

            try:
                results.extend(deck_details.paired_plan(source, words, results))
            except (ValueError, RuntimeError, OSError):
                issues.append("check_dimension_position")
        if any(item["label"] == "Printed deck width (sum differs)" for item in results):
            issues.append("check_dimension_sum")
    if columns and not turn:
        results.extend(dim.schedule_row(words, columns))
    results.extend(details)
    if source is not None and any(
        dim.VALUE.fullmatch(w.text) and w.text.lower().endswith("m") for w in words
    ):
        if api is None:
            overview = region(source, (0, 0, 1000, 1000), 2100)
        results.extend(dim.inline_figures(words, overview))
        results.extend(dim.landing_lengths(words, overview))
    # Keep the overview for stamps and conflicting units. The plotted
    # reader has already checked labels and arrow endpoints on these CAD
    # sections. Do not re-read them as unrelated scan fragments.
    if plotted_notes and not words:
        scan_words = []
        api = None
        rules = []
    if scan_words:
        try:
            results.extend(_read_labels(source, api, scan_words, note, turn))
            results.extend(_sign_schedule(source, api, scan_words, turn))
            results.extend(_detail_tables(source, api, scan_words, results, turn))
        except _TimeLimit:
            issues.append("ocr_detail_limit")
        if len(results) < dim.MAX_PER_PAGE:
            try:
                results.extend(_focused_dimensions(source, api, scan_words, turn))
                if len(words) < 50 and len(results) < dim.MAX_PER_PAGE:
                    for check in (scan_notes.confirmed, scan_schedules.confirmed):
                        results.extend(
                            check(
                                scan_words,
                                lambda rect, edge: _upright(source, rect, edge, turn),
                                lambda image, rect, mode: tess_words(api, image, rect, mode),
                                enhance,
                            )
                        )
            except ValueError:
                issues.append("ocr_detail_limit")
    if source is not None and note and note["unit"] == "mm" and not plotted_notes:
        if api is None:
            if overview is None:
                overview = region(source, (0, 0, 1000, 1000), 2100)
            rules = dim.rules(overview)
        elif not words and note["method"] == "ocr":
            rules.extend(_faint_rules(overview, rules))
        for x, y, rule in rules[:12]:
            reading = None
            fig = dim.centre_word(words, x, y)
            if fig:
                reading = dim.callout(fig, note, rule, "layout")
            elif api is not None:
                try:
                    reading = _confirmed_figure(
                        source, api, x, y, turn, note, rule, disputes, issues
                    )
                except _TimeLimit:
                    break
            if reading:
                results.append(reading)
        if (
            api is not None
            and not turn
            and note["method"] == "ocr"
            and len(results) < dim.MAX_PER_PAGE
        ):
            # Vertical callouts on upright scans read from bottom to top.
            # The note stays in page space. Only the numeral and line turn.
            vertical = dim.rules(overview.transpose(Image.Transpose.ROTATE_270))
            for x, y, rule in vertical[:5]:
                try:
                    reading = _confirmed_figure(
                        source, api, x, y, 270, note, rule, disputes, issues
                    )
                except _TimeLimit:
                    break
                if reading:
                    reading["label"] = "Vertical dimension"
                    for field in ("line_bbox", "bbox"):
                        reading[field] = _turned_box(reading[field], 270)
                    reading["rotate_ccw"] = 270
                    results.append(reading)
    figure_api = inset_api if inset else api
    if (
        not turn
        and api is not None
        and not words
        and scan_words
        and not getattr(api, "stopped", False)
    ):
        from .span_chain import read as read_spans

        try:
            results.extend(
                read_spans(source, scan_words, lambda *args: tess_words(api, *args), dim._candidate)
            )
        except ValueError:
            issues.append("ocr_detail_limit")
    if (
        source is not None
        and not turn
        and figure_api is not None
        and not getattr(figure_api, "stopped", False)
        and (
            (inset and inset_api is not None)
            or (
                not words
                and note
                and note["unit"] == "mm"
                and note["method"] == "ocr"
                and len(results) < dim.MAX_PER_PAGE
            )
        )
    ):
        try:
            results.extend(
                scan_callouts.read(
                    _scan_image(source),
                    lambda *args: tess_words(figure_api, *args),
                    dim._candidate,
                    _turned_box,
                    note=note,
                    inset=inset,
                )
            )
        except ValueError:
            issues.append("ocr_detail_limit")
    if not turn and (oblique or overview is not None or (words and note and note["unit"] == "m")):
        results.extend(
            bridge_sections.geometry(oblique, words, note, overview, list(results), dim._candidate)
        )
        if note and source is not None and not isinstance(source, Image.Image):
            from .dimension_lines import dense_callouts, interrupted

            try:
                results.extend(
                    interrupted(
                        source,
                        words,
                        note,
                        results,
                        dim._candidate,
                        transform,
                        oblique,
                        vertical_text,
                    )
                )
                if len(results) < dim.MAX_PER_PAGE:
                    results.extend(
                        dense_callouts(
                            source, words, note, results, dim._candidate, transform, painted=True
                        )
                    )
            except (ArithmeticError, ValueError, RuntimeError, OSError):
                # An unsupported path must not erase checked labels on the same sheet.
                issues.append("check_dimension_unreadable")
    if (
        direct_paths is not None
        and note
        and not turn
        and vertical_text
        and "FOOTBRIDGE" in {w.token for w in words}
    ):
        from .dimension_lines import framed_sections

        try:
            results.extend(framed_sections(direct_paths, words, note, transform, vertical_text))
        except (ArithmeticError, ValueError, RuntimeError, OSError):
            issues.append("check_dimension_unreadable")
    if (
        source is None
        and direct_paths is not None
        and note
        and not turn
        and note["unit"] == "m"
        and note["method"] == "layout"
    ):
        from .dimension_lines import road_chains

        try:
            results.extend(road_chains(direct_paths, words, note, transform))
        except (ArithmeticError, ValueError, RuntimeError, OSError):
            issues.append("check_dimension_unreadable")
    if source is None and vector_only is not None and note and not turn:
        from .dimension_lines import dense_callouts

        try:
            extra = list(
                dense_callouts(vector_only, words, note, results, dim._candidate, transform)
            )
            results.extend(extra)
        except (ArithmeticError, ValueError, RuntimeError, OSError):
            issues.append("check_dimension_unreadable")
    if (
        source is not None
        and not turn
        and not isinstance(source, Image.Image)
        and note
        and "check_dimension_units" not in issues
    ):
        from . import footpath_views

        try:
            results.extend(footpath_views.read(source, words, note, transform))
        except (ArithmeticError, ValueError, RuntimeError, OSError):
            issues.append("check_dimension_unreadable")
    page = source if source is not None else direct_paths
    if (
        not turn
        and page is not None
        and not isinstance(page, Image.Image)
        and words
        and "check_dimension_units" not in issues
    ):
        from . import road_sections

        try:
            results.extend(
                road_sections.read(page, words, results, note, transform, _turned_box, issues)
            )
        except (ArithmeticError, ValueError, RuntimeError, OSError, AttributeError):
            issues.append("check_dimension_unreadable")
    if source is not None and not turn and any(h["method"] == "layout" for h in results):
        if overview is None:
            overview = region(source, (0, 0, 1000, 1000), 2100)
        visible = [h for h in results if h["method"] != "layout" or _figure_visible(overview, h)]
        if len(visible) != len(results):
            issues.append("check_dimension_position")
        results = visible
    if disputes:
        results = [h for h in results if not _disputed(h["bbox"], disputes, turn)]
    if not turn and words and results:
        from .bridge_labels import apply_captions

        apply_captions(words, results)
    # Retain complete cross sections on densely labelled engineering sheets.
    # A long table of one type or an unlabelled line cannot raise the limit.
    limit = dim.MAX_PER_PAGE
    if len(results) > limit and not turn and words:
        # A section may have multiple separate, doubly printed chains.
        # Each item needs an explicit unit, caption and identical glyph boxes.
        if len(repeated_widths) > limit and note and note["unit"] == "m":
            limit = dim.MAX_SECTION_FIGURES
        width_boxes = {
            tuple(q["bbox"])
            for q in results
            if q["kind"] == "width" and q["method"] == "layout" and q.get("label_bbox")
        }
        tokens = {w.token for w in words}
        # A page can show two separate road sections. Only a complete
        # set of individually captioned metre values may use this allowance.
        if (
            {"TYPICAL", "CROSS", "SECTION"} <= tokens
            and len(
                {
                    tuple(v["bbox"])
                    for v in results
                    if v["kind"] == "width"
                    and v["method"] == "layout"
                    and v["unit_basis"] == "sheet_note"
                    and v["printed_unit"] == "m"
                    and v.get("label_bbox")
                    and v["label"].startswith("Lane ")
                    and v["label"].endswith(" width")
                }
            )
            >= 8
            and len(width_boxes) > limit
        ):
            limit = dim.MAX_SECTION_FIGURES
        metric_lines = {
            tuple(v["line_bbox"])
            for v in results
            if v.get("line_bbox")
            and v["kind"] == "width"
            and v["method"] == "layout"
            and v["printed_unit"] == "m"
        }
        if (
            len(width_boxes) >= 14
            and tokens & {"SECTION", "SECTIONS"}
            and tokens & {"CARRIAGEWAY", "LANE", "VERGE"}
            and (
                any(item["kind"] in {"span", "clearance"} for item in results)
                or len(metric_lines) >= 14
            )
        ):
            limit = dim.MAX_PER_DOCUMENT if len(metric_lines) >= 14 else dim.MAX_SECTION_FIGURES
    # Prefer a spread of annotations over many repeated schedule rows.
    # Keep the original evidence order within a kind and review the cap.
    if len(results) > limit:
        counts = {}
        ordered = []
        for item in results:
            kind = item["kind"]
            counts[kind] = counts.get(kind, 0) + 1
            ordered.append((counts[kind], item))
        results = [
            item
            for _, item in sorted(
                ordered, key=lambda pair: (pair[1]["kind"] == "unassigned", pair[0])
            )
        ]
    unique = []
    conflicts = []
    for hit in results:
        if turn:
            for field in ("bbox", "line_bbox", "label_bbox"):
                if field in hit:
                    hit[field] = _turned_box(hit[field], turn)
            if "unit_note" in hit:
                hit["unit_note"] = {
                    **hit["unit_note"],
                    "bbox": _turned_box(hit["unit_note"]["bbox"], turn),
                }
            hit["rotate_ccw"] = turn
        if any(_same_figure(hit, v) for v in conflicts):
            continue
        previous = next((v for v in unique if _same_figure(hit, v)), None)
        if previous is None:
            unique.append(hit)
        elif previous["value_mm"] != hit["value_mm"]:
            unique.remove(previous)
            conflicts.extend((previous, hit))
            issues.append("check_dimension_conflict")
        elif (hit["kind"] != "unassigned" and previous["kind"] == "unassigned") or (
            hit["kind"] == previous["kind"]
            and hit["method"] == "layout"
            and previous["method"] != "layout"
        ):
            unique[unique.index(previous)] = hit
        # Keep checking later conflicts even when the output cap is reached.
        if len(unique) + len(conflicts) > limit * 6:
            issues.append("check_dimension_limit")
            return []
    if len(unique) > limit:
        issues.append("check_dimension_limit")
    return unique[:limit]


def _long_notes(readings):
    """Some CAD fonts drift away from the ink along a long text run."""
    return [
        v
        for v in readings
        if v["method"] == "layout"
        and v["unit_basis"] == "value"
        and v.get("label_bbox")
        and v["bbox"][0] - v["label_bbox"][0] > 80
        and v["label_bbox"][2] - v["label_bbox"][0] > 140
        and 2 <= v["bbox"][3] - v["bbox"][1] <= 16
        and re.fullmatch(r"\d+(?:\.\d+)?(?:mm|cm|m)", v["raw"], re.I)
    ][:3]


def _locate_ink(source, api, words, item):
    """Correct only a displaced highlight. Never change the printed value.

    Match the complete figure with its unit and both neighbouring words at
    two scales. Preserve the text layer box as a separate audit reference.
    """
    x, y, r, b = item["bbox"]
    cy = (y + b) / 2
    row = sorted(
        (
            w
            for w in words
            if abs(w.cy - cy) < (b - y) * 0.45 and x - 62 < w.cx < r + 58 and w.token
        ),
        key=lambda w: w.left,
    )
    positions = [i for i, w in enumerate(row) if w.text == item["raw"]]
    if len(positions) != 1 or not 0 < positions[0] < len(row) - 1:
        return
    idx = positions[0]
    context = [w.text.casefold() for w in row[idx - 1 : idx + 2]]
    rect = (max(0, x - 62), max(0, y - 10), min(1000, r + 58), min(1000, b + 9))
    matches = []
    for edge in (3730, 4780):
        ws = tess_words(api, region(source, rect, edge), rect)
        ws = sorted(
            (w for w in ws if w.token and abs(w.cy - cy) < (b - y) * 0.6), key=lambda w: w.left
        )
        indices = [i for i, w in enumerate(ws) if w.text.casefold() == context[1]]
        if len(indices) != 1 or not 0 < indices[0] < len(ws) - 1:
            return
        j = indices[0]
        fig = ws[j]
        if (
            [w.text.casefold() for w in ws[j - 1 : j + 2]] != context
            or not all(reliable(w, 85) for w in ws[j - 1 : j + 2])
            or not 3 < abs(fig.cx - (x + r) / 2) <= 28
            or not 0.56 < (fig.right - fig.left) / (r - x) < 1.4
        ):
            return
        matches.append(title_hit("figure", fig, "Rendered figure", "ocr"))
    if _same_hit(*matches, tolerance=2):
        item["text_layer_bbox"] = item["bbox"]
        item["bbox"] = matches[0]["bbox"]
        item["position_method"] = "ocr"


def preview(source, rect, turn=0, *, oval=False):
    """A small lossless visual reference from a single value, with the value outlined."""
    x0, t, r, b = rect
    if r <= x0 or b <= t:
        return None
    if oval:
        strip = stamps.lower_arc(region(source, rect))
        if strip is None:
            return
        buf = io.BytesIO()
        strip.save(buf, format="PNG")
        if buf.tell() <= 44000:
            return base64.b64encode(buf.getvalue()).decode("ascii")
        return
    crop = (max(0, x0 - 9), max(0, t - max(12, b - t)), min(1000, r + 9), min(1000, b + 6))
    img = region(source, crop)
    img.thumbnail((150, 760) if turn else (760, 150))
    img = img.convert("RGB")
    x, y, u, v = crop
    sx, sy = img.width / (u - x), img.height / (v - y)
    ImageDraw.Draw(img).rectangle(
        ((x0 - x) * sx - 2, (t - y) * sy - 2, (r - x) * sx + 2, (b - y) * sy + 2),
        outline="#00736b",
        width=2,
    )
    if turn:
        img = img.transpose(Image.Transpose.ROTATE_90 if turn == 90 else Image.Transpose.ROTATE_270)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    if buf.tell() > 44000:
        # Keep a dense background legible at reduced resolution.
        img.thumbnail((474, 96))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
    if buf.tell() <= 44000:
        return base64.b64encode(buf.getvalue()).decode("ascii")


def _footer_hint(source, api, words):
    """Keep curved or historical office marks separate from status evidence."""
    w, h = source.size if isinstance(source, Image.Image) else source.get_size()
    if not 1.12 < w / h < 2.0:
        return
    if hint := stamps.oval_hint(region(source, (0, 705, 1000, 1000), 1680)):
        return hint
    if not any(v.token in {"AC", "REV", "REVISION"} and v.cy > 900 for v in words):
        return
    rect = (42, 840, 451, 962)
    first = None
    for edge in (4620, 6200):
        mark = stamps.amendment_hint(tess_words(api, region(source, rect, edge), rect))
        if not mark:
            return
        if first and max(abs(a - b) for a, b in zip(first["bbox"], mark["bbox"])) <= 3:
            return mark
        first = mark


def _check_dated_stamp(source, api):
    rect = (690, 552, 913, 705)
    first = None
    for edge in (4620, 6200):
        item = stamps.dated_stamp(tess_words(api, region(source, rect, edge), rect))
        if not item:
            return
        if first and _same_hit(first, item):
            return item
        first = item


def _repeated_pair(words):
    """Native number repeated outside the title, with outlined cell headings."""
    values = [
        w
        for w in words
        if w.left > 850 and w.top > 916 and re.fullmatch(r"[1-9][0-9]{3,6}:[0-9]{2,3}", w.text)
    ]
    if len(values) != 1:
        return
    serial = values[0]
    if not any(w.text == serial.text and abs(w.cy - serial.cy) > 80 for w in words):
        return
    codes = [
        w
        for w in words
        if serial.right < w.left < 990
        and abs(w.cy - serial.cy) < 3
        and re.fullmatch(r"[A-Z]\d{0,2}", w.text)
        and revision(w.text)
    ]
    if len(codes) == 1:
        return serial, codes[0]


def _confirm_repeated_pair(source, api, pair):
    rect = (842, 902, 995, 987)
    for edge in (4620, 6200):
        ws = tess_words(api, region(source, rect, edge), rect)
        ids, revs, _ = anchors(ws)
        for item, labels in zip(pair, [ids, revs]):
            if not any(
                w.text == item.text
                and abs(w.cx - item.cx) < 3
                and abs(w.cy - item.cy) < 3
                and reliable(w, 85)
                for w in ws
            ):
                return []
            if not any(
                -5 < item.left - w.left < 15
                and 4 < item.cy - w.cy < 20
                and reliable(w, 85)
                and w.token in {"DRAWINGNO", "DRAWINGNUMBER", "REVISION", "REV"}
                for w in labels
            ):
                return []
    return [
        {
            **title_hit("drawing_id", pair[0], "Repeated drawing number", "layout"),
            "pass": "ocr_heading",
        },
        {**title_hit("revision", pair[1], "Revision", "layout"), "pass": "ocr_heading"},
    ]


def _unlabelled_serial(words):
    """Identify a potential final serial row when CAD headings are outlines."""
    candidates = [
        w
        for w in words
        if w.left > 730
        and w.top > 880
        and w.right < 985
        and 3.5 <= w.height <= 24
        and 8 <= len(w.text) <= 62
        and (
            re.fullmatch(r"[A-Z0-9_]{1,16}(?:[-/][A-Z0-9_]{1,16}){2,9}[-/]\d{2,8}", w.text)
            or re.fullmatch(r"\d{6,9}/\d{3,5}/[A-Z]{2,4}", w.text)
        )
        and re.search("[A-Z]", w.text)
        and drawing_number(w.text)
    ]
    if len(candidates) != 1:
        return
    serial = candidates[0]
    cells = [
        w
        for w in words
        if w.left > serial.right
        and w.right < 995
        and abs(w.cy - serial.cy) < 3
        and w.height >= 0.6 * serial.height
    ]
    if len(cells) != 1 or not (cells[0].text == "-" or revision(cells[0].text)):
        return
    return serial, cells[0]


def _confirm_serial(source, api, pair):
    """Check two crops of the visible number and column headings against native glyphs."""
    code, issue = pair
    box = (
        max(600, round(code.left) - 51),
        max(801, round(code.cy) - 41),
        min(1000, round(issue.right) + 21),
        min(1000, round(code.cy) + 32),
    )
    if box[2] - box[0] > 345:
        return []
    headers = []
    fine = code.height < 6
    for edge in (6200, 7400, 8000) if fine else (6200, 7400):
        ws = tess_words(api, region(source, box, edge), box)
        numbers, revisions, _ = anchors(ws)
        found = []
        for item, labels in ((code, numbers), (issue, revisions)):
            matches = [
                label
                for label in labels
                if label.token in {"DRAWINGNUMBER", "DRAWINGNO", "DWGNO", "REV", "REVISION"}
                and reliable(label, 83)
                and -6 < item.left - label.left < 35
                and 4 < item.cy - label.cy < 26
            ]
            if len(matches) != 1:
                return []
            if item.text != "-":
                reads = [w for w in ws if abs(w.cx - item.cx) < 3 and abs(w.cy - item.cy) < 3]
                if any(w.text != item.text and reliable(w, 75) for w in reads):
                    return []
                if fine and item == code and not reads:
                    # A long serial can be split once by OCR. Both pieces
                    # must be on the baseline, within the native box.
                    parts = sorted(
                        (
                            w
                            for w in ws
                            if item.left - 2 < w.cx < item.right + 2 and abs(w.cy - item.cy) < 3
                        ),
                        key=lambda w: w.left,
                    )
                    if (
                        len(parts) == 2
                        and -1 < parts[1].left - parts[0].right < item.height / 2
                        and abs(item.left - parts[0].left) < 2
                        and abs(item.right - parts[1].right) < 2
                    ):
                        reads = [join(parts, "")]
                if not any(w.text == item.text and reliable(w, 72 if fine else 80) for w in reads):
                    if fine:
                        break
                    return []
            found.append(matches[0])
        if len(found) != 2:
            continue
        if abs(found[0].cy - found[1].cy) > 5 or found[1].left <= code.right:
            return []
        headers.append(found)
    if len(headers) < 2 or any(
        abs(a.cy - b.cy) > 3 or abs(a.left - b.left) > 3
        for row in headers[1:]
        for a, b in zip(headers[0], row, strict=True)
    ):
        return []
    return [
        {**title_hit(key, v, label, "layout"), "pass": "ocr_heading"}
        for key, v, label in (
            ("drawing_id", code, "Drawing number"),
            ("revision", issue, "Revision"),
        )
        if v.text != "-"
    ]


def _uncited_title(source, api, quote):
    """A quoted plan can sit directly beside an outlined, image-only title."""
    edge = quote[2] + 4
    if edge > 930:
        return []
    rect = (edge, max(650, quote[1] - 50), 999, min(1000, quote[3] + 41))
    pairs = []
    for resolution in (6300, 8100):
        ws = tess_words(api, region(source, rect, resolution), rect)
        candidates = recognise(ws, "ocr")
        numbers = [v for v in candidates if v["key"] == "drawing_id"]
        issues = [v for v in candidates if v["key"] == "revision"]
        if len(numbers) != 1 or len(issues) != 1 or ruled_scans.source_reference(ws, candidates):
            return []
        code, issue = numbers[0], issues[0]
        if (
            min(code["confidence"], issue["confidence"]) < 85
            or code["bbox"][0] < edge + 4
            or issue["bbox"][0] <= code["bbox"][2]
            or abs(issue["bbox"][1] - code["bbox"][1]) > 5
        ):
            return []
        pairs.append([code, issue])
    if all(_same_hit(a, b) for a, b in zip(*pairs)) and _serial_extent(source, api, pairs[0][0]):
        return pairs[0]
    return []


class Reader:
    """One short-lived instance per bundle. Never reuse an OCR engine between requests."""

    def __init__(self, *, started=None):
        self.api = None
        self.started = started if started is not None else (time.monotonic(), time.process_time())
        self.remaining = MAX_OCR_PAGES
        self.previews = MAX_PREVIEWS
        self.version = None

    def out_of_time(self):
        return _time_left(self.started) < 0

    def engine(self):
        if self.api is None:
            os.environ["OMP_THREAD_LIMIT"] = "1"
            import tessdata
            import tesserocr

            # A relative model path supports Unicode Windows user directories.
            # This single-threaded worker restores its cwd before reading a sheet.
            with chdir(tessdata.data_path()):
                self.api = _OCRSession(
                    tesserocr.PyTessBaseAPI(path="./", lang="eng", psm=11), self.started
                )
            self.version = tesserocr.tesseract_version().splitlines()[0]
        return self.api

    def examine(
        self,
        source,
        *,
        allow_ocr,
        show,
        mixed_image=False,
        inset=None,
        text_only=False,
        dense_lines=False,
        trace_letters=False,
        gantry=None,
        checked_scan=False,
        searchable=False,
    ):
        hits = []
        watermarks = []
        columns = []
        oblique = []
        upright = {90: [], 270: []}
        vertical_text = {}
        scan_units = []
        disputes = []
        frame_figures = []
        scanned_sections = []
        repeated_widths = []
        search_spots = []
        panel_hints = {}
        detail_areas = []
        profile_bands = []
        vertical_areas = []
        film = False
        frame_checked = False
        illustration = False
        hints = []
        issues = []
        ocr = None
        api = None
        sheet_words = []
        overprint = False
        original = source
        angle = 0
        adjusted = False
        outlined = False
        strokes = False
        quote = None
        component = None
        outlined_cells = None
        doubtful_revisions = []
        suffix = None
        garbled = False
        raster = isinstance(source, Image.Image)
        if not raster:
            title_spaces = []
            horizontal = []
            painted_title = []
            glyphs_all, aspect = _glyphs(
                source,
                watermarks,
                columns,
                title_spaces,
                horizontal,
                oblique,
                upright,
                issues,
                None if text_only else search_spots,
                detail_areas,
                profile_bands if trace_letters and not text_only else None,
                vertical_areas if not text_only else None,
                painted_title,
                scanned_sections if allow_ocr and not text_only and not trace_letters else None,
                panel_hints,
            )
            if "verify_image_text" in issues and not glyphs_all and not text_only:
                # An outlined drawing can have a wholly invisible search
                # layer. Treat it as a scan for the OCR page and time caps.
                allow_ocr = True
            glyphs = [c for c in glyphs_all if c.left >= 430 and c.top >= 530]
            if len(glyphs) > 12000:
                # Narrow the title search on dense maps. Keep the full page
                # for status context, unit notes and dimension evidence.
                glyphs = [c for c in glyphs if c.left >= 775]
                issues.append("check_dense_title")
            if len(glyphs) > 12000:
                raise ValueError("Dense title area")
            words = component_grid.undouble(words_from_glyphs(glyphs, aspect))
            overprint = component_grid.overprint(words, glyphs)
            hits = recognise(words, "layout")
            from .qualified_bridge import title_letter

            title_letter(words, hits)
            for h in hits:
                if h["key"] == "drawing_id" and h["label"] == "Drawing number":
                    x, y, r, b = h["bbox"]
                    gaps = [
                        gap
                        for gap in title_spaces
                        if gap.text.replace(" ", "") == h["value"]
                        and x < gap.left < gap.right < r
                        and abs(gap.cy - (b + y) / 2) < 0.2 * (b - y)
                        and 0.8 < gap.height / (b - y) < 1.25
                    ]
                    if len(gaps) == 1:
                        h.update(value=gaps[0].text, label="Drawing number (spaced)")
            # A narrow gap between two columns can merge a location and a type.
            # Retry only a labelled component table and require a complete code.
            if not any(h["key"] == "drawing_id" for h in hits) and any(
                w.token == "ORIGINATOR" for w in words
            ):
                tighter = words_from_glyphs(glyphs, aspect, spacing=0.08)
                hits.extend(
                    h
                    for h in recognise(tighter, "layout")
                    if h["label"] == "Drawing number (components)"
                )
            sheet_words = words_from_glyphs(glyphs_all, aspect)
            ruled_scans.spaced_number(words, hits)
            quote = ruled_scans.source_reference(words, hits)
            if quote:
                hits = [v for v in hits if v["key"] not in {"drawing_id", "revision"}]
                issues.append("check_drawing_references")
            if not quote and not any(h["key"] in {"drawing_id", "revision"} for h in hits):
                hits.extend(wide_footer(sheet_words))
            # Broken PDF character maps can leave hundreds of selectable
            # punctuation marks where the oriented sheet actually has type.
            from . import issue_panel

            garbled = (not hits and issue_panel.damaged(glyphs_all, sheet_words, aspect)) or (
                not allow_ocr
                and not hits
                and aspect > 1.13
                and 150 <= len(glyphs_all) <= 12000
                and sum(c.text in "$%/!#@^*" for c in glyphs_all) >= len(glyphs_all) * 0.08
                and sum(len(v.token) <= 1 for v in sheet_words) >= len(sheet_words) * 0.65
            )
            dimension_words = (
                sheet_words
                if len(horizontal) == len(glyphs_all) and "verify_image_text" not in issues
                else words_from_glyphs(horizontal, aspect)
            )
            if any(re.search(r"\d\d\.\.\d\d|\bOOvveerr", v.text) for v in dimension_words):
                # Very loose font bounds can interleave adjacent schedule
                # rows. Retry only the dimensions, preserving title context.
                separate_rows = words_from_glyphs(horizontal, aspect, tolerance=0.35)
            else:
                separate_rows = dimension_words
            if len(separate_rows) <= 2600 and not garbled:
                from . import section_callouts

                separate_rows = section_callouts.overprinted_units(separate_rows, horizontal)
                separate_rows = section_callouts.profile_words(separate_rows, horizontal)
                if "verify_image_text" not in issues and not overprint:
                    repeated_widths = section_callouts.overprinted_widths(separate_rows, horizontal)
                for direction, chars in upright.items():
                    if 8 <= len(chars) <= 5000:
                        vertical_text[direction] = words_from_glyphs(chars, 1 / aspect)
            outlined = (
                not hits
                and len(sheet_words) >= 350
                and not any(
                    w.left > 865 and 900 < w.cy < 975 and len(w.token) > 2 for w in sheet_words
                )
            )
            # Title letters can be stroked while the adjoining caption is
            # searchable. Require a vacant lower band below a native title.
            strokes = (
                not hits
                and not quote
                and not overprint
                and not garbled
                and 120 <= len(sheet_words) <= 2300
                and 0.58 < aspect < 0.84
                and not any(w.cy > 941 and w.cx > 821 for w in sheet_words)
                and any(
                    842 < w.cx < 960
                    and 906 < w.cy < 938
                    and w.token in {"ARRANGEMENT", "DETAILS", "SECTION", "ELEVATION", "LAYOUT"}
                    for w in sheet_words
                )
            )
            issues.extend(status_warnings(sheet_words))
            # Never lose the first word of a native line to the title crop.
            hits = [h for h in hits if h["key"] != "document_type"]
            hits.extend(
                _safe_stamps(status_hits(sheet_words, anchors(sheet_words)[2], "layout"), issues)[
                    :4
                ]
            )
            if not any(h["key"] == "drawing_id" for h in hits):
                missing = _safe_stamps(ruled_scans.native_footer(dimension_words), issues)
                known = {h["key"] for h in hits}
                hits.extend(v for v in missing if v["key"] not in known)
            if not quote and (issue := component_grid.original_issue(words, hits)):
                hits.append(issue)
            if not quote and not overprint and not garbled:
                from . import sheet_reference

                hits.extend(sheet_reference.missing_fields(words, glyphs, aspect, hits))
                sheet_reference.issue_fields(words, hits)
                if painted_title and not any(h["key"] in {"drawing_id", "revision"} for h in hits):
                    hits.extend(sheet_reference.component_pair(painted_title, aspect))
            if not quote and not overprint and not allow_ocr:
                if not any(h["key"] in {"drawing_id", "revision"} for h in hits):
                    hits.extend(component_grid.title_serial(words))
                if issue := component_grid.issue_by_size(words, hits):
                    hits.append(issue)
                if any("/APP/" in v["value"] for v in hits if v["key"] == "drawing_id"):
                    from . import sheet_reference

                    sheet_reference.reconcile(source, words, hits, issues)
            if not quote and not any(h["key"] == "drawing_id" for h in hits):
                component = component_grid.grid(words)
                suffix = component_grid.suffix(words, hits)
                if not component and not suffix and not overprint:
                    outlined_cells = outlined_grid.find(words)
                if component:
                    # The embedded text may itself be imperfect OCR. Never keep
                    # a confusable title revision if the ink check cannot run.
                    for h in hits[:]:
                        if h["key"] == "revision" and re.fullmatch(r"[A-Z][OI]\d", h["value"]):
                            hits.remove(h)
                            doubtful_revisions.append(h["value"])
                            issues.append("check_ocr_revision")
        mixed_title = (
            not raster
            and mixed_image
            and (
                any(v["key"] == "drawing_id" for v in hits)
                or (any(v["key"] == "document_type" for v in hits) and anchors(words)[0])
            )
        )
        embedded = bool(inset and not hits and len(sheet_words) <= 180)
        figure_caption = None
        if (
            not raster
            and not quote
            and "check_status_options" not in issues
            and len(sheet_words) < 350
        ):
            from . import microfilm

            figure_caption = microfilm.record_figure(sheet_words, hits)
        # An issue notice or caption in a report page can be its only
        # selectable text. The actual drawing may be a separate image.
        tokens = {v.token for v in sheet_words} if len(sheet_words) <= 100 else set()
        viewing = {"VIEWING", "PURPOSES", "ONLY"} <= tokens
        if viewing:
            issues.append("check_viewing_copy")
        caption = mixed_image and bool(tokens & {"FIGURE", "FIG", "APPENDIX", "PLATE"})
        framed = (viewing or caption) and not hits and not status_warnings(sheet_words)
        if (
            panel_hints.get("panel")
            and not (garbled or overprint or quote or "check_status_options" in issues)
            and not any(v["key"] == "document_type" for v in hits)
        ):
            from . import mixed_panels

            try:
                if mark := mixed_panels.panel_mark(
                    mixed_panels.layout.read(source, status_panel=True)
                ):
                    hits.append(mark)
            except (ValueError, OSError, RuntimeError, ArithmeticError, AttributeError):
                issues.append("check_stamp_text")
        approval = (
            panel_hints.get("approval")
            and not (garbled or overprint or quote or "check_status_options" in issues)
            and not any(v["key"] == "document_type" for v in hits)
            and {"STATUS", "SCALE", "TENDER", "AMENDMENT"} <= {v.token for v in sheet_words}
        )
        status_cell = next(
            (
                h
                for h in hits
                if h["key"] == "document_type" and h["method"] == "layout" and h["bbox"][0] > 600
            ),
            None,
        )
        tonal = status_cell and any(
            v.token == "SUITABILITY"
            and 0 < status_cell["bbox"][0] - v.left < 60
            and 0 < status_cell["bbox"][3] - v.cy < 21
            for v in sheet_words
        )
        pair = (
            _repeated_pair(sheet_words)
            if not any(h["key"] in {"drawing_id", "revision"} for h in hits)
            else None
        )
        serial = (
            _unlabelled_serial(sheet_words)
            if not (pair or allow_ocr or garbled or outlined)
            and not any(h["key"] in {"drawing_id", "revision"} for h in hits)
            else None
        )
        from . import repeated_title

        repeated = (
            repeated_title.find(sheet_words)
            if not (
                hits
                or pair
                or serial
                or quote
                or component
                or suffix
                or allow_ocr
                or garbled
                or embedded
            )
            else None
        )
        verify_stamp = (
            not status_cell
            and not any(h["key"] == "document_type" for h in hits)
            and "check_status_options" not in issues
            and any(h["key"] == "drawing_id" for h in hits)
            and competing_issue(sheet_words, "layout")
        )
        bilingual = (
            printed_codes.bilingual_number(sheet_words)
            if not (
                hits
                or raster
                or overprint
                or quote
                or garbled
                or text_only
                or adjusted
                or "check_drawing_references" in issues
            )
            else None
        )
        # On a two-line highway grid the captions can be searchable
        # while every value is made of strokes. Never supply a value
        # from the project title, a map inset or the adjacent sheet.
        ruled = (
            not hits
            and not (overprint or garbled or quote or embedded or adjusted)
            and not {"check_status_options", "check_drawing_references"}.intersection(issues)
            and {"PIN", "ORIGINATOR", "VOLUME", "TYPE", "LOCATION", "ROLE", "REV"}
            <= {w.token for w in sheet_words if w.left > 840 and w.cy > 900}
        )
        if (
            not text_only
            and (
                allow_ocr
                or ruled
                or bilingual
                or component
                or outlined_cells
                or suffix
                or quote
                or mixed_title
                or outlined
                or strokes
                or garbled
                or embedded
                or tonal
                or pair
                or serial
                or repeated
                or verify_stamp
                or approval
                or framed
                or figure_caption
            )
            and (
                tonal
                or not {
                    "drawing_id",
                    "revision",
                    "document_type",
                }
                <= {v["key"] for v in hits}
            )
        ):
            if self.remaining <= 0:
                issues.append("ocr_page_limit")
            else:
                self.remaining -= 1
                try:
                    api = self.engine()
                    ocr = self.version
                except (ImportError, OSError, RuntimeError, ValueError):
                    issues.append("ocr_unavailable")
                else:
                    extra, warnings = [], []
                    try:
                        if (
                            (ruled or (allow_ocr and not sheet_words))
                            and not (
                                hits or embedded or adjusted or quote or panel_hints.get("column")
                            )
                            and isinstance(api, _OCRSession)
                        ):
                            from . import ruled_identifier as grid_id

                            try:
                                parts = grid_id.read(
                                    region(source, grid_id.AREA, grid_id.EDGE),
                                    lambda *args: tess_words(api, *args),
                                )
                                if parts and not any(
                                    _struck_serial(source, cell, 0) for cell in parts
                                ):
                                    extra.extend({**cell, "pass": "detail"} for cell in parts)
                            except _TimeLimit:
                                raise
                            except (ValueError, OSError, RuntimeError, ArithmeticError):
                                # Fall back to the ordinary bounded footer search.
                                pass
                        if approval or panel_hints.get("column"):
                            from . import mixed_panels

                            def panel_ocr(box, edge):
                                return tess_words(api, region(source, box, edge), box)

                            if approval:
                                if signed := mixed_panels.dated(
                                    source, api, panel_ocr, _check_dated_stamp
                                ):
                                    extra.append(signed)
                            elif not (hits or sheet_words or raster or garbled or overprint):
                                extra.extend(
                                    mixed_panels.read_column(panel_hints["column"], panel_ocr)
                                )
                        if searchable:
                            from . import microfilm

                            film = microfilm.inspect_searchable(source, api, extra, warnings)
                        elif raster and allow_ocr and not hits and isinstance(api, _OCRSession):
                            from . import microfilm

                            film = microfilm.inspect_raster(
                                source, api, extra, frame_figures, warnings
                            )
                        if not film and not hits and (garbled or (raster and allow_ocr)):
                            from . import issue_panel

                            if garbled:
                                warnings.append("verify_image_text")
                            extra.extend(issue_panel.read(source, api))
                            if extra:
                                warnings.append("check_frame_ocr")
                                if not any(h["key"] == "drawing_id" for h in extra):
                                    warnings.append("check_archive_number")
                                if garbled and not raster:
                                    from . import grid_spacing

                                    for figure in grid_spacing.read(source, api):
                                        frame_figures.append(figure)
                                        if len(frame_figures) >= dim.MAX_PER_PAGE:
                                            warnings.append("check_dimension_limit")
                                            break
                        if (
                            allow_ocr
                            and sheet_words
                            and not raster
                            and not hits
                            and not extra
                            and isinstance(api, _OCRSession)
                        ):
                            from . import article_sections

                            if heading := article_sections.plate_caption(sheet_words):
                                frame_figures.extend(
                                    article_sections.plate(source, api, sheet_words, heading)
                                )
                                illustration = bool(frame_figures)
                        if (
                            allow_ocr
                            and not hits
                            and not extra
                            and not raster
                            and not embedded
                            and len(sheet_words) == 4
                            and not frame_figures
                            and isinstance(api, _OCRSession)
                        ):
                            from . import traffic_layout

                            if traffic_layout.paginated(sheet_words):
                                extra, sizes = traffic_layout.inspect(source, api)
                                if extra:
                                    frame_figures.extend(sizes)
                                    warnings.append("check_frame_ocr")
                        if (
                            scanned_sections
                            and not hits
                            and not extra
                            and allow_ocr
                            and not sheet_words
                            and not raster
                            and not embedded
                            and isinstance(api, _OCRSession)
                        ):
                            from . import raster_sections

                            section_image = _scan_image(source)
                            extra, sizes = raster_sections.read(
                                source, section_image, api, scanned_sections[0]
                            )
                            if extra:
                                # Use the same ink for subsequent status and
                                # dimension checks. The preview keeps the PDF.
                                source, raster = section_image, True
                                frame_figures.extend(sizes)
                                warnings.append("check_frame_ocr")
                            else:
                                section_image.close()
                        if (
                            not hits
                            and not extra
                            and allow_ocr
                            and not sheet_words
                            and not raster
                            and not embedded
                            and isinstance(api, _OCRSession)
                        ):
                            from . import microfilm

                            film = microfilm.inspect(source, api, extra, frame_figures, warnings)
                            if not film and not extra and not isinstance(source, Image.Image):
                                from . import outlined_runs

                                outlined_runs.inspect(source, api, extra, frame_figures, warnings)
                        if not film and not extra and allow_ocr and not sheet_words:
                            source, angle, adjusted = _prepare_scan(source)
                            if (
                                not hits
                                and not adjusted
                                and not embedded
                                and (not raster or checked_scan)
                                and isinstance(api, _OCRSession)
                            ):
                                from . import inspection_sketch, scan_frames

                                try:
                                    if not raster:
                                        frame_figures.extend(
                                            inspection_sketch.read(source, api, dim._candidate)
                                        )
                                    if not frame_figures and not raster:
                                        from . import article_sections, report_figures

                                        for callout in report_figures.read(source, api):
                                            if len(frame_figures) >= dim.MAX_PER_PAGE:
                                                warnings.append("check_dimension_limit")
                                                break
                                            frame_figures.append(callout)
                                        if not frame_figures:
                                            frame_figures.extend(
                                                article_sections.elevation(source, api)
                                            )
                                        illustration = bool(frame_figures)
                                    if not frame_figures and not raster:
                                        from . import outline_dimensions

                                        outline_dimensions.inspect(
                                            source, api, extra, frame_figures, warnings
                                        )
                                    if not frame_figures and not extra and not raster:
                                        from . import paired_elevation, scheme_panel

                                        for reading in paired_elevation.read(source, api):
                                            frame_figures.append(reading)
                                        if frame_figures:
                                            warnings.append("check_frame_ocr")
                                            extra.extend(scheme_panel.read(source, api))
                                    if not frame_figures and not extra and not raster:
                                        from . import ruled_folio

                                        if folio := ruled_folio.read(source, api, warnings):
                                            extra.append(folio)
                                    if not frame_figures and not extra:
                                        scan_frames.inspect(
                                            source,
                                            api,
                                            extra,
                                            frame_figures,
                                            warnings,
                                            checked_scan=checked_scan,
                                            hints=hints,
                                            disputes=disputes,
                                        )
                                    frame_checked = bool(extra)
                                except _TimeLimit:
                                    raise
                                except (ValueError, IndexError, OverflowError):
                                    warnings.append("check_frame_ocr")
                        if (
                            allow_ocr
                            and not hits
                            and not extra
                            and not adjusted
                            and not embedded
                            and not frame_figures
                            and not film
                            and not checked_scan
                            and isinstance(api, _OCRSession)
                            and _time_left(api.started) > 4
                        ):
                            from . import scan_chain

                            try:
                                for figure in scan_chain.read(
                                    source, sheet_words, api, dim._candidate, disputes
                                ):
                                    if len(frame_figures) >= dim.MAX_PER_PAGE:
                                        warnings.append("check_dimension_limit")
                                        break
                                    frame_figures.append(figure)
                            except _TimeLimit:
                                raise
                            except (ValueError, IndexError, OverflowError):
                                warnings.append("check_dimension_unreadable")
                        if film:
                            # Archive headings and scale cards are outside the original drawing.
                            pass
                        elif figure_caption and not extra:
                            mark = microfilm.stamp(_scan_image(source), api, illustration=True)
                            if mark and mark["bbox"][2] < figure_caption.left:
                                mark["label"] = "Record stamp in reproduced drawing"
                                extra.append(mark)
                                warnings.append("check_reproduced_record")
                        elif (approval or panel_hints.get("column")) and any(
                            h["key"] == "document_type" for h in extra
                        ):
                            # A complete issue panel has already passed its conflict checks.
                            pass
                        elif extra:
                            marks, flags = scan_stamp(source, api)
                            warnings.extend(flags)
                            extra.extend(h for h in marks if h["key"] == "document_type")
                        elif illustration:
                            # A scoped report figure cannot establish drawing issue or status.
                            pass
                        elif bilingual:
                            number = printed_codes.read_bilingual(
                                bilingual,
                                lambda rect, edge, mode: tess_words(
                                    api, region(source, rect, edge), rect, mode
                                ),
                            )
                            if number and not _struck_serial(source, number, 0):
                                extra.append(number)
                            else:
                                warnings.append("check_ocr_number")
                        elif quote:
                            extra, warnings = _uncited_title(source, api, quote), []
                        elif component or suffix or outlined_cells:
                            if outlined_cells:
                                extra = outlined_grid.read(
                                    outlined_cells,
                                    lambda rect, size: region(source, rect, size),
                                    lambda *args: tess_words(api, *args),
                                )
                            elif component:
                                extra = component_grid.read(
                                    component,
                                    lambda rect: region(source, rect, 4200),
                                    lambda *args: tess_words(api, *args),
                                )
                            else:
                                extra = component_grid.confirm_suffix(
                                    suffix,
                                    lambda rect: region(source, rect, 4400),
                                    lambda *args: tess_words(api, *args),
                                )
                            issue = {h["value"] for h in hits + extra if h["key"] == "revision"}
                            if len(issue) > 1 or not component_grid.compatible(
                                doubtful_revisions, issue
                            ):
                                hits = [h for h in hits if h["key"] != "revision"]
                                extra = [h for h in extra if h["key"] != "revision"]
                                if "check_ocr_revision" not in issues:
                                    issues.append("check_ocr_revision")
                            if allow_ocr or mixed_title:
                                marks, warnings = scan_stamp(source, api)
                                extra.extend(h for h in marks if h["key"] == "document_type")
                        elif pair:
                            extra, warnings = _confirm_repeated_pair(source, api, pair), []
                        elif repeated:
                            repeated_title.inspect(source, api, repeated, sheet_words, extra)
                        elif serial:
                            extra, warnings = _confirm_serial(source, api, serial), []
                            if not extra and embedded:
                                extra, warnings = _inset_record(source, api, inset, hints)
                            elif not extra and mixed_title:
                                extra, warnings = scan(source, api, hints, scan_units)
                        elif tonal:
                            extra, warnings = [], []
                            if mark := _grey_overprint(source, api, status_cell):
                                hits.append(mark)
                                issues.append("check_watermark")
                        elif embedded:
                            extra, warnings = _inset_record(source, api, inset, hints)
                        elif garbled:
                            # Render the visible ink once, independent of the broken font map.
                            source = _scan_image(source).point(lambda v: 0 if v < 128 else 255)
                            extra, warnings = scan(source, api, hints, scan_units)
                            warnings.append("verify_image_text")
                        elif (outlined or strokes) and not hits:
                            if outlined:
                                extra, warnings = _outlined_status(source, api)
                            if strokes and not any(v["key"] == "drawing_id" for v in extra):
                                from . import ruled_footer

                                extra.extend(ruled_footer.read(source, api, strokes=True))
                            if allow_ocr and not extra:
                                extra, further = scan(source, api, hints, scan_units)
                                warnings.extend(further)
                        elif (verify_stamp or approval) and not (allow_ocr or mixed_title):
                            extra, warnings = [], []
                        elif framed and not allow_ocr:
                            extra, warnings = [], []
                        elif any(v["key"] == "drawing_id" for v in hits):
                            extra, warnings = scan_stamp(source, api)
                            rescue(source, api, hits, warnings)
                        else:
                            extra, warnings = scan(source, api, hints, scan_units)
                        if (
                            not film
                            and verify_stamp
                            and not any(v["key"] == "document_type" for v in extra)
                        ):
                            if signed := _check_dated_stamp(source, api):
                                extra.append(signed)
                        if (
                            not film
                            and not illustration
                            and (embedded or framed or (allow_ocr and not sheet_words))
                            and not any(v["key"] == "document_type" for v in hits + extra)
                            and "check_status_options" not in issues + warnings
                        ):
                            mark = boxed_stamps.read_frame(
                                region(source, PAGE, 1780),
                                lambda crop: tess_words(api, crop, PAGE),
                                lambda box, size, degrees: restore_box(box, PAGE, size, degrees),
                                tilted=embedded,
                            )
                            # Mixed dark dates and light statements can defeat a
                            # single contrast stretch. Preserve the entire frame.
                            if (
                                not mark
                                and not sheet_words
                                and any(
                                    v["key"] == "revision" and len(v["value"]) == 1 for v in extra
                                )
                            ):
                                mark = boxed_stamps.read_frame(
                                    region(source, PAGE, 2110),
                                    lambda crop: tess_words(api, crop, PAGE),
                                    lambda box, size, degrees: restore_box(
                                        box, PAGE, size, degrees
                                    ),
                                    pale=True,
                                )
                            if mark:
                                extra.append(mark)
                                if viewing:
                                    mark["label"] = "Framed as-built mark on viewing copy"
                            elif embedded and (title := _inset_title(source, api, inset)):
                                extra.append(title)
                        if (
                            allow_ocr
                            and not sheet_words
                            and not hits
                            and not extra
                            and isinstance(api, _OCRSession)
                            and not illustration
                            and not film
                            and _time_left(api.started) > 1.2
                        ):
                            from . import archive_number

                            if serial_number := archive_number.read(source, api, warnings):
                                extra.append(serial_number)
                        if viewing and not any(
                            v["key"] in {"drawing_id", "revision"} for v in hits + extra
                        ):
                            extra.extend(_sheet_row(source, api))
                        keys = {v["key"] for v in hits}
                        hits.extend(h for h in extra if h["key"] not in keys)
                        issues.extend(v for v in warnings if v not in issues)
                        hits = _safe_stamps(hits, issues)
                        if not hits:
                            issues.append("ocr_no_title_block")
                    except _TimeLimit:
                        # Keep only fully checked identifiers from a completed
                        # pass. A status needs all competing-issue checks.
                        issues.extend(v for v in warnings if v not in issues)
                        keys = {v["key"] for v in hits}
                        hits.extend(
                            h
                            for h in extra
                            if h["key"] not in keys and h["key"] in {"drawing_id", "revision"}
                        )
                        hits = _safe_stamps(hits, issues)
                    except _DenseArea:
                        issues.append("check_dense_title")
                    except Exception:
                        issues.append("ocr_unreadable")
        if overprint:
            hits = [v for v in hits if v["key"] not in {"drawing_id", "revision"}]
            issues.append("check_drawing_references")
        plotted = []
        if (
            trace_letters
            and not raster
            and not overprint
            and not quote
            and not garbled
            and not adjusted
            and len(sheet_words) < 100
            and "verify_image_text" in issues
            and "check_drawing_references" not in issues
            and (api is not None or self.remaining)
            and not self.out_of_time()
        ):
            from . import plot_lettering

            def plot_engine():
                nonlocal ocr, api
                if api is None:
                    self.remaining -= 1
                    api = self.engine()
                    ocr = self.version
                return api

            try:
                found, plotted = plot_lettering.inspect(
                    source, hits, plot_engine, render=not text_only, issues=issues
                )
                if found or plotted:
                    issues.append("check_outline_evidence")
                    hits.extend(found)
            except _TimeLimit:
                issues.append("ocr_time_limit")
            except (
                ImportError,
                OSError,
                RuntimeError,
                ValueError,
                AttributeError,
                ArithmeticError,
            ):
                issues.append("check_outline_evidence")
        if "check_application_reference" in issues:
            hits = [
                v
                for v in hits
                if v["key"] != "drawing_id" or v["label"] == "Drawing number (ProjectWise footer)"
            ]
        if any(v.text.endswith("_") for v in sheet_words):
            headings = [v for v in anchors(sheet_words)[0] if v.top >= 550 and v.left >= 460]
            if len(headings) > 1 and any(
                w.text.endswith("_") and 0 < w.cy - a.cy < 40 and -3 <= w.left - a.left < 45
                for a in headings[:10]
                for w in sheet_words
            ):
                hits = [v for v in hits if v["key"] not in {"drawing_id", "revision"}]
                issues.append("check_drawing_references")
        if sheet_words:
            from . import sheet_reference

            if sheet_reference.different_file(sheet_words):
                issues.append("check_drawing_references")
        if "check_drawing_references" in issues:
            hits = [h for h in hits if h["key"] not in {"drawing_id", "revision"}]
        # A fallback OCR pass can reintroduce the sheet index after
        # layout extraction correctly left the revision cell empty.
        if any(h["key"] == "revision" and h["method"] == "ocr" for h in hits) and any(
            w.token == "SHEET" for w in sheet_words
        ):
            sheet_column(sheet_words, hits, allow_number=False)
        if any(
            h["key"] == "revision"
            and h["method"] == "ocr"
            and (
                conflicts_with_history(h["value"], sheet_words)
                or (
                    h["value"] == "1"
                    and not h.get("rotate_ccw")
                    and 5 * (h["bbox"][2] - h["bbox"][0]) < h["bbox"][3] - h["bbox"][1]
                )
                or re.fullmatch(r"[A-Z][OI]", h["value"])
                # A three-digit OCR revision can hide the letter in an
                # issue such as Z01. Multiple scales can agree on the
                # same misread. Require independent, positioned text.
                or (
                    re.fullmatch(r"\d{3}", h["value"])
                    and not any(v["method"] == "layout" and _same_hit(h, v) for v in hits)
                )
            )
            for h in hits
        ):
            hits = [h for h in hits if h["key"] != "revision" or h["method"] != "ocr"]
            issues.append("check_ocr_revision")
        if not (raster or adjusted or garbled or overprint or quote):
            from . import revision_layers

            revision_layers.check(source, words, glyphs, hits, issues)
        if disputes:
            issues.append("check_dimension_conflict")
            frame_figures = [f for f in frame_figures if not _disputed(f["bbox"], disputes, 0)]
        try:
            turn = _reading_turn(hits, issues)
            if film or frame_figures or frame_checked and checked_scan:
                dimensions = frame_figures
            elif text_only:
                # No page rasterisation. Only the independent panel reader
                # can decode an image, after strict checks on both parsers.
                outline_figures = []

                def use_ocr():
                    nonlocal ocr, api
                    self.remaining -= 1
                    api = self.engine()
                    ocr = self.version
                    return api

                if (
                    gantry
                    and not garbled
                    and not self.out_of_time()
                    and "verify_image_text" not in issues
                    and self.remaining
                ):
                    from . import gantry_panels

                    try:
                        outline_figures = gantry_panels.read(source, gantry, separate_rows, use_ocr)
                        if not any(v["kind"] == "clearance" for v in outline_figures):
                            issues.append("check_panel_clearance")
                    except Exception:
                        issues.append("check_dimension_unreadable")
                if (
                    trace_letters
                    and dense_lines
                    and not garbled
                    and "verify_image_text" in issues
                    and self.remaining
                    and not self.out_of_time()
                ):
                    from . import outline_evidence

                    try:
                        unit_notes = dim.unit_notes(separate_rows, "layout")
                        note = unit_notes[0] if len({m["unit"] for m in unit_notes}) == 1 else None
                        found, outline_figures = outline_evidence.inspect(
                            source, not hits and not separate_rows, note, use_ocr
                        )
                        if found or outline_figures:
                            issues.append("check_outline_evidence")
                            hits.extend(found)
                    except (ImportError, OSError, RuntimeError, ValueError, AttributeError):
                        issues.append("check_outline_evidence")
                dimensions = _dimensions(
                    None,
                    separate_rows,
                    None,
                    issues,
                    columns=columns,
                    oblique=oblique,
                    vector_only=source if dense_lines and not garbled else None,
                    vertical_text=vertical_text,
                    direct_paths=source if not garbled else None,
                    outline_figures=outline_figures,
                    plotted=plotted,
                    repeated_widths=repeated_widths,
                )
            else:
                title_sizes = []
                if (
                    "verify_image_text" in issues
                    and not (raster or garbled or adjusted or overprint or turn or quote)
                    and not self.out_of_time()
                    and (api is not None or self.remaining)
                ):
                    from . import overbridge_views

                    def view_engine():
                        nonlocal api, ocr
                        if api is None:
                            self.remaining -= 1
                            api = self.engine()
                            ocr = self.version
                        return api

                    try:
                        title_sizes.extend(
                            overbridge_views.read(source, separate_rows, view_engine)
                        )
                        if any(d["method"] == "ocr" for d in title_sizes):
                            issues.append("check_outline_evidence")
                    except _TimeLimit:
                        issues.append("ocr_detail_limit")
                    except (ImportError, OSError, RuntimeError, ValueError, AttributeError):
                        issues.append("check_dimension_unreadable")
                if (
                    profile_bands
                    and not (raster or garbled or adjusted or overprint or turn or quote)
                    and 10 <= len(separate_rows) <= 1600
                    and {"CROSS", "SECTION"} <= {v.token for v in separate_rows}
                    and not self.out_of_time()
                    and (api is not None or self.remaining)
                ):
                    from . import profile_ink

                    try:
                        if api is None:
                            self.remaining -= 1
                            api = self.engine()
                            ocr = self.version
                        title_sizes.extend(
                            profile_ink.read(source, api, separate_rows, profile_bands)
                        )
                        if title_sizes:
                            issues.append("check_outline_evidence")
                    except _TimeLimit:
                        issues.append("ocr_detail_limit")
                    except (ImportError, OSError, RuntimeError, ValueError, AttributeError):
                        issues.append("check_outline_evidence")
                if (
                    not raster
                    and not garbled
                    and not turn
                    and not separate_rows
                    and not search_spots
                    and "verify_image_text" not in issues
                    and any(v["label"] == "Drawing number checked against model" for v in hits)
                    and not dim.unit_notes(sheet_words, "layout")
                ):
                    from . import deck_details

                    title_sizes = deck_details.paired_title(sheet_words)
                    if title_sizes:
                        issues.append("check_title_units")
                if (
                    not raster
                    and not garbled
                    and not turn
                    and 12 <= len(separate_rows) <= 500
                    and any(v.token in {"FOOTBRIDGE", "UNDERBRIDGE"} for v in separate_rows)
                    and "verify_image_text" not in issues
                    and not self.out_of_time()
                    and (api is not None or self.remaining)
                ):
                    from . import outlined_extents, underbridge

                    def extent_engine():
                        nonlocal ocr, api
                        if api is None:
                            self.remaining -= 1
                            api = self.engine()
                            ocr = self.version
                        return api

                    notes = dim.unit_notes(separate_rows, "layout")
                    if len(notes) == 1:
                        try:
                            if any(w.token == "FOOTBRIDGE" for w in separate_rows):
                                title_sizes.extend(
                                    outlined_extents.read(
                                        source, separate_rows, notes[0], extent_engine
                                    )
                                )
                            elif not overprint and not adjusted and not quote:
                                title_sizes.extend(
                                    underbridge.read(source, separate_rows, notes[0], extent_engine)
                                )
                                if title_sizes:
                                    issues.append("check_outline_evidence")
                        except _TimeLimit:
                            issues.append("ocr_detail_limit")
                        except (ImportError, OSError, RuntimeError, ValueError, AttributeError):
                            issues.append("check_dimension_unreadable")
                dimensions = _dimensions(
                    source,
                    separate_rows if not raster and not garbled else [],
                    api if (allow_ocr or garbled) and not getattr(api, "stopped", False) else None,
                    issues,
                    turn,
                    hits,
                    columns,
                    oblique if not garbled else (),
                    scan_units,
                    inset if embedded else None,
                    api if embedded else None,
                    disputes=disputes,
                    vertical_text=vertical_text,
                    search_spots=search_spots,
                    detail_areas=detail_areas,
                    vertical_areas=vertical_areas,
                    outline_figures=title_sizes,
                    plotted=plotted,
                    repeated_widths=repeated_widths,
                )
        except Exception:
            issues.append("check_dimension_unreadable")
            dimensions = []
        if (
            not text_only
            and not raster
            and not garbled
            and not angle
            and (notes := _long_notes(dimensions))
        ):
            # Do not consume another slot if the title already used OCR on this page.
            try:
                if api is None and self.remaining and "ocr_unavailable" not in issues:
                    self.remaining -= 1
                    api = self.engine()
                    ocr = self.version
                if api is not None:
                    for item in notes:
                        _locate_ink(source, api, separate_rows, item)
            except (ImportError, OSError, RuntimeError, ValueError):
                issues.append("check_dimension_position")
            if (
                any("text_layer_bbox" in n for n in notes)
                and "check_dimension_position" not in issues
            ):
                issues.append("check_dimension_position")
        status = [h for h in hits if h["key"] == "document_type"]
        if watermarks:
            issues.append("check_watermark")
            if status:
                hits.extend(watermarks[:2])
            elif "check_status_options" not in issues:
                hints.insert(
                    0,
                    {
                        "method": "layout",
                        "bbox": watermarks[0]["bbox"],
                        "confidence": None,
                        "review_required": True,
                        "label": "Unconfirmed diagonal watermark",
                    },
                )
        if status:
            if proposed_title(sheet_words) or "check_proposed_drawing" in issues:
                status[0]["mixed_title"] = True
            if not any(h.get("record_note") for h in status):
                if note := contractor_disclaimer(sheet_words) or qualification(sheet_words):
                    status[0]["record_note"] = note
            if conflict := competing_issue(sheet_words, "layout"):
                status[0]["issue_cell"] = conflict
            if any(h.get("issue_cell") for h in status):
                issues.append("check_issue_conflict")
            if "check_construction_history" not in issues and construction_history(sheet_words):
                issues.append("check_construction_history")
        if hits:
            issues.append("verify_title_block")
            if "ocr_no_title_block" in issues:
                issues.remove("ocr_no_title_block")
        if "check_status_options" in issues or any(h["key"] == "document_type" for h in hits):
            hints.clear()
        elif not hints and (entry := history_hint(sheet_words)):
            hints.append(entry)
        if hints:
            # A completed history check is still relevant when later OCR runs
            # out of time. Keep the context even if the optional pass failed.
            if any(h.get("context") == "revision_history" for h in hints) and (
                "check_revision_history" not in issues
            ):
                issues.append("check_revision_history")
            issues.append("check_stamp_text")
        for h in hits:
            if h.get("record_note") and "check_record_basis" not in issues:
                issues.append("check_record_basis")
            if h.get("mixed_title") and "check_mixed_title" not in issues:
                issues.append("check_mixed_title")
        if adjusted:
            for item in [*hits, *hints, *dimensions, *disputes]:
                _original(item, source.size, angle)
        if isinstance(api, _OCRSession) and api.stopped:
            issues.append("ocr_time_limit")
        if show and not text_only and "ocr_time_limit" not in issues:
            # The preview budget is shared. Prioritise the identifier on
            # each page regardless of the order of fields returned by OCR.
            ordered = sorted(hits, key=lambda item: item["key"] != "drawing_id")
            for result in [*ordered, *hints, *disputes, *dimensions]:
                if self.previews <= 0:
                    break
                try:
                    view = preview(original, result["bbox"], result.get("rotate_ccw", 0))
                except Exception:
                    continue
                if view:
                    result["preview_png"] = view
                    self.previews -= 1
                    if self.previews and result.get("shape") == "oval" and not angle:
                        # Count this view against the same byte and preview
                        # budgets. Never run recognition on the warped strip.
                        try:
                            strip = preview(original, result["bbox"], oval=True)
                        except Exception:
                            continue
                        if strip:
                            result["arc_preview_png"] = strip
                            self.previews -= 1
        return {
            "hits": hits,
            "stamp_hints": hints,
            "dimensions": dimensions,
            **({"disputed_figures": disputes} if disputes else {}),
            "issues": issues,
            "ocr": ocr,
        }
