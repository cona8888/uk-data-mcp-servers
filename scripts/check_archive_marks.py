"""Re-run the separate archive check on previously used sheets. Scores only."""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import logging
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

from mcp import Client, StdioServerParameters

if __package__:
    from . import check_bridge_insets as insets
    from . import check_bridge_reserve as reserve
else:
    import check_bridge_insets as insets
    import check_bridge_reserve as reserve

require = reserve.require
PANELS = {"insets": 8, "film28": 106, "trial27": 46, "highways": 16, "stamps": 42, "structures": 32}


def score(result, target, digest):
    if result.get("status") == "error":
        row = {"stopped": True, "sha256": digest}
        if "render limits" in result.get("error", {}).get("message", ""):
            row["render_limit"] = True
        return row
    require(
        result.get("status") == "partial"
        and result["sha256"] == digest
        and result["kind"] == "archive_marks"
        and result["review_required"] is True
        and not ({"fields", "decision", "dimensions"} & result.keys()),
        "Unverified archive reply",
    )
    row = {"sha256": digest, "issues": result["issues"]}
    if hit := result.get("footer") or result.get("number"):
        actual = hashlib.sha256(hit["source_text"].encode("ascii")).hexdigest()
        expect = target.get("drawing_id_sha256")
        if not expect and target.get("drawing_id"):
            expect = hashlib.sha256(target["drawing_id"].encode("ascii")).hexdigest()
        row.update(number_sha256=actual, bbox=hit["bbox"])
        if result.get("number"):
            row.update(repeated=actual == expect, repeat_bbox=hit["repeat_bbox"])
        else:
            row["footer"] = actual == expect
    if hit := result.get("revision_lead"):
        require(
            "repeated" in row
            and hit["method"] == "cell_ocr"
            and hit["source_text"].isascii()
            and hit["source_text"].isdecimal()
            and 1 <= len(hit["source_text"]) <= 2,
            "Unexpected revision label",
        )
        row.update(
            cell_revision=target.get("revision") == hit["source_text"],
            revision_bbox=hit["bbox"],
            revision_sha256=hashlib.sha256(hit["source_text"].encode("ascii")).hexdigest(),
        )
    if hit := result.get("main_span_lead"):
        printed = hit["printed_value"]
        require(
            "repeated" in row
            and hit["method"] == "span_ocr"
            and hit["context"] in ("title", "note")
            and hit["page"] == 1
            and printed.endswith("m")
            and printed[:-1].isascii()
            and printed[:-1].isdecimal()
            and 10 <= int(printed[:-1]) <= 9999
            and hit["source_text"].split()[-3] == printed,
            "Unsupported main span",
        )
        value = str(int(printed[:-1]) * 1000)
        matches = [
            i
            for i, point in enumerate(target.get("dimensions", []))
            if point["kind"] == "span"
            and point["value_mm"] == value
            and reserve.scan.contains(hit["bbox"], point["centre"])
        ]
        row["spans"] = [
            {
                "bbox": hit["bbox"],
                "line_bbox": hit["line_bbox"],
                "value_mm": value,
                "context": hit["context"],
                "matched_index": matches[0] if len(matches) == 1 else None,
            }
        ]
    if "inset" in result:
        row["inset"] = result["inset"]
    if hit := result.get("caption"):
        row["caption_sha256"] = hashlib.sha256(hit["source_text"].encode("ascii")).hexdigest()
        row["caption_bbox"] = hit["bbox"]
    if leads := result.get("printed_leads"):
        remaining = set(range(len(target.get("dimensions", []))))
        row["widths"] = []
        for item in leads:
            amount, label = item["source_text"].lower().split()
            require(amount.endswith("m") and label == "wide", "Unsupported width label")
            value = Decimal(amount[:-1]) * 1000
            require(
                value.is_finite() and value == value.to_integral_value() and 0 < value < 100000,
                "Unsupported width",
            )
            matches = [
                i
                for i in remaining
                if target["dimensions"][i]["kind"] == "width"
                and value == Decimal(target["dimensions"][i]["value_mm"])
                and reserve.scan.contains(item["bbox"], target["dimensions"][i]["centre"])
            ]
            index = matches[0] if len(matches) == 1 else None
            if index is not None:
                remaining.remove(index)
            row["widths"].append(
                {
                    "bbox": item["bbox"],
                    "label_bbox": item["label_bbox"],
                    "value_mm": format(value.quantize(Decimal(1)), "f"),
                    "matched_index": index,
                }
            )
    if note := result.get("figure_note"):
        require(note["unit"] == "mm" and note["rotate_ccw"] in (90, 270), "Invalid note")
        row["note"] = {"bbox": note["bbox"], "rotate_ccw": note["rotate_ccw"]}
        row["figures"] = []
        remaining = set(range(len(target.get("dimensions", []))))
        for fig in result["figure_leads"]:
            require(
                fig["source_text"].isdecimal() and fig["rotate_ccw"] == note["rotate_ccw"],
                "Invalid local figure",
            )
            matches = [
                i
                for i in remaining
                if target["dimensions"][i]["kind"] == "unassigned"
                and target["dimensions"][i]["value_mm"] == fig["source_text"]
                and reserve.scan.contains(fig["bbox"], target["dimensions"][i]["centre"])
            ]
            index = matches[0] if len(matches) == 1 else None
            if index is not None:
                remaining.remove(index)
            row["figures"].append(
                {
                    "bbox": fig["bbox"],
                    "line_bbox": fig["line_bbox"],
                    "value_mm": fig["source_text"],
                    "matched_index": index,
                }
            )
    if hit := result.get("stamp"):
        a, b, r, z = hit["bbox"]
        match = any(
            a <= mark["centre"][0] <= r and b <= mark["centre"][1] <= z
            for mark in target.get("marks", [])
            if mark["kind"] == "stamp"
        )
        row.update(stamp=match and target["as_built"] is True, bbox=hit["bbox"])
    if hit := result.get("wording"):
        require(not result.get("stamp") and not result.get("footer"), "Ambiguous record lead")
        a, b, r, z = hit["bbox"]
        kinds = {
            mark["kind"]
            for mark in target.get("marks", [])
            if a <= mark["centre"][0] <= r and b <= mark["centre"][1] <= z
        }
        row.update(wording=hit["method"], bbox=hit["bbox"], locations=sorted(kinds))
        if "note_bbox" in hit:
            row.update(note_bbox=hit["note_bbox"])
    return row


def summary(rows):
    return dict(
        Counter(
            "stopped"
            if row.get("stopped")
            else "correct_footer"
            if row.get("footer")
            else "other_footer"
            if "footer" in row
            else "stamp_hit"
            if row.get("stamp")
            else "other_mark"
            if "stamp" in row
            else "wording_at_stamp"
            if "stamp" in row.get("locations", [])
            else "wording_elsewhere"
            if "wording" in row
            else "correct_repeat"
            if row.get("repeated")
            else "other_repeat"
            if "repeated" in row
            else "small_drawing"
            if "inset" in row
            else "blank"
            for row in rows.values()
        )
    )


async def run(cache, fetch, rail=False, figures=False, records=False, addendum=False, plots=False):
    reserve.bridge.check_ocr()
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "uk_data_mcp.civil_server", "serve"]
    )
    sets = {}
    async with Client(server, read_timeout_seconds=50) as client:
        panels = (
            {"plots": 27}
            if plots
            else {"addendum": 28}
            if addendum
            else {"records": 36}
            if records
            else {"diagrams": 22}
            if figures
            else {"rail": 19}
            if rail
            else PANELS
        )
        for panel, count in panels.items():
            rows = {}
            if panel in ("insets", "rail", "diagrams", "records", "addendum", "plots"):
                spec = insets.manifest(rail, figures, records, addendum, plots)
                sheets = insets.samples(spec, cache, fetch)
            else:
                sample = reserve.samples if panel in reserve.ALL else reserve.scan.samples
                sheets = sample(panel, cache, fetch)
            for name, data, target in sheets:
                encoded = base64.b64encode(data).decode("ascii")
                reply = await client.call_tool("check_archive_marks", {"pdf_base64": encoded})
                require(name not in rows, "Duplicate sheet")
                result = reply.structured_content
                rows[name] = score(result, target, reserve.nh.digest(data))
                print(panel, name, summary({name: rows[name]}), flush=True)
            require(len(rows) == count, "Missing sheets")
            sets[panel] = {"rows": rows, "summary": summary(rows)}
    from uk_data_mcp import (
        _archive_wording,
        _archive_worker,
        _report_insets,
        _short_stamp,
        _survey_figures,
        archive_review,
    )

    return {
        "scope": "scheme assessment drawings"
        if plots
        else "further UK and NZ drawings"
        if addendum
        else "UK and NZ archive controls"
        if records
        else "further survey drawings"
        if figures
        else "railway sample"
        if rail
        else "post-review retest",
        "transport": "stdio",
        "reader": reserve.identity(),
        "archive_modules": {
            m.__name__: reserve.nh.digest(Path(m.__file__).read_bytes().replace(b"\r\n", b"\n"))
            for m in (
                _archive_worker,
                _archive_wording,
                _report_insets,
                _short_stamp,
                _survey_figures,
                archive_review,
            )
        },
        "sets": sets,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=reserve.nh.ROOT / "data/raw")
    parser.add_argument("--fetch", action="store_true", help="Retrieve missing public PDFs")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--rail", action="store_true", help="Use the railway sample")
    choice.add_argument("--records", action="store_true", help="Use UK and NZ archive controls")
    choice.add_argument("--addendum", action="store_true", help="Use the 28 further drawing pages")
    choice.add_argument(
        "--plots", action="store_true", help="Use all 27 scheme assessment drawings"
    )
    choice.add_argument(
        "--diagrams", action="store_true", help="Use the 22 further survey drawings"
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose an unused output path")
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    out = asyncio.run(
        run(
            args.cache,
            args.fetch,
            args.rail,
            args.diagrams,
            args.records,
            args.addendum,
            args.plots,
        )
    )
    with args.out.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(out, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
