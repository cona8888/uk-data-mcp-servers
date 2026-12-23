"""Synthetic sensitivity tests. Only North Dene p36 identifiers, date and two
dimension values are transcribed facts. All order, register and survey data are
fictional. No original owner work package or present-day asset is represented."""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import io
import json
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def pdf(lines):
    writer = PdfWriter()
    pg = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    pg[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/T"): writer._add_object(font)})}
    )
    content = DecodedStreamObject()
    sequence = ["BT /T 11 Tf 36 753 Td 18 TL"]
    for line in ["SYNTHETIC CONTROL ONLY - NOT AN OWNER RECORD", "", *lines]:
        sequence.append("<" + line.encode("ascii").hex() + "> Tj T*")
    content.set_data((" ".join(sequence) + " ET").encode("ascii"))
    pg[NameObject("/Contents")] = writer._add_object(content)
    return as64(writer)


def as64(writer):
    b = io.BytesIO()
    writer.write(b)
    return base64.b64encode(b.getvalue()).decode("ascii")


def original(folder):
    b = (folder / "dene.pdf").read_bytes()
    if (
        hashlib.sha256(b).hexdigest()
        != "d8ea7464fc7ece1934ad9086c29b899d29502d9496a047d703d871c70f4d6679"
    ):
        raise ValueError("Check the version of the appendix.")
    w = PdfWriter()
    w.add_page(PdfReader(io.BytesIO(b)).pages[35])
    return as64(w)


def fixture(issued=2286, reg=2286, returned=2286, survey=2286, revision="AB", basis2=None):
    basis = "Deck outside faces, typical section, sheet 001"
    order = dict(
        work_order="DEMO-ONLY",
        asset_id="DEMO-BRIDGE",
        drawing_id="HE547323-AONE-SBR-8886-DE-C-001",
        issued_revision="AB",
        issued_date="2018-02-02",
        return_date="2018-02-16",
        basis=basis,
        measurements=["width"],
        required_evidence=["survey"],
    )
    register = (
        'asset_id,record_ref,record_date,basis,width\nDEMO-BRIDGE,DEMO-ROW,2018-02-01,"'
        + basis
        + '",'
        + str(reg)
        + " mm\n"
    )
    drawing = "Drawing number: " + order["drawing_id"]
    asset = "Asset ID: DEMO-BRIDGE"
    wo = "Work order: DEMO-ONLY"
    docs = dict(
        issued=pdf(
            [
                "Document type: As-built",
                asset,
                "Record date: 2017-03-09",
                drawing,
                "Revision: AB",
                "Measurement basis: " + basis,
                f"Overall width: {issued} mm",
            ]
        ),
        returned=pdf(
            [
                "Document type: Contractor return",
                asset,
                "Record date: 2018-02-16",
                wo,
                drawing,
                "Revision: " + revision,
                "Submission ID: TEST-1",
                "Measurement basis: " + (basis2 or basis),
                f"Overall width: {returned} mm",
                "Survey ref: TEST-SURVEY",
            ]
        ),
    )
    if survey:
        docs["survey"] = pdf(
            [
                "Document type: Survey",
                asset,
                "Record date: 2018-02-14",
                wo,
                "Reference: TEST-SURVEY",
                "Measurement basis: " + basis,
                f"Overall width: {survey} mm",
            ]
        )
    return dict(order=order, register_csv=register, documents=docs)


async def main(folder, out):
    cases = {
        "original_as_issued": fixture(),
        "transcribed_agreement": fixture(),
        "register_uses_inner": fixture(reg=1829),
        "return_uses_inner": fixture(returned=1829),
        "different_basis": fixture(basis2="Inside faces between kerbs", returned=1829),
        "wrong_revision": fixture(revision="OTHER"),
        "missing_survey": fixture(survey=None),
        "all_repeat_wrong_value": fixture(issued=1829, reg=1829, returned=1829, survey=1829),
        "one_mm_difference": fixture(returned=2285),
    }
    cases["original_as_issued"]["documents"]["issued"] = original(folder)
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    results = {}
    async with Client(server, read_timeout_seconds=90) as c:
        for key, pack in cases.items():
            result = (await c.call_tool("asset_assurance", pack)).structured_content
            if (
                result["technical_acceptance"] is not None
                or result["register_updated"] is not False
            ):
                raise ValueError(f"Review boundary changed for {key}")
            row = result["comparisons"][0]
            results[key] = dict(
                decision=result["decision"],
                queries=[q["code"] for q in result["queries"]],
                outcome=row["result"],
                delta_mm=row["delta_mm"],
                proposed_edit=bool(row["proposed_edit"]),
                technical_acceptance=result["technical_acceptance"],
                register_updated=result["register_updated"],
            )
            print(
                key,
                results[key]["decision"],
                results[key]["queries"],
                row["delta_mm"],
                bool(row["proposed_edit"]),
            )
        probe = fixture()
        probe["order"]["measurements"] = ["drainage_destination"]
        result = (await c.call_tool("asset_assurance", probe)).structured_content
        if result["status"] != "error" or "decision" in result:
            raise ValueError("Check support for categorical measurements")
        results["unsupported_category"] = {
            "status": "error",
            "code": result["error"]["code"],
            "detail": result["error"]["message"],
        }
        print(results["unsupported_category"])
    out.parent.mkdir(exist_ok=True, parents=True)
    with out.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(
            json.dumps(
                {
                    "scope": "Artificial test cases using a manually read historical drawing. No field measurements. No owner participation.",
                    "tests": results,
                },
                indent=2,
            )
            + "\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data/raw/highways-20261223",
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="New JSON file for these artificial controls"
    )
    options = parser.parse_args()
    asyncio.run(main(options.cache, options.out))
