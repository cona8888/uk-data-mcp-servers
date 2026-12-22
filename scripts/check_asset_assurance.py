"""Replay both fictional handbacks through the installed civil stdio server.

The only inputs are the bundled training packs. No owner, model or provider access.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import csv
import io
import json
import sys
from html import escape
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from mcp import Client, StdioServerParameters

from uk_data_mcp.assurance.examples import PACKS, TITLES, example
from uk_data_mcp.assurance.exports import FORMAT, export
from uk_data_mcp.assurance.tools import TOOLS
from uk_data_mcp.civil_server import NAMES

EXPECTED = {
    ("substation", "first"): ("P-17", "B", 0, "-200", 5),
    ("substation", "revised"): ("P-17", "C", 2, "0", 1),
    ("highways", "first"): ("EW-04", "D", 2, "3000", 4),
    ("highways", "revised"): ("EW-04", "D", 3, "0", 0),
}
PARITY_KEYS = (
    "documents",
    "order_sha256",
    "register",
    "comparisons",
    "checks",
    "queries",
    "summary",
    "decision",
)


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


async def call(client, name, args):
    reply = await client.call_tool(name, args)
    result = reply.structured_content
    require(
        not reply.is_error and result and result.get("status") in ("ok", "partial"),
        f"{name} did not return a review.",
    )
    return result


async def check():
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    receipt = {
        "transport": "stdio",
        "input": "Bundled fictional records only",
        "checks": [
            "tool discovery",
            "read-only annotations",
            "labelled return extraction",
            "example and supplied bytes agree",
            "CSV, HTML and JSON exports",
            "no technical acceptance or register write",
        ],
        "runs": [],
    }
    reports = {}
    async with Client(server, read_timeout_seconds=90) as client:
        result = await client.list_tools()
        tools = {t.name: t for t in getattr(result, "tools", result)}
        require(set(tools) == set(NAMES), "Tool list differs from the civil server manifest.")
        for name in TOOLS:
            hints = tools[name].annotations
            require(
                hints.read_only_hint and not hints.open_world_hint and not hints.destructive_hint,
                f"Check MCP annotations for {name}.",
            )
        receipt["tools"] = list(TOOLS)
        for case, stage in PACKS:
            key = case, stage
            args = {"case": case, "stage": stage}
            pack = example(**args)
            review = await call(client, "asset_assurance", args)
            supplied = await call(client, "asset_assurance", pack)
            drawing = await call(
                client, "extract_asset_drawing", {"pdf_base64": pack["documents"]["returned"]}
            )
            require(
                all(review[k] == supplied[k] for k in PARITY_KEYS),
                f"Supplied inputs and example differ for {key}.",
            )
            require(
                "example" not in supplied and review["example"]["fictional"] is True,
                f"Incorrect input attribution for {key}.",
            )
            require(
                drawing["fields"] == review["documents"]["returned"]["fields"],
                f"Drawing extraction differs for {key}.",
            )
            require(
                review["technical_acceptance"] is None
                and review["register_updated"] is False
                and supplied["technical_acceptance"] is None
                and supplied["register_updated"] is False,
                "The checker must leave the decision with the owner.",
            )
            s = review["summary"]
            row = review["comparisons"][-1]
            observed = (
                drawing["fields"]["asset_id"]["value"],
                drawing["fields"]["revision"]["value"],
                s["required_present"],
                row["delta_mm"],
                len(review["queries"]),
            )
            require(observed == EXPECTED[key], f"Unexpected findings for {key}.")
            require(
                bool(row["proposed_edit"]) == (stage == "revised"), f"Unexpected edit for {key}."
            )
            require(
                json.loads(export(review, "evidence")) == review, "Evidence export is incomplete."
            )
            require(drawing["sha256"] in export(review, "report").decode(), "Missing PDF trace.")
            queries = csv.DictReader(io.StringIO(export(review, "queries").decode("utf-8-sig")))
            require(
                [q["code"] for q in queries] == [q["code"] for q in review["queries"]],
                "Technical query log differs from the review.",
            )
            receipt["runs"].append(
                {
                    **args,
                    "work_order": review["order"]["work_order"],
                    "asset_id": observed[0],
                    "drawing_id": drawing["fields"]["drawing_id"]["value"],
                    "issued_revision": review["order"]["issued_revision"],
                    **s,
                    "decision": review["decision"],
                    "technical_acceptance": review["technical_acceptance"],
                    "register_updated": review["register_updated"],
                    "measurements": [
                        {
                            "field": r["field"],
                            **r["display"],
                            "result": r["result"],
                            "proposed_edit": r["proposed_edit"],
                        }
                        for r in review["comparisons"]
                    ],
                    "query_codes": [q["code"] for q in review["queries"]],
                    "parser": drawing["parser"],
                    "order_sha256": review["order_sha256"],
                    "register_text_sha256": review["register"]["sha256"],
                    "pdf_sha256": {role: d["sha256"] for role, d in review["documents"].items()},
                }
            )
            reports[key] = review
            print(
                f"{case:11} {stage:8} {s['open_queries']} queries, "
                f"{s['required_present']}/{s['required_records']} records, {row['display']['delta']}"
            )
    return receipt, reports


def training_zip(path, reports, receipt):
    """Reproducible content for offline teaching. Never accept records or paths from a tool."""
    page = [
        """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Groundwork | Contractor handback examples</title>
<style>
body{font:16px/1.55 system-ui;margin:6vw auto;max-width:850px;padding:0 20px;color:#173b3a}
h1{font:400 clamp(34px,5vw,54px)/1.13 Georgia;margin:12px 0}strong,a{color:#00685b}
h2{font-size:21px;margin:28px 0 6px}article{border-top:1px solid #bdd4cf;padding:10px 0}
article a{margin-right:16px;display:inline-block}small{color:#47635e}
</style></head><body><strong>GROUNDWORK &nbsp; / &nbsp; FICTIONAL EXAMPLES</strong>
<h1>Review a contractor’s handback</h1>
<p>Open the first report and check the draft queries against the original PDFs.
Then open the revised report. Which decisions still belong to the owner?</p>"""
    ]
    path.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as z:
        for (case, stage), report in reports.items():
            folder = f"{case}/{stage}/"
            inputs = example(case, stage)
            z.writestr(folder + "order.json", json.dumps(inputs["order"], indent=2) + "\n")
            z.writestr(folder + "register.csv", inputs["register_csv"])
            for role, data in inputs["documents"].items():
                z.writestr(folder + role + ".pdf", base64.b64decode(data, validate=True))
            if stage == "first":
                page.append(f"<h2>{escape(TITLES[case])}</h2>")
            n = report["summary"]["open_queries"]
            label = "query" if n == 1 else "queries"
            page.append(f"<article><b>{stage.capitalize()} return · {n} open {label}</b><br>")
            for kind, (file, _) in FORMAT.items():
                z.writestr(folder + file, export(report, kind))
                page.append(f'<a href="{folder}{file}">{kind.title()}</a>')
            page.append("<br><small>Original files</small> &nbsp; ")
            for file in ["order.json", "register.csv", *(r + ".pdf" for r in inputs["documents"])]:
                page.append(f'<a href="{folder}{file}">{file}</a>')
            page.append("</article>")
        page.append("""<p>Fictional training records only. Verify all source documents independently.
No site activity, technical acceptance or register change is authorised.</p>
<a href="validation.json">MCP validation record</a></body></html>""")
        z.writestr("index.html", "".join(page))
        z.writestr("validation.json", receipt)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, help="Save a JSON receipt")
    p.add_argument("--check", type=Path, help="Compare results with this JSON receipt")
    p.add_argument("--pack", type=Path, help="Create a new fictional input and output ZIP")
    opts = p.parse_args()
    result, reports = asyncio.run(check())
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if opts.check:
        require(
            json.loads(opts.check.read_bytes()) == result,
            "Results differ from the saved receipt. Review the changes before refreshing it.",
        )
        print("Matches the saved validation record.")
    if opts.out:
        opts.out.parent.mkdir(exist_ok=True, parents=True)
        opts.out.write_text(text, encoding="utf-8", newline="\n")
    if opts.pack:
        training_zip(opts.pack, reports, text)


if __name__ == "__main__":
    main()
