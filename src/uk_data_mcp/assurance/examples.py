"""Fixed fictional examples. No caller-supplied resource paths."""

from __future__ import annotations

import base64
from importlib.resources import files

from ..json_safety import loads_json

CASES = ("substation", "highways")
STAGES = ("first", "revised")
PACKS = {
    ("substation", "first"): {"inspection": "wrong-tag"},
    ("substation", "revised"): {"inspection": "inspection", "survey": "survey"},
    ("highways", "first"): {"inspection": "inspection", "survey": "survey"},
    ("highways", "revised"): {
        "inspection": "inspection",
        "survey": "survey",
        "test_certificate": "test",
    },
}
TITLES = {
    "substation": "National Grid-style substation plinth",
    "highways": "National Highways-style embankment",
}


def example(case, stage="first"):
    if case not in CASES or stage not in STAGES:
        raise ValueError("Choose substation or highways, then first or revised.")
    folder = files("uk_data_mcp.assurance").joinpath("samples")
    order = loads_json(folder.joinpath(f"{case}-order.json").read_bytes())
    if stage == "revised":
        order["return_date"] = "2026-09-16" if case == "substation" else "2026-10-16"
    csv = folder.joinpath(f"{case}-register.csv").read_text(encoding="utf-8")
    names = {"issued": "issued", "returned": stage, **PACKS[case, stage]}
    documents = {
        role: base64.b64encode(folder.joinpath(f"{case}-{name}.pdf").read_bytes()).decode("ascii")
        for role, name in names.items()
    }
    return {"order": order, "register_csv": csv, "documents": documents}
