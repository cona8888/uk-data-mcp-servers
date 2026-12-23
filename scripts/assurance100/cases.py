"""Create fictional source documents and a separate injection ledger. No production imports."""

import csv
import io
import json
import random
from decimal import Decimal

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

SECTORS = {
    "electricity": ("Substation equipment plinth", "width", "Outer faces A to B", 2200),
    "highways": ("Embankment repair", "chainage_end", "Route axis increasing east", 1400000),
    "rail": ("Platform drainage renewal", "chainage_end", "Line axis increasing north", 3100000),
    "water": ("Valve chamber", "depth", "Cover to invert", 1800),
}
# Findings are defined by the intervention, never by a tool's output.
PROFILES = [
    "",
    "",
    "",
    "",
    "",
    "REV",
    "REG",
    "TAG",
    "CERT",
    "SIGN",
    "DATE",
    "BAS",
    "DUP",
    "UNIT",
    "LINK",
    "CHANGE",
    "EARLY",
    "DRAW",
    "SV",
    "PHOTO",
    "REV TAG REG",
    "CHANGE CERT",
    "UNIT SIGN LINK",
    "BAS PHOTO DATE",
    "REG REV CERT SIGN",
]
TYPES = {
    "issued": "As-built",
    "returned": "Contractor return",
    "survey": "Survey",
    "inspection": "Inspection",
    "test_certificate": "Test certificate",
    "photo_record": "Photo record",
}


def pdf(title, rows):
    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    fonts = DictionaryObject()
    for key, font in (("F1", "Helvetica"), ("F2", "Helvetica-Bold")):
        d = DictionaryObject(
            {
                NameObject("/" + k): NameObject("/" + v)
                for k, v in [("Type", "Font"), ("Subtype", "Type1"), ("BaseFont", font)]
            }
        )
        fonts[NameObject("/" + key)] = writer._add_object(d)
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    commands = ["0.05 0.24 0.24 rg 0 835 595 7 re f"]

    def line(y, text, size=12, bold=False):
        commands.append(
            "0.06 0.23 0.24 rg BT /F%d %d Tf 42 %d Td <%s> Tj ET"
            % (2 if bold else 1, size, y, text.encode("ascii").hex())
        )

    line(795, "GROUNDWORK     /     FICTIONAL TRAINING RECORD", 10, True)
    line(752, title, 20, True)
    line(727, "Read with the work order and the original register snapshot.", 11)
    for i, (label, val) in enumerate(rows.items()):
        y = 675 - i * 38
        if i % 2 == 0:
            commands.append(f"0.92 0.96 0.95 rg 34 {y - 10} 527 34 re f")
        line(y, f"{label}: {val}")
    line(76, "Text extract only. Check each value against the work order.", 10)
    line(
        54,
        "Synthetic exercise only. No site, design or acceptance use.                                   1 / 1",
        10,
        True,
    )
    stream = DecodedStreamObject()
    stream.set_data("\n".join(commands).encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def case(sector, profile, serial, rng):
    title, key, basis, base = SECTORS[sector]
    linear = key == "chainage_end"
    step = 1000 if linear else 10
    base += rng.randint(0, 95) * step
    start = base - 150000
    asset = f"{sector[0].upper()}-{serial}"
    work = f"WO-{serial}"
    drawing = f"D-{serial}"
    change = f"CR-{serial}"
    faults = set(profile.split())
    approved = bool(faults & {"CHANGE", "EARLY"}) or rng.choice([True, False])
    target = base + (12 * step if approved else 0)
    offset = rng.choice([-3, 4, 7]) * step
    revision = rng.choice(["C", "D", "E"])
    fields = ["chainage_start", key] if linear else [key]
    names = {
        "width": "Overall width",
        "depth": "Depth",
        "chainage_start": "Start chainage",
        "chainage_end": "End chainage",
    }
    types = ["inspection", "survey", "test_certificate", "photo_record"]

    def fmt(v, unit):
        return f"{Decimal(v) / {'mm': 1, 'm': 1000, 'km': 1000000, 'cm': 10}[unit]:f} {unit}"

    unit = "m" if linear else "mm"
    order = dict(
        work_order=work,
        asset_id=asset,
        drawing_id=drawing,
        issued_revision=revision,
        issued_date="2026-04-02",
        return_date="2026-04-26",
        basis=basis,
        measurements=fields,
        required_evidence=types,
    )
    if approved:
        order["approved_change"] = dict(
            reference=change, approved_date="2026-04-12", values={key: fmt(target, unit)}
        )
    register = io.StringIO(newline="")
    csvout = csv.writer(register, lineterminator="\n")
    csvout.writerow(["asset_id", "record_ref", "record_date", "basis", *fields])
    row = [asset, f"AR-{serial}", "2026-04-15" if "DATE" in faults else "2026-04-01", basis]
    if linear:
        row.append(fmt(start, unit))
    row.append(
        str(base) if "UNIT" in faults else fmt(base + offset if "REG" in faults else base, unit)
    )
    other = [asset + "X", f"AR-{serial}X", *row[2:-1], fmt(base + 10 * step, unit)]
    rows = [row, other]
    if "DUP" in faults:
        rows.append([asset, *other[1:]])
    rng.shuffle(rows)
    csvout.writerows(rows)
    docs = {}
    for role, kind in TYPES.items():
        if (role == "test_certificate" and "CERT" in faults) or (
            role == "photo_record" and "PHOTO" in faults
        ):
            continue
        rec = {
            "Document type": kind,
            "Asset ID": asset + "X" if role == "inspection" and "TAG" in faults else asset,
        }
        if role != "issued":
            rec["Work order"] = work
        rec["Record date"] = {
            "issued": "2026-03-20",
            "returned": "2026-04-26",
            "survey": "2026-04-09" if "EARLY" in faults else "2026-04-20",
        }.get(role, "2026-04-22")
        if role in ("issued", "returned"):
            rec["Drawing no."] = (
                drawing + "X" if role == "returned" and "DRAW" in faults else drawing
            )
            rec["Revision"] = "B" if role == "returned" and "REV" in faults else revision
        else:
            rec["Reference"] = f"{role[:2].upper()}-{serial}"
        if role == "returned":
            rec["Submission ID"] = f"HB-{serial}"
            rec["Survey ref"] = f"SU-{serial}" + ("X" if "LINK" in faults else "")
            if approved and "CHANGE" not in faults:
                rec["Change ref"] = change
        if role in ("inspection", "test_certificate"):
            rec["Signed"] = "No" if role == "inspection" and "SIGN" in faults else "Yes"
        if role in ("issued", "returned", "survey"):
            rec["Measurement basis"] = (
                "Alternative datum" if role == "returned" and "BAS" in faults else basis
            )
            u = {"returned": unit, "issued": unit, "survey": "km" if linear else "m"}[role]
            if linear:
                rec[names["chainage_start"]] = fmt(start, u)
            v = base if role == "issued" else target
            if role == "survey" and "SV" in faults:
                v += offset
            if role == "returned" and "RETURN" in faults:
                v += offset
            rec[names[key]] = fmt(v, u)
        docs[role] = pdf(title + " / " + kind, rec)
    return {
        "order.json": (json.dumps(order, indent=2) + "\n").encode(),
        "register.csv": register.getvalue().encode(),
        **{k + ".pdf": v for k, v in docs.items()},
    }, faults


def corpus(seed):
    rng = random.Random(seed)
    assignments = []
    for sector in SECTORS:
        for i, p in enumerate(PROFILES):
            # Vary non-overlapping combinations and include contradictory measurements.
            if i in (5, 21, 24) or (i in (7, 9, 14, 15, 19) and rng.random() < 0.5):
                p += " RETURN"
            if i in (8, 10, 12, 13, 16, 18, 22, 23):
                p += " " + rng.choice(["", "REV", "PHOTO", "TAG"])
            if "TAG" in p and "SIGN" in p:
                p = p.replace("TAG", "")
            assignments.append((sector, p.strip()))
    rng.shuffle(assignments)
    for n, (sector, p) in enumerate(assignments, 1):
        docs, faults = case(sector, p, n + 500, rng)
        yield f"K{n:03d}", sector, docs, faults
