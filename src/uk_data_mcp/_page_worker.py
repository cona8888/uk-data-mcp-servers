"""Copy a single local PDF page into memory inside a disposable process."""

from __future__ import annotations

import io
import json
import logging
import math
import sys
from contextlib import closing

from .assurance._pdf_worker import _limits

MAX_SOURCE = 48 * 1024**2
MAX_PAGES = 500


class PageError(Exception):
    """A short code only. Never print exception text or the source PDF."""


def page_geometry(page):
    width, height = page.get_size()
    if not all(math.isfinite(v) and v > 0 for v in (width, height)):
        raise PageError("invalid")
    return width, height, page.get_rotation()


def geometry(document, index):
    with closing(document[index]) as page:
        return page_geometry(page)


def copy_page(data, number, *, title_only=False, figures_only=False):
    import pypdf
    import pypdfium2 as pdfium

    from .assurance.drawing import MAX_PDF

    if title_only and figures_only:
        raise PageError("invalid")
    if not data.startswith(b"%PDF-") or len(data) > MAX_SOURCE:
        raise PageError("invalid")
    source = pypdf.PdfReader(io.BytesIO(data), strict=True)
    if source.is_encrypted:
        raise PageError("encrypted")
    with pdfium.PdfDocument(data) as document:
        count = len(document)
        if not 1 <= count <= MAX_PAGES:
            raise PageError("limit")
        if not 1 <= number <= count:
            raise PageError("range")
        flags = []
        try:
            if len(source.pages) != count:
                raise PageError("invalid")
        except pypdf.errors.PdfReadError:
            if not (title_only or figures_only) or count != 1:
                raise
            # The existing bridge check verifies that the only conflict is
            # between two known opening panes on the root catalogue. Never
            # accept other repeated keys or use modified bytes for extraction.
            from .bridge_check.raster import _preflight

            _preflight(data, flags)
            if flags != ["check_pdf_view"]:
                raise PageError("invalid") from None
        if title_only or figures_only:
            if figures_only:
                from .printed_dimensions import read_page
            else:
                from .title_review import read_cells as read_page

            if pdfium.raw.FPDF_GetSecurityHandlerRevision(document) != -1:
                raise PageError("encrypted")
            with closing(document[number - 1]) as page:
                # Inspect geometry and text on the same open page. Opening
                # a dense CAD page twice can exhaust the worker time limit.
                page_geometry(page)
                result = read_page(page)
                if flags:
                    result["check_pdf_view"] = True
                return count, json.dumps(result, allow_nan=False).encode("ascii")
        original = geometry(document, number - 1)
    writer = pypdf.PdfWriter()
    writer.add_page(source.pages[number - 1])
    stream = io.BytesIO()
    writer.write(stream)
    if stream.tell() > MAX_PDF:
        raise PageError("size")
    sheet = stream.getvalue()
    with pdfium.PdfDocument(sheet) as check:
        if len(check) != 1 or geometry(check, 0) != original:
            raise PageError("invalid")
    return count, sheet


def main():
    _limits()
    logging.disable(logging.CRITICAL)
    try:
        if sys.argv[2:] not in ([], ["title"], ["figures"]):
            raise PageError("invalid")
        count, sheet = copy_page(
            sys.stdin.buffer.read(MAX_SOURCE + 1),
            int(sys.argv[1]),
            title_only=sys.argv[2:] == ["title"],
            figures_only=sys.argv[2:] == ["figures"],
        )
    except PageError as exc:
        sys.stdout.buffer.write(str(exc).encode("ascii"))
    except Exception:
        sys.stdout.buffer.write(b"invalid")
    else:
        sys.stdout.buffer.write(f"{count}\n".encode("ascii") + sheet)


if __name__ == "__main__":
    main()
