"""Check for accidental changes to saved study inputs, including browser round trips."""

import hashlib
import json


def _normalise(value):
    # JSON.parse/stringify loses the distinction between e.g. 1.0 and 1, and -0 and 0.
    # Keep booleans distinct from numbers. Keys and list ordering are significant.
    if isinstance(value, dict):
        return {key: _normalise(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalise(item) for item in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def canonical(data):
    return json.dumps(_normalise(data), sort_keys=True, allow_nan=False, separators=(",", ":"))


def evidence_checksum(study):
    """Local consistency only. This unkeyed digest cannot authenticate a provider or author."""
    payload = {
        key: study[key]
        for key in (
            "schema_version",
            "kind",
            "generated_at_utc",
            "project",
            "site",
            "request_limits",
            "evidence",
            "omitted_queries",
        )
    }
    return hashlib.sha256(canonical(payload).encode("ascii")).hexdigest()
