"""One bounded scan, no saved input and no sharing OCR state across requests."""

from __future__ import annotations

import json
import logging
import sys
import time


def _evidence(image, info):
    """Render small areas in reading order, from unfiltered supplied pixels.

    Use a separate, shared byte budget. A missing crop must not invalidate
    the observations. Always leave the whole-sheet locator available.
    """
    import base64
    import io

    from PIL import Image

    limit = 360_000
    crops = {}
    items = [*info["manual_checks"], *info["dimensions"]]
    if info["title"]:
        items.insert(0, info["title"])
    for item in items:
        for key in ("bbox", "unit_bbox", "revision_bbox"):
            rect = item.get(key)
            if not rect or len(crops) >= 36 or limit < 1024:
                continue
            rotation = item.get("rotate_ccw", 0)
            if key == "unit_bbox" and item.get("unit_basis") == "general_note":
                rotation = item.get("unit_rotate_ccw", 0)
            token = ",".join(map(str, [*rect, rotation]))
            if token in crops:
                continue
            x, y, r, b = rect
            dx, dy = (5, 12) if rotation in (90, 270) else (12, 5)
            box = (max(0, x - dx), max(0, y - dy), min(1000, r + dx), min(1000, b + dy))
            coords = tuple(round(n * s / 1000) for n, s in zip(box, image.size * 2, strict=True))
            a, t, u, z = coords
            if not 0 < (u - a) * (z - t) <= 600_000:
                continue
            crop = image.crop(coords)
            if rotation:
                crop = crop.transpose(getattr(Image.Transpose, f"ROTATE_{rotation}"))
            crop.info.clear()
            crop.thumbnail((720, 160))
            stream = io.BytesIO()
            crop.save(stream, format="PNG")
            if stream.tell() <= min(limit, 55_000):
                crops[token] = base64.b64encode(stream.getvalue()).decode("ascii")
                limit -= stream.tell()
    return crops


def run(data, preview=False, started=None):
    from PIL import Image

    from ..assurance import recognition as ocr
    from ..assurance._pdf_worker import RasterLimit
    from ..assurance.focus import _preview
    from . import archive, faded, issue_cells, linework, notes, raster

    info = {"issues": [], "dimensions": [], "title": None, "manual_checks": []}
    issues = info["issues"]
    reader = ocr.Reader(started=started)
    try:
        engine = reader.engine()
    except (ImportError, RuntimeError, OSError):
        return {"problem": "ocr_unavailable"}
    info["engine"] = reader.version
    try:
        original = raster.render(data, issues)
    except RasterLimit:
        return {"problem": "check_render_limit"}
    if preview:
        info["overview"] = _preview(original, True)
    try:
        image, angle, enhanced = ocr._prepare_scan(original)
        if not enhanced:
            sample = original.copy()
            sample.thumbnail((1100, 1100))
            angle = ocr.deskew(sample, full_page=True)
            if angle:
                image = original.rotate(angle, Image.Resampling.BICUBIC, fillcolor=255)
        if angle:
            issues.append("check_deskew")
        if enhanced:
            issues.append("check_contrast")
        size = image.size
        turn = 0
        if image.width < image.height and "check_reduced_mask" in issues:
            # A portrait microfilm reproduction can hold a landscape drawing.
            # Do not imply certainty about its orientation.
            image = image.transpose(Image.Transpose.ROTATE_90)
            issues.append("check_orientation")
            turn = 90
        elif image.width < image.height:
            turn = notes.sideways(image, engine)
            if turn:
                image = image.transpose(getattr(Image.Transpose, f"ROTATE_{turn}"))
                issues.append("check_orientation")

        def restore(item):
            if angle:
                for key, box in item.items():
                    if key.endswith("bbox"):
                        item[key] = ocr.restore_box(box, ocr.PAGE, size, angle)
            return item

        try:
            title = issue_cells.inspect(image, engine, turn)
            if not title and not turn:
                title = archive.title(image, engine)
            if title:
                info["title"] = restore(title)
        except ocr._TimeLimit:
            raise
        except (ValueError, IndexError, OverflowError):
            issues.append("check_title_cells")
        try:
            for candidate in linework.callouts(image, engine, turn, issues):
                info["dimensions"].append(restore(candidate))
        except ocr._TimeLimit:
            raise
        except (ValueError, IndexError, OverflowError):
            issues.append("check_linework")
        if info["title"] and info["title"].get("format") == "ruled_footer":
            try:
                if ocr._time_left(reader.started) < 5:
                    issues.append("check_detail_limit")
                else:
                    for area in archive.details(image, engine, issues):
                        info["manual_checks"].append(restore(area))
            except ocr._TimeLimit:
                raise
            except (ValueError, IndexError, OverflowError):
                issues.append("check_detail_limit")
        elif turn and not info["dimensions"] and ocr._time_left(reader.started) > 2:
            info["manual_checks"].extend(restore(area) for area in faded.areas(image, turn))
    except ocr._TimeLimit:
        issues.append("ocr_time_limit")
    if not info["title"] or not info["title"].get("revision"):
        issues.append("check_title_manually")
    if not info["dimensions"]:
        issues.append("check_dimensions_manually")
    if preview:
        try:
            info["crops"] = _evidence(original, info)
        except (OSError, ValueError, MemoryError):
            issues.append("check_crop_limit")
    return info


def main():
    started = (time.monotonic(), 0.0)
    from ..assurance._pdf_worker import _limits

    _limits()
    logging.disable(logging.CRITICAL)
    try:
        result = run(sys.stdin.buffer.read(), sys.argv[1:] == ["preview"], started)
    except Exception:
        result = {"problem": "unreadable_document"}
    sys.stdout.buffer.write(json.dumps(result, allow_nan=False).encode("ascii"))


if __name__ == "__main__":
    main()
