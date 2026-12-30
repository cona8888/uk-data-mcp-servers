"""Copy a single local PDF page into memory inside a disposable process."""

from __future__ import annotations

import io
import json
import logging
import math
import sys

from .assurance._pdf_worker import _limits

MAX_SOURCE = 48 * 1024**2
MAX_PAGES = 500


class PageError(Exception):
    """A short code only. Never print exception text or the source PDF."""


def geometry(document, index):
    page = document[index]
    try:
        width, height = page.get_size()
        if not all(math.isfinite(v) and v > 0 for v in (width, height)):
            raise PageError("invalid")
        return width, height, page.get_rotation()
    finally:
        page.close()


def copy_page(data, number, *, title_only=False):
    import pypdf
    import pypdfium2 as pdfium

    from .assurance.drawing import MAX_PDF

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
        original = geometry(document, number - 1)
        if len(source.pages) != count:
            raise PageError("invalid")
        if title_only:
            from contextlib import closing

            from .title_review import read_cells

            with closing(document[number - 1]) as page:
                return count, json.dumps(read_cells(page), allow_nan=False).encode("ascii")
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
        count, sheet = copy_page(
            sys.stdin.buffer.read(MAX_SOURCE + 1),
            int(sys.argv[1]),
            title_only=sys.argv[2:] == ["title"],
        )
    except PageError as exc:
        sys.stdout.buffer.write(str(exc).encode("ascii"))
    except Exception:
        sys.stdout.buffer.write(b"invalid")
    else:
        sys.stdout.buffer.write(f"{count}\n".encode("ascii") + sheet)


if __name__ == "__main__":
    main()
