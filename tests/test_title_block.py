"""Synthetic sheets exercise the local worker without licensed owner documents."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json

import pypdfium2 as pdfium
import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from starlette.testclient import TestClient

from scripts.check_public_highways import tiff_pdf
from uk_data_mcp.assurance.drawing import _extract, extract_documents
from uk_data_mcp.assurance.examples import example
from uk_data_mcp.assurance.exports import dimensions_csv, export
from uk_data_mcp.assurance.recognition import Reader, region, transform
from uk_data_mcp.assurance.review import review
from uk_data_mcp.assurance.title_block import (
    Word,
    drawing_number,
    recognise,
    revision,
    scan_warnings,
    segmented,
    status_hits,
    status_warnings,
    words_from_glyphs,
)
from uk_data_mcp.assurance.tools import run
from uk_data_mcp.webapp import create_app


def encoded(blob):
    return base64.b64encode(blob).decode("ascii")


def sheet(*codes, extra=()):
    """Paint values and headings deliberately out of text-stream order."""
    doc = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    fonts = DictionaryObject({NameObject("/F1"): doc._add_object(font)})
    for code in codes:
        p = doc.add_blank_page(width=2000, height=1400)
        p[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
        content = DecodedStreamObject()
        stream = []
        positions = [
            (1620, 106, 16, code),
            (1620, 132, 11, "Drawing Number"),
            (1880, 132, 11, "Revision"),
            (1620, 290, 18, "AS BUILT"),
            (1850, 365, 11, "SCALE"),
            (1880, 106, 16, "C03"),
            *extra,
        ]
        for x, y, sz, s in positions:
            stream.append(f"BT /F1 {sz} Tf {x} {y} Td <{s.encode('ascii').hex()}> Tj ET")
        content.set_data("\n".join(stream).encode("ascii"))
        p[NameObject("/Contents")] = doc._add_object(content)
    b = io.BytesIO()
    doc.write(b)
    return b.getvalue()


def tiff(im, **kw):
    b = io.BytesIO()
    im.save(b, format="TIFF", compression="tiff_deflate", dpi=(200, 200), **kw)
    return b.getvalue()


def problems(doc):
    return {p["problem"] for p in doc["problems"]}


def test_reading_order_cannot_supply_headings_or_lose_valid_values():
    result = extract_documents({"single": encoded(sheet("BX-7216"))})["single"]
    assert result["status"] == "partial" and "verify_title_block" in problems(result)
    assert "preview_png" not in json.dumps(result)
    for k, expected in {
        "drawing_id": "BX-7216",
        "revision": "C03",
        "document_type": "as-built",
    }.items():
        field = result["fields"][k]
        assert field["value"] == expected
        hit = field["occurrences"][0]
        assert hit["method"] == "layout" and hit["confidence"] is None
        assert hit["line"] is None and hit["page"] == 1
        assert 790 < hit["bbox"][0] < 980 and 765 < hit["bbox"][1] < 970


@pytest.mark.parametrize(
    "name",
    [
        "SCALE",
        "Status",
        "Drawing",
        "REV.",
        "Sheet",
        "ISSUE",
        "Date",
        "By",
        "Suitability",
        "Approved",
        "No.DateDescriptionDrawnChkd",
        "DetailsDate",
        "DateRev",
    ],
)
def test_heading_is_never_an_id_or_revision(name):
    assert not drawing_number(name) and not revision(name)
    for sep in ("\n", ": ", " = "):
        doc = _extract(
            {"pages": [f"Drawing No{sep}{name}\nRevision{sep}{name}"]},
            "drawing",
            "hash",
            "synthetic",
        )
        assert not any(v["value"] for v in doc["fields"].values())
        assert doc["status"] == "partial"


def test_conflicting_explicit_and_spatial_fields_never_select_a_winner():
    docs = extract_documents(
        {
            "separate": encoded(sheet("BX-7216", "BX-7217")),
            "same": encoded(sheet("BX-7216", extra=[(50, 1100, 14, "Drawing No: BX-7217")])),
        },
        include_previews=True,
    )
    for doc in docs.values():
        f = doc["fields"]["drawing_id"]
        assert f["state"] == "ambiguous" and f["value"] is None
        assert {h["raw"] for h in f["occurrences"]} == {"BX-7216", "BX-7217"}
        assert doc["status"] == "partial"
    assert docs["separate"]["fields"]["revision"]["value"] == "C03"
    assert json.dumps(docs).count("preview_png") == 5


def test_local_inspector_shows_bounded_pixels_while_mcp_defaults_to_no_pixels():
    payload = {"pdf_base64": encoded(sheet("BX-7216"))}
    assert "preview_png" not in json.dumps(run("extract_asset_drawing", payload))
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        response = client.post("/api/assurance/extract", json=payload)
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        out = response.json()
        assert out["fields"]["revision"]["value"] == "C03"
        for field in out["fields"].values():
            if (occ := field["occurrences"][0]).get("method"):
                blob = base64.b64decode(occ["preview_png"], validate=True)
                assert len(blob) <= 44000
                with Image.open(io.BytesIO(blob)) as im:
                    assert im.format == "PNG" and im.width <= 760 and im.height <= 150
                    assert im.getextrema()[0][0] < 100
        assert (
            client.post(
                "/api/assurance/extract", json={**payload, "include_previews": True}
            ).status_code
            == 400
        )
    assert run("extract_asset_drawing", {**payload, "include_previews": "yes"})["status"] == "error"


@pytest.mark.parametrize("role", ["issued", "returned", "inspection", "photo_record"])
def test_unverified_title_blocks_never_clear_decision_or_propose_edits(role):
    pack = example("highways", "revised")
    pack["documents"][role] = encoded(sheet("EW-31", extra=[(1620, 430, 16, "SUPERSEDED")]))
    report = review(**pack)
    doc = report["documents"][role]
    assert {"verify_title_block", "check_superseded"} <= problems(doc)
    assert report["decision"] == "resolve_queries"
    assert report["technical_acceptance"] is None and not report["register_updated"]
    assert all(c["proposed_edit"] is None for c in report["comparisons"])
    html = export(report, "report")
    assert b"PDF layout" in html and b"line None" not in html
    assert b"preview_png" not in export(report, "evidence")


def test_cropped_and_rotated_pdf_coordinates():
    expected = {
        0: (100, 500, 300, 900),
        90: (100, 100, 500, 300),
        180: (700, 100, 900, 500),
        270: (500, 700, 900, 900),
    }
    for rotation, rect in expected.items():
        assert transform((20, 25, 40, 45), (10, 20, 110, 70), rotation) == pytest.approx(rect)
    with pytest.raises(ValueError):
        region(Image.new("L", (20, 10)), (10, 20, 1040, 50))


def test_small_plan_annotations_do_not_split_a_row_of_larger_glyphs():
    glyphs = [Word(".", 400, 940, 401, 941), Word(".", 405, 940.4, 406, 941.4)]
    glyphs.extend(
        Word(c, 820 + 5 * i, 936 + (i % 2) * 0.07, 825 + 5 * i, 946 + (i % 2) * 0.07)
        for i, c in enumerate("TX34-BB-12345")
    )
    assert "TX34-BB-12345" in [w.text for w in words_from_glyphs(glyphs, 0.7)]


@pytest.mark.parametrize("below", [False, True])
def test_seven_cell_numbers_need_every_component(below):
    words = []
    for xs, headings, codes, y, dy in [
        ([802, 840, 876], "Project Originator Volume", "TX21 KLJ FL", 900, 9),
        (
            [802, 832, 850, 870],
            "Location Type Role Number",
            "XX DR S 0002",
            930 if below else 920,
            -9 if below else 9,
        ),
    ]:
        for x, h, v in zip(xs, headings.split(), codes.split(), strict=True):
            words.extend((Word(h, x, y, x + 10, y + 5), Word(v, x, y + dy, x + 9, y + dy + 5, 91)))
    assert segmented(words).text == "TX21-KLJ-FL-XX-DR-S-0002"
    assert segmented(words[:-1]) is None
    assert segmented(words + [words[-1]]) is None


def test_notes_low_scores_and_suffixes_do_not_invent_status_or_revision():
    title = [
        Word("Dwg", 805, 890, 820, 896),
        Word("No.", 823, 890, 835, 896),
        Word("REV", 940, 890, 955, 896),
        Word("BX-7216/AB", 806, 903, 858, 914, 88),
    ]
    note = [
        Word("NOT", 800, 810, 816, 824),
        Word("AS", 818, 810, 830, 824),
        Word("BUILT", 833, 810, 855, 824),
    ]
    assert [x["key"] for x in recognise(title + note, "ocr")] == ["drawing_id"]
    assert not status_hits([Word("AS-BUILT", 802, 843, 849, 858, 62)], [], "ocr")
    assert status_warnings([Word("OBSOLETE", 820, 770, 860, 786, 95)]) == ["check_obsolete"]
    assert not recognise(title[:-1] + [Word("AB-230", 805, 903, 850, 912, 24)], "ocr")


def test_one_frame_only_and_bounded_ocr(monkeypatch):
    im = Image.new("1", (256, 200), 1)
    files = {
        "multi": encoded(tiff(im, save_all=True, append_images=[im])),
        "wide": encoded(tiff(Image.new("L", (25000, 25)))),
    }
    result = extract_documents(files)
    assert problems(result["multi"]) == {"tiff_single_page_required"}
    assert problems(result["wide"]) == {"tiff_raster_limit"}

    def unavailable(self):
        raise ImportError

    monkeypatch.setattr(Reader, "engine", unavailable)
    reader = Reader()
    assert reader.examine(im, allow_ocr=True, show=False)["issues"] == ["ocr_unavailable"]
    reader.remaining = 0
    assert reader.examine(im, allow_ocr=True, show=False)["issues"] == ["ocr_page_limit"]


def test_tiff_wrapper_really_renders_pixels_with_fractional_dpi():
    im = Image.new("1", (1573, 1117), 1)
    im.paste(0, (1110, 903, 1390, 1040))
    data = tiff_pdf(tiff(im))
    with pdfium.PdfDocument(data) as doc:
        rendered = doc[0].render(scale=1, grayscale=True).to_pil()
        assert rendered.getextrema() == (0, 255)


def test_ocr_real_pixels_only_extract_sheet_metadata():
    pytest.importorskip("tesserocr")
    pytest.importorskip("tessdata")
    with pdfium.PdfDocument(sheet("BX-7216", extra=[(1650, 450, 17, "Width: 22 m")])) as doc:
        im = doc[0].render(scale=2, grayscale=True).to_pil().convert("1")
    raw = tiff(im)
    result = extract_documents(
        {"scan": encoded(raw), "copy": encoded(tiff_pdf(raw))}, include_previews=True
    )
    for record in result.values():
        assert record["status"] == "partial"
        assert "verify_title_block" in problems(record)
        assert "tesseract" in record["parser"].lower()
        fields = record["fields"]
        assert set(fields) <= {"drawing_id", "revision", "document_type"}
        assert fields["drawing_id"]["value"] == "BX-7216"
        hit = fields["drawing_id"]["occurrences"][0]
        assert hit["method"] == "ocr" and 0 <= hit["confidence"] <= 100
        assert hit["preview_png"]


@pytest.mark.parametrize("kind", ["layout", "scan", "faded"])
def test_shipped_title_examples_over_local_mcp(kind):
    if kind != "layout":
        pytest.importorskip("tesserocr")
        pytest.importorskip("tessdata")
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        assert client.get("/api/assurance/title-example/unknown").status_code == 404
        sheet = client.get(f"/api/assurance/title-example/{kind}")
        assert sheet.status_code == 200 and sheet.content.startswith(b"%PDF-")
        doc = client.post(
            "/api/assurance/extract", json={"pdf_base64": encoded(sheet.content)}
        ).json()
        assert doc["status"] == "partial" and "verify_title_block" in problems(doc)
        expected = {"drawing_id": "BX-7216", "revision": "C03", "document_type": "as-built"}
        for key, value in expected.items():
            item = doc["fields"][key]
            assert item["review_required"] and item["value"] == value
            hit = item["occurrences"][0]
            assert hit["method"] == ("layout" if kind == "layout" else "ocr")
            assert hit["preview_png"] and hit["page"] == 1
        assert not doc["fields"].keys() & {"length", "width"}
        assert {d["kind"]: d["value_mm"] for d in doc["dimensions"]} == {
            "length": "24000",
            "width": "1800",
        }
        assert all(d["review_required"] for d in doc["dimensions"])
        if kind == "faded":
            assert all(
                d["contrast_adjusted"] and 1.2 < d["page_deskew_degrees"] < 2
                for d in doc["dimensions"]
            )
        if kind == "layout":
            csv_file = client.post(
                "/api/assurance/dimensions", json={"pdf_base64": encoded(sheet.content)}
            )
            assert csv_file.status_code == 200
            assert csv_file.headers["content-type"].startswith("text/csv")
            assert csv_file.content == dimensions_csv(doc)
            rows = list(csv.DictReader(io.StringIO(csv_file.content.decode("utf-8-sig"))))
            assert len(rows) == 2
            assert {r["source_sha256"] for r in rows} == {hashlib.sha256(sheet.content).hexdigest()}
            assert {r["printed_unit"] for r in rows} == {"m"}
            assert {r["status"] for r in rows} == {"verify_on_original"}
            assert all(r["page"] == "1" and r["label_box_1000"] for r in rows)
            assert "preview_png" not in csv_file.text
            for params in (doc, {"case": "highways"}, {"dimensions": doc["dimensions"]}):
                assert client.post("/api/assurance/dimensions", json=params).status_code == 400


def test_csv_handles_untrusted_captions_and_unassigned_figures():
    doc = {
        "kind": "asset_drawing_extraction",
        "sha256": "ab" * 32,
        "problems": [],
        "dimensions": [
            {
                "kind": "unassigned",
                "label": " =1+1",
                "raw": "204",
                "unit_basis": "sheet_note",
                "page": 2,
                "bbox": [100, 300, 120, 320],
                "method": "ocr",
                "value_mm": "204",
                "printed_unit": "mm",
                "line_bbox": [75, 310, 135, 310],
                "unit_note": {"raw": "mm", "method": "layout", "bbox": [5, 5, 20, 20]},
                "context": "@unsafe",
                "confidence": 81,
                "preview_png": "private",
            }
        ],
    }
    text = dimensions_csv(doc).decode("utf-8-sig")
    [r] = csv.DictReader(io.StringIO(text))
    assert r["label"].startswith("'") and r["context"] == "'@unsafe"
    assert r["kind"] == "unassigned" and r["value_mm"] == "204" and r["ocr_score"] == "81"
    assert r["line_box_1000"] == "[75, 310, 135, 310]"
    assert "Unit note" in r["unit_evidence"] and "private" not in text
    with pytest.raises(ValueError, match="No printed"):
        dimensions_csv({**doc, "dimensions": []})


def test_wrong_key_from_title_reader_never_becomes_a_measurement():
    with pytest.raises(ValueError, match="title metadata"):
        _extract(
            {"pages": [""], "regions": [{"hits": [{"key": "width", "value": "98 m"}]}]},
            "drawing",
            "hash",
            "synthetic",
        )


def test_status_option_list_requires_checking_the_mark():
    choices = [
        Word("Status", 806, 845, 830, 852),
        Word("PRELIMINARY", 806, 853, 870, 859),
        Word("CONSTRUCTION", 806, 861, 888, 868),
        Word("AS-BUILT", 806, 869, 866, 876),
    ]
    assert status_warnings(choices) == ["check_status_options"]
    assert not status_hits(choices, choices[:1], "layout")
    assert status_hits([choices[0], choices[-1]], choices[:1], "layout")


def test_ocr_does_not_substitute_zero_for_a_letter():
    words = [
        Word("Drawing No", 820, 900, 860, 906, 93),
        Word("Rev", 941, 900, 958, 906, 91),
        Word("AA-5680", 820, 911, 863, 919, 96),
        Word("PO7", 941, 911, 957, 919, 90),
    ]
    assert [v["key"] for v in recognise(words, "ocr")] == ["drawing_id"]
    assert len(recognise(words, "layout")) == 2


def test_single_component_row_accepts_explicit_hyphens_and_two_word_location():
    labels = "PIN Originator Volume Location Type Role Number".split()
    words = [
        Word(label, x, 920, x + 10, 926, 95)
        for label, x in zip(labels, [521, 570, 598, 647, 716, 738, 756], strict=True)
    ]
    words.extend(
        Word(value, x, 932, end, 941, 92)
        for value, x, end in [
            ("EX7218", 521, 558),
            ("-AAA-TSN-", 567, 617),
            ("R1", 643, 654),
            ("J2", 656, 663),
            ("-DR-CH-", 714, 752),
            ("0722", 756, 777),
        ]
    )
    assert segmented(words).text == "EX7218-AAA-TSN-R1 J2-DR-CH-0722"
    assert not segmented(words[1:])


def test_raster_with_misleading_text_layer_is_flagged():
    # A full-sheet raster can already contain hidden or misleading selectable text.
    raster = tiff_pdf(tiff(Image.new("1", (1500, 1000), 1)))
    writer = PdfWriter(clone_from=io.BytesIO(raster))
    doc = writer.pages[0]
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    doc["/Resources"][NameObject("/Font")] = DictionaryObject(
        {NameObject("/F"): writer._add_object(font)}
    )
    content = DecodedStreamObject()
    content.set_data(
        doc.get_contents().get_data() + b"\nBT /F 10 Tf 40 200 Td 3 Tr (Width: 20 m) Tj ET"
    )
    doc[NameObject("/Contents")] = writer._add_object(content)
    b = io.BytesIO()
    writer.write(b)
    record = extract_documents({"issue": encoded(b.getvalue())})["issue"]
    assert record["status"] == "partial" and "verify_image_text" in problems(record)
    assert record["fields"]["width"]["review_required"]


def test_map_text_overlapping_the_number_does_not_create_an_extra_component():
    words = []
    for xs, headings, codes, y, dy in [
        ([800, 850, 890], "Scheme Originator Volume", "TX21 TST FL", 900, 9),
        ([800, 852, 870, 890], "Location Type Role Number", "AL_04 DR S 0002", 930, -9),
    ]:
        for x, h, v in zip(xs, headings.split(), codes.split(), strict=True):
            x0 = x + 8 if h == "Location" else x
            words.extend([Word(h, x, y, x + 10, y + 5), Word(v, x0, y + dy, x0 + 12, y + dy + 8)])
    words.append(Word("UV", 798, 923, 802, 927))
    assert segmented(words).text == "TX21-TST-FL-AL_04-DR-S-0002"


def test_complete_component_header_accepts_a_single_identifier_and_never_a_fragment():
    columns = "Project Originator Zone Level Type Role Number Status Rev".split()
    row = [Word(k, 790 + i * 20, 950, 805 + i * 20, 956) for i, k in enumerate(columns)]
    row.extend(Word("-", 806 + i * 20, 950, 808 + i * 20, 956) for i in range(6))
    code = "XX82-XYZ-HWY-L1-DR-H-0112"
    result = recognise(
        row + [Word(code, 792, 960, 926, 968), Word("P01", 951, 960, 969, 968)], "layout"
    )
    assert [(v["key"], v["value"]) for v in result] == [("drawing_id", code), ("revision", "P01")]
    assert not recognise(row + [Word("XX82-XYZ-L1-DR-H-0112", 792, 960, 926, 968)], "layout")
    assert not recognise(row[1:] + [Word(code, 792, 960, 926, 968)], "layout")


def test_short_no_needs_a_scale_and_date_and_a_structured_serial():
    data = [
        Word("No.", 835, 930, 847, 936, 96),
        Word("ZZ/10/012345/05", 854, 930, 933, 936, 94),
        Word("Scale", 910, 910, 932, 915, 91),
        Word("Date", 831, 910, 851, 915, 93),
    ]
    assert not recognise(data[:-1], "ocr")
    assert recognise(data, "ocr")[0]["value"] == "ZZ/10/012345/05"
    assert not recognise(data[:1] + [Word("10/01/2025", 854, 930, 933, 936, 94)] + data[2:], "ocr")


def test_revision_shaped_suffix_is_kept_inside_the_identifier():
    assert drawing_number("PRJ07/APP/12.0(B)")
    assert not drawing_number("PRJ07/APP/12.0(B")
    assert not drawing_number("PRJ07/APP/12.0(TITLE)")
    inputs = [Word("Drawing No", 812, 920, 860, 926), Word("PRJ07/APP/12.0(B)", 817, 932, 901, 939)]
    hit = recognise(inputs, "layout")
    r = _extract(
        {"pages": [""], "regions": [{"issues": ["verify_title_block"], "hits": hit}]},
        "test",
        "hash",
        "test",
    )
    assert r["fields"]["drawing_id"]["value"] == "PRJ07/APP/12.0(B)"
    assert "revision" not in r["fields"]


@pytest.mark.parametrize("ambiguous", ["PO7", "ABO1", "ATI3", "PI2"])
def test_confusable_ocr_revision_demands_a_check(ambiguous):
    words = [
        Word("Drawing No", 820, 900, 860, 906, 96),
        Word("Rev", 940, 900, 958, 906, 91),
        Word("B-901", 820, 911, 863, 918, 97),
        Word(ambiguous, 941, 912, 957, 919, 94),
    ]
    assert "check_ocr_revision" in scan_warnings(words)
    assert [r["key"] for r in recognise(words, "ocr")] == ["drawing_id"]


def test_sideways_crop_keeps_original_coordinates(monkeypatch):
    from uk_data_mcp.assurance import recognition

    im = Image.new("L", (780, 1160), 0)
    words = [
        Word("Drawing Number", 820, 900, 868, 906, 93),
        Word("NX-34567", 821, 913, 876, 922, 92),
    ]
    monkeypatch.setattr(recognition, "tess_words", lambda *args: words)
    results, warnings = recognition._sideways(im, None)
    assert "check_orientation" in warnings
    assert results[0]["rotate_ccw"] == 90
    assert results[0]["bbox"] == [78, 821, 87, 876]
    assert recognition._turned_box(results[0]["bbox"], 270) == [821, 913, 876, 922]
    assert recognition._sideways(Image.new("L", (1200, 760)), None) == ([], [])


def test_ocr_heading_attached_to_number_retains_raw_characters():
    words = [Word("Drawing", 710, 940, 758, 951, 96), Word("NoAB38—AS03", 765, 940, 863, 952, 85)]
    hits = recognise(words, "ocr")
    assert hits[0]["value"] == "AB38-AS03" and hits[0]["source_text"] == "NoAB38—AS03"
    assert not recognise(words[1:], "ocr")
    assert not recognise([words[0], Word("NoAB38—AS03", 765, 940, 863, 952, 45)], "ocr")


@pytest.mark.parametrize("code", ["XYO14002/APP/22.1(A)", "N23I77", "RD-42O08"])
def test_suspect_drawing_letters_are_withheld_only_on_scans(monkeypatch, code):
    from uk_data_mcp.assurance import recognition

    words = [Word("Drawing Number", 805, 900, 850, 906, 91), Word(code, 805, 910, 924, 919, 93)]
    assert recognise(words, "layout")[0]["value"] == code
    monkeypatch.setattr(recognition, "tess_words", lambda *args: words)
    hits, issues = recognition.scan(Image.new("L", (1300, 900), 0), None)
    assert not hits
    assert "check_ocr_number" in issues


def test_three_project_columns_are_distinct_from_a_revision():
    words = [
        Word("Drawing", 892, 930, 910, 935, 93),
        Word("Number", 913, 930, 939, 935, 94),
        Word("Project", 865, 943, 881, 949, 95),
        Word("Number", 885, 943, 900, 949, 93),
        Word("Drawing", 910, 943, 925, 949, 96),
        Word("Revision", 942, 943, 958, 949, 97),
        Word("FP016", 868, 952, 895, 961, 93),
        Word("413", 912, 952, 925, 961, 96),
        Word("A", 944, 952, 955, 961, 51),
    ]
    assert [v["value"] for v in recognise(words, "ocr")] == ["FP016-413"]


@pytest.mark.parametrize("code", ["AA-02/78(B)", "XR21-A1-B9-J2 BRIDGE-DR-Z-009", "RT 341"])
def test_only_the_drawing_number_allows_structured_extended_ids(code):
    from uk_data_mcp.assurance.inputs import check_order

    order = example("highways", "revised")["order"]
    check_order({**order, "drawing_id": code})
    with pytest.raises(ValueError):
        check_order({**order, "asset_id": code})
    with pytest.raises(ValueError):
        check_order({**order, "drawing_id": "=UNTRUSTED()"})


@pytest.mark.parametrize("bad", ["Revision History", "REVISION SCHEDULE", "ISSUE/REVISION"])
def test_revision_headers_are_not_values(bad):
    doc = _extract({"pages": [bad]}, "issued", "hash", "synthetic")
    assert doc["status"] == "partial"
    assert not any(field["value"] for field in doc["fields"].values())


@pytest.mark.parametrize("label", ["Rev. C03", "Revision C03", "REVISIONC03"])
def test_real_revision_next_to_title_survives(label):
    doc = _extract({"pages": ["Z-541 / " + label]}, "issued", "hash", "synthetic")
    assert doc["fields"]["revision"]["value"] == "C03"
    assert doc["fields"]["drawing_id"]["value"] == "Z-541"


def test_wrapped_code_must_include_prefix_and_keep_the_revision_separate():
    words = [
        Word("Drawing Number", 820, 900, 862, 906),
        Word("Rev", 947, 900, 959, 906),
        Word("Project", 820, 907, 840, 913),
        Word("RD228-", 820, 914, 849, 924),
        Word("X4-BV-000-DR-PL-987", 820, 925, 922, 935),
        Word("R02", 947, 914, 965, 924),
    ]
    hits = recognise(words, "layout")
    assert [v["value"] for v in hits] == ["RD228-X4-BV-000-DR-PL-987", "R02"]
    assert hits[0]["bbox"] == [820, 914, 922, 935]
    # The same continuation off the left edge of its column is unsafe.
    words[4] = Word("X4-BV-000-DR-PL-987", 839, 925, 942, 935)
    assert [v["value"] for v in recognise(words, "layout")] == ["R02"]


def test_spaced_hyphens_do_not_yield_an_interior_fragment():
    words = [
        Word("Drawing Number", 800, 900, 840, 905),
        Word("Rev", 945, 900, 959, 905),
        Word("ABC-12-", 800, 910, 832, 918),
        Word("004-DR-Q", 834, 910, 873, 918),
        Word("-", 875, 910, 878, 918),
        Word("870", 879, 910, 891, 918),
        Word("C2", 945, 910, 955, 918),
    ]
    hits = recognise(words, "layout")
    assert [v["value"] for v in hits] == ["ABC-12-004-DR-Q-870", "C2"]
    assert hits[0]["bbox"] == [800, 910, 891, 918]
    words.pop(5)
    assert [v["value"] for v in recognise(words, "layout")] == ["C2"]
