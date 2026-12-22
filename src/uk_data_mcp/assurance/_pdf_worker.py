"""Short-lived local worker. Only bounded PDF bytes in, page text out."""

from __future__ import annotations

import base64
import io
import json
import logging
import sys

MAX_PAGES = 12
MAX_CHARS = 160_000


def _limits():
    # The parent also enforces a wall-clock timeout on every platform.
    try:
        import resource

        for key, limit in ((resource.RLIMIT_AS, 512 * 1024**2), (resource.RLIMIT_CPU, 15)):
            _, hard = resource.getrlimit(key)
            cap = limit if hard == resource.RLIM_INFINITY else min(limit, hard)
            resource.setrlimit(key, (cap, hard))
    except (ImportError, AttributeError, ValueError, OSError):
        pass


def read_one(encoded):
    import pypdf

    data = base64.b64decode(encoded, validate=True)
    if not data.startswith(b"%PDF-"):
        return {"problem": "invalid_pdf"}
    reader = pypdf.PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted:
        return {"problem": "encrypted_pdf"}
    if not 1 <= len(reader.pages) <= MAX_PAGES:
        return {"problem": "page_limit_or_empty"}
    pages = []
    size = 0
    for page in reader.pages:
        try:
            text = page.extract_text()
        except Exception:
            pages.append(None)
            continue
        size += len(text)
        if size > MAX_CHARS:
            return {"problem": "text_limit"}
        pages.append(text)
    return {"pages": pages}


def main():
    _limits()
    logging.disable(logging.CRITICAL)
    import pypdf

    results = []
    for item in json.load(sys.stdin.buffer):
        try:
            results.append(read_one(item))
        except Exception:
            # Do not put untrusted object names, contents or tracebacks in the MCP response.
            results.append({"problem": "unreadable_pdf"})
    sys.stdout.buffer.write(
        json.dumps({"parser": f"pypdf {pypdf.__version__}", "documents": results}).encode("ascii")
    )


if __name__ == "__main__":
    main()
