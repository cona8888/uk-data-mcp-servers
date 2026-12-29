"""Printable discrepancy report and a draft question log. Only render freshly computed results."""

from __future__ import annotations

import csv
import io
import json
from html import escape

from ..reporting import _csv_cell

FORMAT = {
    "report": ("assurance-report.html", "text/html"),
    "queries": ("technical-queries.csv", "text/csv"),
    "evidence": ("assurance-evidence.json", "application/json"),
}

CSS = """
*{box-sizing:border-box}body{font:15px/1.5 system-ui,sans-serif;margin:32px auto;padding:0 22px;
max-width:1080px;color:#183739;background:#fff;overflow-wrap:anywhere}h1,h2,h3{line-height:1.2}
h1{font:36px Georgia,serif;margin:12px 0}h2{font-size:21px;margin-top:28px}h3{font-size:16px}
small,.muted{color:#435d61}header{border-top:5px solid #006c65;padding-top:12px}
.tag{color:#006c65;font-weight:bold;letter-spacing:1px;font-size:12px}
table{border-collapse:collapse;font-size:13px;width:100%;font-variant-numeric:tabular-nums}
td,th{text-align:left;padding:7px;vertical-align:top;border-bottom:1px solid #d1dcda}
th{background:#edf4f3}tr,article{break-inside:avoid}article{margin:11px 0;padding:10px 15px;
border:1px solid #cfdddb;border-left:4px solid #98601b;border-radius:3px}article p,article h3{margin:5px 0}
p.call{padding:12px 15px;background:#edf5ef;color:#124c42}.muted{font-size:13px}
code{font-size:12px;overflow-wrap:anywhere}h2,h3{break-after:avoid}
@media(max-width:620px){.scroll{overflow-x:auto}body{font-size:14px;padding:0 12px}}
@page{size:A4;margin:15mm}
@media print{body{padding:0;margin:0;font-size:10pt}h1{font-size:21pt}h2{font-size:14pt}
th,td{padding:4pt;font-size:8.3pt}table{table-layout:fixed}code,.muted{font-size:8pt}.scroll{overflow:visible}}
"""


def esc(x):
    return escape("Unknown" if x is None else str(x), quote=True)


def _location(hit):
    if not hit.get("method"):
        return f"p.{hit['page']} line {hit['line']}"
    method = "OCR" if hit["method"] == "ocr" else "PDF layout"
    if hit.get("rotate_ccw") in {90, 270}:
        method += f" (read {hit['rotate_ccw']}° anticlockwise)"
    if hit.get("contrast_adjusted"):
        method += " / faint ink enhanced"
    if hit.get("page_deskew_degrees"):
        method += f" / page deskewed {hit['page_deskew_degrees']}°"
    if hit.get("deskew_degrees"):
        method += f" / crop deskewed {hit['deskew_degrees']}°"
    score = f" / OCR score {hit['confidence']}" if hit.get("confidence") is not None else ""
    return f"p.{hit['page']} {method}{score} / check box {hit['bbox']} (top left, 0-1000)"


def _table(head, rows):
    parts = ['<div class="scroll"><table><thead><tr>']
    parts.extend(f'<th scope="col">{esc(v)}</th>' for v in head)
    parts.append("</tr></thead><tbody>")
    for row in rows:
        parts.append("<tr>" + "".join(f"<td>{esc(x)}</td>" for x in row) + "</tr>")
    return "".join(parts) + "</tbody></table></div>"


def _label(s):
    return s.replace("_", " ").capitalize()


def html_report(report):
    s = report["summary"]
    o = report["order"]
    reg = report["register"]
    case = report.get("example")
    title = "Infrastructure Asset Assurance"
    drawing_date = report["documents"]["issued"]["fields"].get("record_date", {}).get("value")
    query_count = s["open_queries"]
    query_word = "query" if query_count == 1 else "queries"
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; style-src &#39;unsafe-inline&#39;; base-uri &#39;none&#39;">',
        f"<title>{title} | {esc(o['work_order'])}</title><style>{CSS}</style></head><body>",
        f'<header><div class="tag">{title.upper()} / REVIEW COPY</div>',
        f"<h1>{esc(o['asset_id'])} · {esc(o['work_order'])}</h1>",
    ]
    if case:
        parts.append(
            f"<p><strong>Fictional example</strong> · {esc(case['title'])} · {esc(case['stage'])} submission</p>"
        )
    parts += [
        f"<p>Work order issued {esc(o['issued_date'])} · Drawing {esc(o['drawing_id'])} dated {esc(drawing_date)}"
        f" · Required revision {esc(o['issued_revision'])} · Submission {esc(s['submission'])} cites "
        f"{esc(s['return_revision'])} · Return recorded {esc(o['return_date'])}</p></header>",
        f'<p class="call"><strong>{query_count} open {query_word}</strong> · '
        f"{s['required_present']} of {s['required_records']} required records present. "
        "Owner review required. No work accepted or register changed.</p>",
        "<h2>Record comparison</h2>",
        f"<p>{esc(o['basis'])}. Difference equals return minus target. The original register is preserved.</p>",
    ]
    if change := o.get("approved_change"):
        values = ", ".join(f"{_label(k)} {v}" for k, v in change["values"].items())
        parts.append(
            f"<p>Owner-supplied change {esc(change['reference'])} dated "
            f"{esc(change['approved_date'])} · {esc(values)}. Verify the authorisation.</p>"
        )
    parts.append(
        _table(
            [
                "Field",
                "Register",
                "Issued",
                "Target",
                "Return",
                "Survey",
                "Difference",
                "Return check",
            ],
            [
                [
                    _label(r["field"]),
                    *[
                        r["display"][k]
                        for k in ("register", "issued", "target", "returned", "survey", "delta")
                    ],
                    _label(r["result"]),
                ]
                for r in report["comparisons"]
            ],
        )
    )
    for row in report["comparisons"]:
        parts.append(
            f'<p class="muted">{esc(_label(row["field"]))} · {esc(" / ".join(row["sources"]))}</p>'
        )
        if edit := row["proposed_edit"]:
            parts.append(
                f'<p class="call">For owner review only · {esc(_label(edit["reason"]))} · '
                f"{esc(_label(row['field']))} from {esc(edit['before'])} to {esc(edit['proposed'])}.</p>"
            )
    parts += [
        "<h2>Evidence checklist</h2>",
        _table(
            ["Evidence", "Required", "Reference", "Status", "Exceptions"],
            [
                [
                    _label(x["role"]),
                    "Yes" if x["required"] else "No",
                    x["reference"],
                    _label(x["status"]),
                    ". ".join(x["reasons"]) or "No text exception",
                ]
                for x in report["checks"]
            ],
        ),
        "<h2>Discrepancies and draft technical queries</h2>",
    ]
    if not report["queries"]:
        parts.append(
            "<p>No outstanding text checks. Review the original documents and work separately.</p>"
        )
    for q in report["queries"]:
        parts.append(
            f"<article><h3>{esc(q['id'])} · {esc(q['reviewer'])} · {esc(_label(q['code']))}</h3>"
            f"<p>{esc(q['detail'])}</p><p><strong>Draft</strong> · {esc(q['query'])}</p>"
            f'<p class="muted">{esc(" / ".join(q["sources"]))}</p></article>'
        )
    parts.append("<h2>Limits of the review</h2><ul>")
    parts.extend(f"<li>{esc(v)}</li>" for v in report["limitations"])
    parts += [
        "</ul><h2>Source register</h2>",
        f"<p>{esc(report['provenance'])}</p>",
        f"<p>Owner inputs · SHA-256 <code>{esc(report['order_sha256'])}</code></p>",
        f"<p>Register · {esc(reg['record_ref'])} · row {esc(reg['row'])} · {esc(reg['record_date'])}"
        f" · {esc(reg['basis'])} · {esc(', '.join(reg['problems']) or 'unique row')}</p>",
        f"<p>Register text · SHA-256 <code>{esc(reg['sha256'])}</code></p>",
    ]
    for doc in report["documents"].values():
        parts.append(
            f"<h3>{esc(_label(doc['source']))} · {esc(doc['parser'])}</h3>"
            f"<p>SHA-256 <code>{esc(doc['sha256'])}</code></p>"
        )
        for prob in doc["problems"]:
            parts.append(f"<p>{esc(prob['problem'])} · page {esc(prob['page'])}</p>")
        if doc["fields"]:
            parts.append(
                _table(
                    ["Page and source", "Label", "Extracted text", "State"],
                    [
                        [_location(v), v["label"], v["raw"], item["state"]]
                        for item in doc["fields"].values()
                        for v in item["occurrences"]
                    ],
                )
            )
        for hit in doc.get("fields", {}).get("document_type", {}).get("occurrences", []):
            for label, key in [
                ("Record qualification", "record_note"),
                ("Issue cell", "issue_cell"),
            ]:
                if note := hit.get(key):
                    parts.append(
                        f"<p><strong>{label}</strong> · “{esc(note['raw'])}” · p.{esc(hit['page'])}"
                        f" · box {esc(note['bbox'])} (top left, 0-1000)</p>"
                    )
        for hint in doc.get("stamp_hints", []):
            parts.append(
                f"<p>{esc(hint.get('label', 'Unclear stamp'))} · no status assigned · {esc(_location(hint))}</p>"
            )
        if doc.get("dimensions"):
            parts.append(
                "<h4>Printed dimensions for review</h4>"
                "<p>Check the units, detail and endpoints on the original. "
                "Unassigned figures have no verified measurement basis. "
                "These readings cannot authorise an edit.</p>"
            )
            parts.append(
                _table(
                    ["Page and figure box", "Label", "Printed", "In mm", "Unit evidence"],
                    [
                        [
                            _location(v)
                            + (f" / line {v['line_bbox']}" if "line_bbox" in v else ""),
                            (
                                "Unassigned · " + v["label"]
                                if v["kind"] == "unassigned"
                                else v["label"]
                            )
                            + (" · " + v["context"] if v.get("context") else ""),
                            v["raw"],
                            (
                                v["value_mm"] + " (base term only)"
                                if v["kind"] == "clearance"
                                and v["label"].startswith("Base term only")
                                else v["value_mm"]
                            ),
                            _unit_location(v),
                        ]
                        for v in doc["dimensions"]
                    ],
                )
            )
        if doc["callouts"]:
            parts.append(
                _table(
                    ["Page / line", "Review manually", "Unassigned text"],
                    [[f"{v['page']} / {v['line']}", v["label"], v["raw"]] for v in doc["callouts"]],
                )
            )
    return "".join(parts) + "</body></html>"


def _unit_location(item):
    if item.get("unit_note"):
        note = item["unit_note"]
        basis = {"table_heading": "Table heading", "row_unit": "Row unit"}.get(
            item["unit_basis"], "Unit note"
        )
        return f"{basis} · {note['raw']} · {note['method']} · box {note['bbox']}"
    if item["unit_basis"] == "label":
        return f"Label ({item['printed_unit']}) · box {item['label_bbox']}"
    return "Printed with the value"


def dimensions_csv(doc):
    """One row per review observation, without image data or register proposals."""
    if doc.get("kind") != "asset_drawing_extraction" or not doc.get("dimensions"):
        raise ValueError("No printed dimensions available. Check the original drawing.")
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(
        [
            "status",
            "page",
            "kind",
            "label",
            "printed",
            "printed_unit",
            "value_mm",
            "context",
            "unit_basis",
            "unit_evidence",
            "method",
            "ocr_score",
            "box_left_1000",
            "box_top_1000",
            "box_right_1000",
            "box_bottom_1000",
            "label_box_1000",
            "line_box_1000",
            "position_method",
            "text_layer_box_1000",
            "contrast_adjusted",
            "page_deskew_degrees",
            "page_warnings",
            "source_sha256",
        ]
    )
    for item in doc["dimensions"]:
        warnings = sorted(
            {v["problem"] for v in doc["problems"] if v["page"] in (None, item["page"])}
        )
        cells = [
            "verify_on_original",
            item["page"],
            item["kind"],
            item["label"],
            item["raw"],
            item["printed_unit"],
            item["value_mm"],
            item.get("context"),
            item["unit_basis"],
            _unit_location(item),
            item["method"],
            item.get("confidence"),
            *item["bbox"],
            item.get("label_bbox"),
            item.get("line_bbox"),
            item.get("position_method", item["method"]),
            item.get("text_layer_bbox"),
            "yes" if item.get("contrast_adjusted") else "",
            item.get("page_deskew_degrees"),
            " | ".join(warnings),
            doc["sha256"],
        ]
        writer.writerow([_csv_cell(v) for v in cells])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def queries_csv(report):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(
        [
            "work_order",
            "asset_id",
            "submission",
            "return_date",
            "id",
            "reviewer",
            "code",
            "field",
            "finding",
            "draft_query",
            "sources",
            "example",
            "status",
        ]
    )
    for q in report["queries"]:
        o = report["order"]
        cells = [
            o["work_order"],
            o["asset_id"],
            report["summary"]["submission"],
            o["return_date"],
            q["id"],
            q["reviewer"],
            q["code"],
            q["field"],
            q["detail"],
            q["query"],
            " / ".join(q["sources"]),
            report.get("example", {}).get("case"),
            "open",
        ]
        writer.writerow([_csv_cell(v) for v in cells])
    return out.getvalue()


def export(report, kind):
    if kind == "queries":
        return ("\ufeff" + queries_csv(report)).encode("utf-8")
    if kind == "report":
        return html_report(report).encode("utf-8")
    if kind == "evidence":
        return (json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode(
            "utf-8"
        )
    raise ValueError("Unknown asset export.")
