"""Regression and negative cases for fictional handbacks. No live network or client data."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from mcp import Client
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from starlette.testclient import TestClient

from uk_data_mcp.assurance.drawing import (
    MAX_FIELDS,
    MAX_PDF,
    _extract,
    extract_documents,
    measurement,
    mm,
)
from uk_data_mcp.assurance.examples import PACKS, example
from uk_data_mcp.assurance.exports import export
from uk_data_mcp.assurance.inputs import check_order, parse_register
from uk_data_mcp.assurance.review import review
from uk_data_mcp.assurance.tools import run
from uk_data_mcp.civil_coverage import civil_coverage
from uk_data_mcp.civil_server import NAMES, create_server, invoke
from uk_data_mcp.webapp import create_app


def make_pdf(*pages, password=None):
    """Independent PDF creator, including labels in separate PDF text objects."""
    doc = PdfWriter()
    font = DictionaryObject()
    for k, v in (("Type", "Font"), ("Subtype", "Type1"), ("BaseFont", "Helvetica")):
        font[NameObject("/" + k)] = NameObject("/" + v)
    fonts = DictionaryObject({NameObject("/F1"): doc._add_object(font)})
    for text in pages:
        page = doc.add_blank_page(width=580, height=840)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
        if text:
            stream = DecodedStreamObject()
            content = "BT /F1 11 Tf 40 770 Td 16 TL "
            for line in text.splitlines():
                content += "<" + line.encode("ascii").hex() + "> Tj T* "
            stream.set_data((content + "ET").encode("ascii"))
            page[NameObject("/Contents")] = doc._add_object(stream)
    if password:
        doc.encrypt(password)
    b = io.BytesIO()
    doc.write(b)
    return base64.b64encode(b.getvalue()).decode("ascii")


def facts(text):
    return _extract({"pages": [text]}, "test", "abc", "synthetic")


def custom(pack, **options):
    """Straightforward return, all fields as text, independent from the packaged drawings."""
    lines = {
        "Drawing number": "D-21",
        "Asset ID": "P-17",
        "Work order": "WO-41",
        "Document type": "Contractor return",
        "Revision": "C",
        "Submission ID": "HB-02",
        "Record date": "2026-09-16",
        "Measurement basis": "Outer faces A to B",
        "Overall width": "220 cm",
        "Survey ref": "SV-08",
    }
    lines.update(options)
    pack["documents"]["returned"] = make_pdf(
        "\n".join(f"{label}: {v}" for label, v in lines.items() if v is not None)
    )
    return pack


def codes(report):
    return {q["code"] for q in report["queries"]}


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1,200.006 m", "1200006"),
        ("2.200 m", "2200"),
        ("220CM", "2200"),
        ("2200 mm", "2200"),
        ("1.412 km", "1412000"),
        ("0.000001 mm", "0.000001"),
        (" 2500mm ", "2500"),
    ],
)
def test_exact_units(raw, expected):
    assert mm(measurement(raw, "width")) == expected


@pytest.mark.parametrize(
    "raw",
    [
        0,
        True,
        "-2 m",
        "1.2",
        "NaN mm",
        "12,34 m",
        "4 x 5 m",
        "2.1 m +/- 1",
        "7000 ft",
        "3 in",
        "0 mm",
        "1.1e4 mm",
        "1" + "0" * 35 + " m",
        "0.0000009 m",
    ],
)
def test_never_infer_missing_or_conflicting_units(raw):
    with pytest.raises(ValueError):
        measurement(raw, "width")


def test_compact_and_split_labels_and_notes():
    result = facts(
        "D-21 / REV C / SHEET 1\nAsset ID: P-17   |   Drawing No.: D-21\n"
        "Revision identifies the drawing used\nSigned status is a declaration\n"
        "Width\n2,200 mm\nLength: 3 m; Height: 160 CM\n"
        "P-17  /  PLAN VIEW / NTS\n2,400 mm\nRev. C\n"
        "Asset tag recorded on the form\nDrawn by a human\n"
    )
    fields = result["fields"]
    assert fields["revision"]["value"] == "C"
    assert fields["asset_id"]["value"] == "P-17"
    assert fields["drawing_id"]["value"] == "D-21"
    assert fields["width"]["value"] == "2200"
    assert fields["length"]["value"] == "3000"
    assert fields["height"]["value"] == "1600"
    assert "signed" not in fields
    assert [x["raw"] for x in result["callouts"]][-2:] == ["P-17", "2,400 mm"]


def test_blank_label_is_not_filled_from_an_adjacent_heading():
    r = facts("Asset ID:\nRevision\nC\nLength: 1 m|Width: 150 mm\nLength:")
    fields = r["fields"]
    assert fields["asset_id"]["value"] is None
    assert fields["revision"]["value"] == "C"
    assert fields["length"]["state"] == "invalid"
    assert fields["width"]["value"] == "150"


def test_two_pages_ambiguity_never_chooses_first_or_latest():
    data = make_pdf(
        "Asset ID: AB-09\nRevision: 02\nLength: 1000 mm",
        "Length: 1 m\nRevision: 10\nAsset ID: AB-90\nHeight: 2.2",
    )
    r = run("extract_asset_drawing", {"pdf_base64": data})
    f = r["fields"]
    assert r["status"] == "partial" and r["page_count"] == 2
    assert r["sha256"] == hashlib.sha256(base64.b64decode(data)).hexdigest()
    for k in ("revision", "asset_id"):
        assert f[k]["state"] == "ambiguous" and f[k]["value"] is None
        assert [x["page"] for x in f[k]["occurrences"]] == [1, 2]
    assert f["length"]["value"] == "1000" and f["length"]["unit"] == "mm"
    assert f["height"]["state"] == "invalid" and f["height"]["value"] is None
    assert "pdf_base64" not in json.dumps(r)


def test_no_unsupported_pdf_is_a_verified_zero():
    inputs = {
        "empty": make_pdf(""),
        "some": make_pdf("Asset ID: P-17", ""),
        "damaged": base64.b64encode(b"%PDF-1.7\ninvalid").decode(),
        "nonpdf": base64.b64encode(b"text").decode(),
        "many": make_pdf(*(["x"] * 13)),
        "locked": make_pdf("Asset ID: P-17", password="training"),
    }
    docs = extract_documents(inputs)
    assert all(d["status"] == "partial" and d["problems"] for d in docs.values())
    assert docs["some"]["problems"] == [{"problem": "no_text", "page": 2}]
    assert docs["many"]["problems"][0]["problem"] == "page_limit_or_empty"
    assert docs["locked"]["problems"][0]["problem"] == "encrypted_pdf"


def test_size_and_lifetime_budgets(monkeypatch):
    with pytest.raises(ValueError, match="3 MiB"):
        extract_documents({"issued": "A" * (4 * MAX_PDF // 3 + 1)})
    large = "A" * (4 * MAX_PDF // 3)
    with pytest.raises(ValueError, match="9 MiB"):
        extract_documents(dict.fromkeys(["issued", "returned", "survey", "inspection"], large))
    r = facts("Revision: B\n" * (MAX_FIELDS + 1))
    assert r["status"] == "partial" and r["problems"][0]["problem"] == "too_many_labels"

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("worker", 25)

    monkeypatch.setattr(subprocess, "run", timeout)
    for _ in range(3):
        with pytest.raises(ValueError, match="stopped"):
            extract_documents({"issued": "QQ=="})


@pytest.mark.parametrize(
    "key,value",
    [
        ("required_evidence", []),
        ("measurements", []),
        ("measurements", ["chainage_start"]),
        ("required_evidence", ["test", "inspection"]),
        ("required_evidence", ["survey", "survey"]),
        ("asset_id", "TBC"),
        ("work_order", "=WO-41"),
        ("issued_date", "2026-02-30"),
        ("issued_date", "2027-01-01"),
        ("basis", "  "),
        ("issuedd_revision", "C"),
        (
            "approved_change",
            {"reference": "C1", "approved_date": "2026-09-10", "values": {"length": "3 m"}},
        ),
        (
            "approved_change",
            {"reference": "C1", "approved_date": "2026-09-30", "values": {"width": "3 m"}},
        ),
        (
            "approved_change",
            {"reference": "C1", "approved_date": "2026-09-10", "values": {"width": "3"}},
        ),
    ],
)
def test_invalid_contract(key, value):
    o = example("substation")["order"]
    o[key] = value
    with pytest.raises(ValueError):
        check_order(o)


@pytest.mark.parametrize(
    "bad",
    [
        "asset_id,width\nP-17,2000 mm",
        "asset_id,record_ref,record_date,basis,basis\nP-17,a,2026-09-01,b,c",
        "asset_id,record_ref,record_date,basis,width\nP-17,ar,2026-09-01,basis,2,000 mm",
        'asset_id,record_ref,record_date,basis,width\nP-17,ar,2026-09-01,basis,"130 mm',
    ],
)
def test_bad_csv(bad):
    with pytest.raises(ValueError):
        parse_register(bad, example("substation")["order"])


@pytest.mark.parametrize(
    "op,problem",
    [
        (lambda s: s.replace("P-17", "P-170"), "asset_not_found"),
        (lambda s: s.replace("P-71", "P-17"), "duplicate_asset"),
        (lambda s: s.replace("2026-09-01", "2026-09-22"), "register_after_return"),
        (lambda s: s.replace("2026-09-01", "2026-09-10"), "register_postdates_issue"),
        (lambda s: s.replace("Outer faces", "Other faces"), "basis_mismatch"),
    ],
)
def test_register_lookup_is_exact_and_unique(op, problem):
    p = example("substation", "revised")
    p["register_csv"] = op(p["register_csv"])
    r = review(**p)
    assert problem in r["register"]["problems"]
    assert "register_unresolved" in codes(r) and "register_conflict" not in codes(r)
    assert r["comparisons"][0]["proposed_edit"] is None


@pytest.mark.parametrize(
    "mutations,code",
    [
        ({"Asset ID": "P-71"}, "document_mismatch"),
        ({"Measurement basis": "Top edge"}, "document_mismatch"),
        ({"Document type": "As-built"}, "document_mismatch"),
        ({"Work order": "WO-42"}, "document_mismatch"),
        ({"Drawing number": "D-22"}, "document_mismatch"),
        ({"Revision": "B"}, "revision_mismatch"),
        ({"Survey ref": "SV-80"}, "survey_link"),
        ({"Record date": "2025-01-01"}, "document_mismatch"),
        ({"Overall width": "2,200"}, "measurement_unresolved"),
        ({"Overall width": "220 cm\nWidth: 2201 mm"}, "measurement_unresolved"),
        ({"Change ref": "UNAPPROVED"}, "change_reference"),
        ({"Overall width": "2.200001 m"}, "return_difference"),
        ({"Overall width": None}, "measurement_unresolved"),
    ],
)
def test_conflicts_do_not_create_an_owner_edit(mutations, code):
    pack = custom(example("substation", "revised"), **mutations)
    r = review(**pack)
    assert code in codes(r)
    assert r["comparisons"][0]["proposed_edit"] is None
    if code == "document_mismatch":
        assert r["comparisons"][0]["delta_mm"] is None
        assert r["comparisons"][0]["result"] == "not_comparable"


def test_signing_is_a_text_flag_only():
    pack = example("highways", "revised")
    pack["documents"]["test_certificate"] = make_pdf(
        "Document type: Test certificate\nWork order: WO-82\nAsset ID: EW-04\n"
        "Record date: 2026-10-12\nCertificate ID: TC-44\nSigned: No"
    )
    r = review(**pack)
    assert r["decision"] == "resolve_queries"
    assert r["checks"][-1]["status"] == "needs_review" and "signed" in r["checks"][-1]["reasons"][0]
    assert r["technical_acceptance"] is None


def test_no_change_can_be_invented_by_return():
    p = example("highways", "revised")
    del p["order"]["approved_change"]
    r = review(**p)
    assert {"change_reference", "return_difference", "survey_conflict"} <= codes(r)
    assert r["comparisons"][1]["display"]["delta"] == "12 m"
    p["documents"]["inspection"] = p["documents"]["survey"]
    result = review(**p)
    assert all(x["status"] == "needs_review" for x in result["checks"][:2])


def test_chainage_order_and_change_timing():
    p = example("highways", "revised")
    p["order"]["approved_change"]["approved_date"] = "2026-10-16"
    r = review(**p)
    assert "survey_before_change" in codes(r)
    assert r["comparisons"][1]["proposed_edit"] is None
    p["order"]["approved_change"]["values"]["chainage_end"] = "200 m"
    r = review(**p)
    assert "invalid_target_extent" in codes(r)
    assert not any(x["delta_mm"] for x in r["comparisons"])


def test_document_inputs_are_data_only_and_html_escaped():
    p = custom(example("substation", "revised"), **{"Measurement basis": "<script>bad()</script>"})
    r = review(**p)
    assert r["status"] == "partial"
    html = export(r, "report").decode()
    assert "<script" not in html and "&lt;script&gt;bad()" in html
    assert "default-src &#39;none&#39;" in html
    assert p["documents"]["returned"] not in html
    assert export(r, "queries").startswith(b"\xef\xbb\xbf")


@pytest.mark.parametrize(
    "name,args",
    [
        ("asset_assurance", {"path": "x"}),
        ("asset_assurance", {"case": "substation", "stage": "previous"}),
        ("asset_assurance", {"case": "highways", "documents": {}}),
        ("asset_assurance", {"case": "../data"}),
        ("asset_assurance", {"order": []}),
        ("extract_asset_drawing", {"pdf_base64": "https://example.org/a.pdf"}),
        ("extract_asset_drawing", {"case": "substation", "document": "../issued"}),
        ("extract_asset_drawing", {"case": "substation", "document": "survey"}),
        ("extract_asset_drawing", {"case": "highways", "pdf_base64": "QQ=="}),
    ],
)
def test_no_paths_urls_or_mixed_inputs(name, args):
    r = run(name, args)
    assert r["status"] == "error" and "documents" not in r


@pytest.mark.parametrize(
    "question,tool,case",
    [
        ("as-built drawing", "asset_assurance", "substation"),
        ("extract revision from an as built drawing", "extract_asset_drawing", "substation"),
        ("contractor maintenance handover", "asset_assurance", "substation"),
        ("National Highways asset register", "asset_assurance", "highways"),
    ],
)
def test_discovery(question, tool, case):
    answer = civil_coverage(question)
    assert answer["count"] == 1
    assert answer["data"][0]["access"] == "local"
    assert answer["data"][0]["next_call"] == {
        "tool": tool,
        "arguments": {"case": case, "stage": "first"},
    }


EXPECTED = {
    ("substation", "first"): (
        0,
        "-200",
        [
            "evidence_mismatch",
            "missing_evidence",
            "revision_mismatch",
            "register_conflict",
            "return_difference",
        ],
    ),
    ("substation", "revised"): (2, "0", ["register_conflict"]),
    ("highways", "first"): (
        2,
        "3000",
        ["missing_evidence", "change_reference", "return_difference", "survey_conflict"],
    ),
    ("highways", "revised"): (3, "0", []),
}


def check_outcome(r, case, stage):
    present, diff, findings = EXPECTED[case, stage]
    assert [q["code"] for q in r["queries"]] == findings
    assert all(q["query"] and q["sources"] and q["reviewer"] for q in r["queries"])
    assert r["decision"] == ("resolve_queries" if findings else "owner_review")
    assert r["register_updated"] is False and r["technical_acceptance"] is None
    assert r["status"] == ("partial" if findings else "ok")
    assert r["summary"]["open_queries"] == len(findings)
    assert r["summary"]["required_present"] == present
    assert r["summary"]["required_records"] == (2 if case == "substation" else 3)
    row = r["comparisons"][-1]
    assert row["delta_mm"] == diff
    assert row["target_mm"] == ("2200" if case == "substation" else "1412000")
    if stage == "first":
        assert all(c["proposed_edit"] is None for c in r["comparisons"])
    else:
        proposal = row["proposed_edit"]
        assert proposal["state"] == "owner_review_only"
        assert proposal["proposed"] == ("2,200 mm" if case == "substation" else "1,412 m")
    assert r["example"]["fictional"]


@pytest.mark.asyncio
async def test_tools_available_without_a_network_or_model():
    async with Client(create_server()) as client:
        tools = await client.list_tools()
        actual = {t.name: t for t in getattr(tools, "tools", tools)}
        assert set(actual) == set(NAMES)
        for name in ("asset_assurance", "extract_asset_drawing"):
            hints = actual[name].annotations
            assert hints.read_only_hint and not hints.open_world_hint and not hints.destructive_hint
        for case, stage in PACKS:
            args = dict(case=case, stage=stage)
            response = await client.call_tool("asset_assurance", args)
            assert not response.is_error
            result = response.structured_content
            check_outcome(result, case, stage)
            assert result == await invoke(None, "asset_assurance", args)
            document = await client.call_tool("extract_asset_drawing", args)
            assert not document.is_error
            drawing = document.structured_content
            assert drawing["fields"] == result["documents"]["returned"]["fields"]
            assert drawing["fields"]["revision"]["value"] == result["summary"]["return_revision"]
            assert drawing["fields"]["asset_id"]["occurrences"][0]["page"] == 1
        bad = await client.call_tool("asset_assurance", {"register_csv": "do not echo this"})
        assert bad.is_error and "do not echo" not in str(bad.structured_content)


@pytest.fixture
def web_client():
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        yield client


def test_workspace_is_local_and_validates_inputs(web_client):
    for route in ("/assurance", "/assurance.js", "/assurance.css"):
        answer = web_client.get(route)
        assert (
            answer.status_code == 200
            and "default-src 'self'" in answer.headers["content-security-policy"]
        )
        assert "no-store" in answer.headers["cache-control"]
    assert "/assurance" in web_client.get("/").text
    assert web_client.get("/api/assurance/examples/other/revised").status_code == 404
    url = "/api/assurance/review"
    for data in (
        {"case": "no"},
        {"order": '{"a":1,"a":2}'},
        {"documents": {}},
        {"case": "highways", "order": {}},
        {"case": "substation", "path": "file:///input"},
    ):
        reply = web_client.post(url, json=data)
        assert reply.status_code == 400 and reply.json()["error"]
    assert web_client.post(url, content="{}").status_code == 400
    assert (
        web_client.post(url, json={}, headers={"Origin": "https://invalid.example"}).status_code
        == 403
    )
    assert web_client.post(url, json={}, headers={"Host": "invalid.example"}).status_code == 400
    assert (
        web_client.post("/api/assurance/report", json={"status": "ok", "queries": []}).status_code
        == 400
    )
    assert web_client.post("/api/assurance/save", json={}).status_code == 400


def unpack(content):
    with ZipFile(io.BytesIO(content)) as bundle:
        return {
            "order": bundle.read("order.json").decode(),
            "register_csv": bundle.read("register.csv").decode(),
            "documents": {
                name[:-4]: base64.b64encode(bundle.read(name)).decode("ascii")
                for name in bundle.namelist()
                if name.endswith(".pdf")
            },
        }


@pytest.mark.parametrize("case,stage", list(PACKS))
def test_example_download_and_private_round_trip(web_client, case, stage):
    args = dict(case=case, stage=stage)
    reply = web_client.post("/api/assurance/review", json=args)
    assert reply.status_code == 200
    result = reply.json()
    check_outcome(result, case, stage)
    archive = web_client.get(f"/api/assurance/examples/{case}/{stage}")
    assert archive.status_code == 200
    params = unpack(archive.content)
    result2 = web_client.post("/api/assurance/review", json=params).json()
    for k in (
        "order_sha256",
        "register",
        "documents",
        "queries",
        "checks",
        "summary",
        "comparisons",
    ):
        assert result[k] == result2[k]
    assert "example" not in result2
    pdf = params["documents"]["returned"]
    drawing = web_client.post("/api/assurance/extract", json={"pdf_base64": pdf}).json()
    assert drawing["kind"] == "asset_drawing_extraction"
    assert drawing["sha256"] == hashlib.sha256(base64.b64decode(pdf)).hexdigest()
    assert drawing["fields"] == result["documents"]["returned"]["fields"]
    for kind in ("evidence", "queries", "report"):
        export_file = web_client.post(f"/api/assurance/{kind}", json=args)
        assert export_file.status_code == 200
        assert "attachment" in export_file.headers["content-disposition"]
        assert "no-store" in export_file.headers["cache-control"]
        assert export_file.content == export(result, kind)
        assert pdf not in export_file.text
        if kind == "evidence":
            assert export_file.json() == result
        elif kind == "queries":
            reader = csv.DictReader(io.StringIO(export_file.content.decode("utf-8-sig")))
            assert "draft_query" in reader.fieldnames
            assert [row["code"] for row in reader] == EXPECTED[case, stage][-1]
        else:
            assert result["summary"]["submission"] in export_file.text
            assert drawing["sha256"] in export_file.text
            if case == "substation":
                assert "Work order issued 2026-09-08" in export_file.text
                assert "Drawing D-21 dated 2026-08-17" in export_file.text


def cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "uk_data_mcp.civil_server", *args],
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_local_cli_no_overwrite(tmp_path: Path):
    folder = tmp_path / "output"
    args = ["assure", "--case", "highways", "--stage", "revised", "--out", folder]
    result = cli(*args)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["summary"]["open_queries"] == 0
    assert {p.name for p in folder.iterdir()} == {
        "assurance-report.html",
        "assurance-evidence.json",
        "technical-queries.csv",
    }
    evidence = folder / "assurance-evidence.json"
    check_outcome(json.loads(evidence.read_bytes()), "highways", "revised")
    evidence.write_text("sentinel")
    retry = cli(*args)
    assert (
        retry.returncode != 0 and "unchanged" in retry.stderr and evidence.read_text() == "sentinel"
    )


def test_cli_private_input_and_json_file(tmp_path: Path):
    p = example("substation", "revised")
    args = ["assure"]
    for role, data in p["documents"].items():
        pdf = tmp_path / (role + ".pdf")
        pdf.write_bytes(base64.b64decode(data))
        args.extend(["--" + role.replace("_", "-"), pdf])
    work = tmp_path / "order.json"
    work.write_text(json.dumps(p["order"]), encoding="utf-8")
    register = tmp_path / "register.csv"
    register.write_text(p["register_csv"], encoding="utf-8-sig")
    result = cli(*args, "--order", work, "--register", register)
    assert result.returncode == 0, result.stderr
    reply = json.loads(result.stdout)
    assert "example" not in reply
    assert codes(reply) == {"register_conflict"}
    payload = tmp_path / "args.json"
    payload.write_text(json.dumps(p) + " " * 33000, encoding="utf-8")
    second = cli("call", "asset_assurance", "--json-file", payload)
    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout)["queries"] == reply["queries"]
    assert cli("call", "list_sources", "--json-file", payload).returncode == 2
