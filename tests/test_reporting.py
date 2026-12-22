"""Export tests use synthetic records, never invented field investigations."""

import copy
import csv
import io

import pytest
from study_examples import linked_report

from uk_data_mcp.reporting import export_csv, render_html, render_markdown, validate_report


@pytest.fixture
def report():
    return linked_report()


def test_html_retains_source_dates_units_quality_and_human_decisions(report):
    original = copy.deepcopy(report)
    output = render_html(report)
    for text in (
        "2026-10-28T12:00:00Z", "2001-01-01", "2020-01-01T09:00:00Z", "mAOD",
        "Unchecked", "needs_review", "Obtain original log", "in_progress",
        "Requested from archive", "Synthetic attribution", "Test scope", "abc123",
        "query-001", "not established by these data queries", "Unknown",
    ):
        assert text in output
    assert '<a href="#source-1">query-001</a>' in output
    assert "not confirmed site strata" in output
    assert "not site safety or suitability" in output
    assert "<script" not in output.lower()
    assert report == original


def test_html_escapes_untrusted_fields_and_rejects_executable_links(report):
    payload = '<img src=x onerror="alert(1)"><script>alert(1)</script>'
    report = linked_report(project=payload, unsafe=True)
    report["investigations"][0]["review"]["notes"] = payload
    output = render_html(report)
    assert "<img src=x" not in output
    assert "<script>" not in output
    assert "&lt;img" in output
    assert 'href="javascript:' not in output
    assert 'href="data:' not in output
    assert 'href="https://user:secret' not in output
    assert 'href="https://example.test/query?limit=1&amp;offset=0"' in output


def test_export_preserves_failed_query_and_does_not_invent_depth_or_parameters(report):
    report = linked_report(failed=True)
    output = render_html(report)
    assert "Connection failed" in output
    assert "network_error" in output
    assert "effective_stress_friction_angle_deg" not in output  # human-readable label
    assert "Effective stress friction angle (degrees)" in output
    rows = list(csv.DictReader(io.StringIO(export_csv(report))))
    assert rows[0]["depth_m"] == ""
    assert rows[0]["year"] == ""
    assert rows[0]["latitude"] == ""
    assert rows[0]["longitude"] == ""  # no complete coordinate pair


@pytest.mark.parametrize("payload", ["=1+1", "+SUM(A1)", "-1+2", "@SUM(A1)", "\t=1", "\r=1", "  =1"])
def test_csv_guards_formula_strings_and_quotes_embedded_newlines(report, payload):
    report = linked_report(reference=payload)
    report["investigations"][0]["review"]["notes"] = 'Line one, "quoted"\nLine two'
    rows = list(csv.DictReader(io.StringIO(export_csv(report))))
    assert rows[0]["reference"] == "'" + payload.strip()
    assert rows[0]["review_notes"] == 'Line one, "quoted"\nLine two'
    report["gaps"][0]["notes"] = payload
    assert list(csv.DictReader(io.StringIO(export_csv(report, "gaps"))))[0]["notes"] == "'" + payload


def test_markdown_retains_audit_data_and_escapes_markup(report):
    report = linked_report(project="[fake](javascript:alert(1)) <script>bad</script>",
                           raw_note="```\n<script>bad</script>")
    output = render_markdown(report)
    assert "\\[fake\\]" in output
    assert "&lt;script&gt;" in output
    assert "\\u0060\\u0060\\u0060" in output
    assert "2001-01-01" in output
    assert "source_sha256" not in output
    assert "response_sha256" in output
    assert "needs\\_review" in output


@pytest.mark.parametrize("change", [
    lambda report: report.update(kind="arbitrary_json"),
    lambda report: report.update(status={"bad": True}),
    lambda report: report.update(evidence=["not-an-object"]),
    lambda report: report["evidence"][0]["result"].update(source=[]),
    lambda report: report["investigations"][0].update(review="not-an-object"),
    lambda report: report["investigations"][0]["review"].update(status=[]),
    lambda report: report["gaps"][0].update(actions="not-an-array"),
    lambda report: report["groundwater"][0].update(readings=["not-an-object"]),
    lambda report: report["groundwater"][0].update(evidence_id={"bad": True}),
    lambda report: report["site"].update(latitude=float("nan")),
    lambda report: report["design_parameters"].pop("soil_stiffness_MPa"),
    lambda report: report["design_parameters"]["soil_stiffness_MPa"].update(value=20),
    lambda report: report["evidence"].append(copy.deepcopy(report["evidence"][0])),
])
def test_malformed_or_design_altering_reports_raise_clear_value_errors(report, change):
    change(report)
    with pytest.raises(ValueError):
        validate_report(report)


def test_optional_null_fields_render_as_unknown_and_invalid_csv_kind_is_clear(report):
    report["investigations"][0]["review"] = None
    assert "Unknown" in render_html(report)
    with pytest.raises(ValueError, match="kind"):
        export_csv(report, "anything")
    report["groundwater"][0]["measure"] = None
    report["evidence"][0]["result"]["source"] = None
    with pytest.raises(ValueError):
        render_html(report)


def test_oversized_import_is_rejected(report):
    report["project"]["works_description"] = "x" * 10_000_000
    with pytest.raises(ValueError, match="10 MB"):
        validate_report(report)
