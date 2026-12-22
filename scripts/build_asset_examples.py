"""Create the two fictional training packs. Maintainer dependency only: reportlab.

Use built-in fonts, invariant metadata, ASCII and fixed dates. There are no real
locations or owner documents. Don't run this in a folder containing live work.
"""

import json
from pathlib import Path

from reportlab.lib.colors import HexColor as colour
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

DEST = Path(__file__).resolve().parents[1] / "src/uk_data_mcp/assurance/samples"
GRID = "substation"
ROAD = "highways"
W, H = A4
INK, GREEN, DIM = "#163F40", "#066F62", "#435E67"
SOFT, RULE, PAPER = "#E7F4EF", "#CBDDDA", "#FFFFFF"
AMBER, SAND = "#844216", "#FFF1DD"


def sheet(prefix, stem, title):
    c = Canvas(str(DEST / f"{prefix}-{stem}.pdf"), pagesize=A4, invariant=True, pageCompression=1)
    c.setTitle(title + " | Fictional training extract")
    c.setAuthor("UK Civil Data MCP")
    return c


def rectangle(c, x, y, w, h, bg, edge=None):
    c.setFillColor(colour(bg))
    if edge:
        c.setStrokeColor(colour(edge))
        c.setLineWidth(0.8)
    c.rect(x, H - y - h, w, h, fill=1, stroke=int(bool(edge)))


def line(c, x, y, xx, yy, col=DIM, width=1):
    c.setLineWidth(width)
    c.setStrokeColor(colour(col))
    c.line(x, H - y, xx, H - yy)


def text(c, x, y, s, size=11, font="Helvetica", col=INK, align="left"):
    width = stringWidth(s, font, size)
    if align == "centre":
        x -= width / 2
    if align == "right":
        x -= width
    assert 25 < x and x + width < W - 25, s
    c.setFillColor(colour(col))
    c.setFont(font, size)
    c.drawString(x, H - y, s)


def header(c, case, title, caption):
    rectangle(c, 0, 0, W, 7, GREEN)
    text(c, 38, 37, "INFRASTRUCTURE ASSET ASSURANCE    /    TRAINING", 10, "Courier-Bold", GREEN)
    text(c, 556, 37, "SYNTHETIC", 10, "Courier-Bold", AMBER, "right")
    line(c, 38, 49, 557, 49, RULE)
    text(c, 38, 88, title, 23, "Times-Bold")
    text(c, 38, 110, caption, 10.5, "Helvetica", DIM)
    text(
        c,
        38,
        792,
        "Fictional "
        + ("electricity transmission" if case == GRID else "highway earthworks")
        + " example. No real asset, location or owner sign-off.",
        9.2,
        "Helvetica",
        DIM,
    )
    text(
        c,
        38,
        810,
        "Training only   /   Do not scale or use for construction, asset updates or work acceptance.",
        9.2,
        "Helvetica",
        DIM,
    )
    text(c, 557, 810, f"{c.getPageNumber():02d}", 9.5, "Courier", GREEN, "right")
    line(c, 38, 776, 557, 776, RULE)


def fields(c, items, start=381):
    rectangle(c, 38, start, 519, 24, INK)
    text(c, 50, start + 16, "DOCUMENT DETAILS", 9.2, "Courier-Bold", PAPER)
    for i, (label, val) in enumerate(items):
        y = start + 24 + 24 * i
        assert y + 24 <= 744
        if i % 2 == 0:
            rectangle(c, 38, y, 519, 24, "#F0F5F4")
        text(c, 51, y + 16, label + ": " + val, 10.9, "Helvetica")
    line(c, 38, y + 24, 557, y + 24, RULE)


def diagram(c, case, measures):
    rectangle(c, 38, 133, 519, 220, "#F8FAF9", RULE)
    text(c, 53, 155, "PLAN     /     DIAGRAMMATIC     /     NOT TO SCALE", 9.2, "Courier-Bold", DIM)
    if case == GRID:
        rectangle(c, 162, 193, 263, 92, SOFT, GREEN)
        rectangle(c, 177, 208, 233, 62, PAPER, GREEN)
        c.setDash([6, 3, 1, 3])
        line(c, 144, 239, 443, 239, DIM, 0.6)
        line(c, 293, 178, 293, 298, DIM, 0.6)
        c.setDash()
        for x in (196, 391):
            for y in (221, 257):
                c.setFillColor(colour(PAPER))
                c.setStrokeColor(colour(GREEN))
                c.circle(x, H - y, 5, stroke=1, fill=1)
        for x, name in ((162, "A"), (425, "B")):
            text(c, x, 186, name, 10, "Helvetica-Bold", GREEN, "centre")
            line(c, x, 288, x, 315, GREEN)
            line(c, x - 3, 313, x + 3, 305, GREEN)
        line(c, 158, 309, 429, 309, GREEN)
        text(c, 293, 334, measures[0][1] + " overall", 12, "Helvetica-Bold", INK, "centre")
    else:
        rectangle(c, 79, 210, 438, 52, "#DEE7E9", DIM)
        c.setDash([11, 5])
        line(c, 80, 236, 514, 236, DIM)
        c.setDash()
        rectangle(c, 141, 262, 301, 34, SOFT, GREEN)
        for x in range(148, 430, 14):
            line(c, x, 292, x + 10, 267, GREEN, 0.6)
        for x, pos in ((141, 0), (442, 1)):
            line(c, x, 202, x, 306, GREEN)
            text(c, x, 194, measures[pos][1], 11.5, "Helvetica-Bold", INK, "centre")
            text(c, x, 321, ("START", "END")[pos], 9, "Courier-Bold", GREEN, "centre")
        text(c, 292, 339, "Chainage increases from left to right", 9.5, "Helvetica", DIM, "centre")


def draw(case, order, role, ident, dt, revision, values, source=None, change=None):
    issued = role == "issued"
    title = ("Concrete plinth" if case == GRID else "Embankment repair") + (
        " / issued drawing" if issued else " / contractor mark-up"
    )
    c = sheet(case, role, title)
    header(
        c,
        case,
        title,
        "Existing record before work"
        if issued
        else "Surface repair only"
        if case == GRID
        else "Limits of completed work along the reference alignment",
    )
    measures = (
        [("Overall width", values[0])]
        if case == GRID
        else [("Start chainage", values[0]), ("End chainage", values[1])]
    )
    diagram(c, case, measures)
    data = [
        ("Document type", "As-built" if issued else "Contractor return"),
        ("Asset ID", order["asset_id"]),
        ("Drawing no.", order["drawing_id"]),
        ("Revision", revision),
        ("Record date", dt),
        ("Measurement basis", order["basis"]),
    ]
    if not issued:
        data.extend([("Work order", order["work_order"]), ("Submission ID", ident)])
    if source:
        data.append(("Survey ref", source))
    if change:
        data.append(("Change ref", change))
    fields(c, data + measures)
    text(
        c,
        38,
        750,
        "Revision identifies the owner drawing used. The submission has a separate identifier.",
        9.9,
        "Helvetica",
        DIM,
    )
    c.save()


def record(case, order, role, kind, ref, dt, asset=None, measures=()):
    c = sheet(case, role, kind)
    header(
        c, case, kind + " / record extract", "Fictional evidence index for a maintenance work order"
    )
    data = [
        ("Document type", kind),
        ("Reference", ref),
        ("Work order", order["work_order"]),
        ("Asset ID", asset or order["asset_id"]),
        ("Record date", dt),
    ]
    if kind == "Survey":
        data.append(("Measurement basis", order["basis"]))
        data.extend(measures)
        diagram(c, case, measures)
    else:
        rectangle(c, 38, 154, 519, 167, SOFT)
        text(c, 55, 181, "TRAINING RECORD", 10, "Courier-Bold", GREEN)
        text(c, 55, 220, ref, 25, "Times-Bold")
        text(c, 55, 249, "Asset tag recorded on the form", 11, "Helvetica", DIM)
        text(c, 55, 278, asset or order["asset_id"], 19, "Helvetica-Bold")
        data.append(("Signed", "Yes"))
    fields(c, data)
    rectangle(c, 38, 676, 519, 66, SAND)
    text(c, 51, 698, "REVIEW LIMIT", 10, "Courier-Bold", AMBER)
    text(
        c,
        51,
        723,
        "Check survey scope and accuracy in the original."
        if kind == "Survey"
        else "Signed status is a text declaration. No actual signature or test result is supplied.",
        10.5,
        "Helvetica",
        AMBER,
    )
    c.save()


def make_order(case, order, register):
    (DEST / f"{case}-order.json").write_text(
        json.dumps(order, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (DEST / f"{case}-register.csv").write_text(register, encoding="utf-8", newline="\n")


def main():
    DEST.mkdir(exist_ok=True)
    order = {
        "work_order": "WO-41",
        "asset_id": "P-17",
        "drawing_id": "D-21",
        "issued_revision": "C",
        "issued_date": "2026-09-08",
        "return_date": "2026-09-14",
        "basis": "Outer faces A to B",
        "measurements": ["width"],
        "required_evidence": ["inspection", "survey"],
    }
    make_order(
        GRID,
        order,
        "asset_id,record_ref,record_date,basis,width\n"
        "P-71,AR-07/71,2026-09-01,Outer faces A to B,1800 mm\n"
        'P-17,AR-07/17,2026-09-01,Outer faces A to B,"2,000 mm"\n',
    )
    draw(GRID, order, "issued", None, "2026-08-17", "C", ["2,200 mm"])
    draw(GRID, order, "first", "HB-01", order["return_date"], "B", ["2,000 mm"])
    draw(GRID, order, "revised", "HB-02", "2026-09-16", "C", ["2,200 mm"], "SV-08")
    record(GRID, order, "wrong-tag", "Inspection", "IN-05", "2026-09-12", asset="P-71")
    record(GRID, order, "inspection", "Inspection", "IN-06", "2026-09-15")
    record(
        GRID,
        order,
        "survey",
        "Survey",
        "SV-08",
        "2026-09-15",
        measures=[("Overall width", "2.200 m")],
    )
    order = {
        "work_order": "WO-82",
        "asset_id": "EW-04",
        "drawing_id": "EW-31",
        "issued_revision": "D",
        "issued_date": "2026-10-02",
        "return_date": "2026-10-14",
        "basis": "Local chainage from origin F, increasing east",
        "measurements": ["chainage_start", "chainage_end"],
        "required_evidence": ["inspection", "survey", "test_certificate"],
        "approved_change": {
            "reference": "CR-12",
            "approved_date": "2026-10-08",
            "values": {"chainage_end": "1412 m"},
        },
    }
    make_order(
        ROAD,
        order,
        "asset_id,record_ref,record_date,basis,chainage_start,chainage_end\n"
        'EW-04,EAR/4,2026-10-01,"Local chainage from origin F, increasing east",1200 m,1400 m\n',
    )
    draw(ROAD, order, "issued", None, "2026-09-24", "D", ["1,200 m", "1,400 m"])
    draw(ROAD, order, "first", "EW-H1", order["return_date"], "D", ["1,200 m", "1,415 m"], "SV-44")
    draw(
        ROAD, order, "revised", "EW-H2", "2026-10-16", "D", ["1,200 m", "1,412 m"], "SV-44", "CR-12"
    )
    record(
        ROAD,
        order,
        "survey",
        "Survey",
        "SV-44",
        "2026-10-12",
        measures=[("Start chainage", "1.200 km"), ("End chainage", "1.412 km")],
    )
    record(ROAD, order, "inspection", "Inspection", "IN-44", "2026-10-13")
    record(ROAD, order, "test", "Test certificate", "TC-44", "2026-10-15")


if __name__ == "__main__":
    main()
