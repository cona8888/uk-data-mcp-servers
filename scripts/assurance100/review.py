"""Two input views. Neither receives the injection ledger or reviewer responses."""

import base64
import csv
import io
import json

from pypdf import PdfReader


def direct(files):
    """Transcribe the fields from these fixed templates. Do not score or compare them."""
    order = json.loads(files["order.json"])
    records = list(csv.DictReader(io.StringIO(files["register.csv"].decode())))
    docs = {}
    for name, b in files.items():
        if name.endswith(".pdf"):
            lines = PdfReader(io.BytesIO(b), strict=True).pages[0].extract_text().splitlines()
            docs[name[:-4]] = dict(s.split(": ", 1) for s in lines if ": " in s)
    field = order["measurements"][-1]
    label = {"width": "Overall width", "depth": "Depth", "chainage_end": "End chainage"}[field]

    def short(value):
        return value.replace(" ", "")

    def basis(value):
        return {
            "Outer faces A to B": "AB",
            "Route axis increasing east": "E",
            "Line axis increasing north": "N",
            "Cover to invert": "CI",
            "Alternative datum": "ALT",
        }[value]

    reg = ",".join(
        f"{v['record_date'][-2:]}/{short(v[field])}"
        for v in records
        if v["asset_id"] == order["asset_id"]
    )
    a, b, s, i = (docs[k] for k in ["issued", "returned", "survey", "inspection"])
    ch = order.get("approved_change")
    ref = ch["reference"] + "/" + short(ch["values"][field]) if ch else "-"
    return " ".join(
        [
            order["asset_id"],
            reg,
            a["Drawing no."]
            + "/"
            + a["Revision"]
            + "/"
            + basis(a["Measurement basis"])
            + "/"
            + short(a[label]),
            ref,
            b["Drawing no."]
            + "/"
            + b["Revision"]
            + "/"
            + basis(b["Measurement basis"])
            + "/"
            + short(b[label]),
            b.get("Change ref", "-"),
            b["Survey ref"],
            s["Reference"] + "/" + s["Record date"][-2:] + "/" + short(s[label]),
            i["Asset ID"] + "/" + i["Signed"],
            "cert" if "test_certificate" in docs else "-",
            "photo" if "photo_record" in docs else "-",
        ]
    )


async def assisted(client, files):
    pack = {
        "order": json.loads(files["order.json"]),
        "register_csv": files["register.csv"].decode(),
        "documents": {
            name[:-4]: base64.b64encode(v).decode("ascii")
            for name, v in files.items()
            if name.endswith(".pdf")
        },
    }
    reply = await client.call_tool("asset_assurance", pack)
    if reply.is_error:
        raise RuntimeError("MCP review failed")
    data = reply.structured_content
    if data["technical_acceptance"] is not None or data["register_updated"]:
        raise RuntimeError("Expected advisory result only.")
    return [
        {"code": q["code"], "field": q["field"], "finding": q["detail"], "sources": q["sources"]}
        for q in data["queries"]
    ]
