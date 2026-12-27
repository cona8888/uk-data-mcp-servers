"""One bounded scan, no saved input and no sharing OCR state across requests."""

from __future__ import annotations

import json
import logging
import sys
import time


def run(data, preview=False, started=None):
    from PIL import Image

    from ..assurance import recognition as ocr
    from ..assurance._pdf_worker import RasterLimit
    from ..assurance.focus import _preview
    from . import issue_cells, linework, raster

    info = {"issues": [], "dimensions": [], "title": None}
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

        def restore(item):
            if angle:
                for key, box in item.items():
                    if key.endswith("bbox"):
                        item[key] = ocr.restore_box(box, ocr.PAGE, size, angle)
            return item

        try:
            if title := issue_cells.inspect(image, engine, turn):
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
    except ocr._TimeLimit:
        issues.append("ocr_time_limit")
    if not info["title"]:
        issues.append("check_title_manually")
    if not info["dimensions"]:
        issues.append("check_dimensions_manually")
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
