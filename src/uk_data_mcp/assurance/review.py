"""Reconcile an owner baseline, a return and supporting records without accepting the work."""

from __future__ import annotations

from decimal import Decimal

from .drawing import REVIEW_NOTE, extract_documents, measurement, mm
from .inputs import EVIDENCE, SCHEMA, check_order, fingerprint, parse_register

TYPES = {
    "issued": "as-built",
    "returned": "contractor return",
    "inspection": "inspection",
    "survey": "survey",
    "test_certificate": "test certificate",
    "photo_record": "photo record",
}

CONTROL = "Document control"
OWNER = "Owner records team"
CONTRACTOR = "Contractor"
ENGINEER = "Responsible engineer"


def field(doc, key):
    return doc.get("fields", {}).get(key, {}).get("value")


def _reference(doc, key=None):
    entries = doc.get("fields", {}).get(key, {}).get("occurrences", [])
    pages = sorted({h["page"] for h in entries})
    return doc["source"] + (" p." + ",".join(map(str, pages)) if pages else "")


def _span(values):
    if all(values.get(k) is not None for k in ("chainage_start", "chainage_end")):
        return mm(Decimal(values["chainage_end"]) - Decimal(values["chainage_start"]))
    return None


def display(value, key):
    if value is None:
        return "unknown"
    if key.startswith("chainage_"):
        return f"{Decimal(mm(Decimal(value) / 1000)):,f} m"
    return f"{Decimal(value):,f} mm"


def _name(key):
    return key.replace("_", " ")


def review(order, register_csv, documents):
    """Accept only caller-supplied inputs. All derived checks are rebuilt on each call."""
    check_order(order)
    if not isinstance(documents, dict) or not {"issued", "returned"} <= documents.keys():
        raise ValueError("Provide issued and returned documents. Evidence may be left missing.")
    if set(documents) - TYPES.keys():
        raise ValueError(
            "Use issued, returned, inspection, survey, test_certificate or photo_record."
        )
    register = parse_register(register_csv, order)
    sources = extract_documents(documents)
    # A spatial or OCR reading still needs a human, even in an optional attachment.
    title_review = any(
        p["problem"]
        in {"verify_title_block", "verify_image_text", "title_area_unreadable", "pdf_raster_limit"}
        or p["problem"].startswith(("ocr_", "check_"))
        for doc in sources.values()
        for p in doc["problems"]
    )
    asset = order["asset_id"]
    scope = order["measurements"]
    required = order["required_evidence"]
    change = order.get("approved_change")
    findings = []
    checklist = []
    usable = {}
    observed = {}

    def flag(code, who, detail, request, refs, key=None, *, priority="hold"):
        findings.append(
            {
                "id": f"Q{len(findings) + 1:02d}",
                "code": code,
                "priority": priority,
                "reviewer": who,
                "field": key,
                "detail": detail,
                "sources": refs,
                "query": f"{order['work_order']} / {asset} — {request}",
            }
        )

    reg_ref = f"register row {register['row']}" if register["row"] else "register"
    if register["problems"]:
        flag(
            "register_unresolved",
            OWNER,
            "Register. " + ", ".join(map(_name, register["problems"])) + ".",
            "Confirm a unique register row, reference, date and common measurement basis.",
            [reg_ref, "work order"],
        )

    for role in ("issued", "returned", *EVIDENCE):
        doc = sources.get(role)
        if not doc:
            if role in required:
                checklist.append(
                    {
                        "role": role,
                        "required": True,
                        "status": "missing",
                        "reasons": ["not supplied"],
                        "reference": None,
                    }
                )
                flag(
                    "missing_evidence",
                    CONTRACTOR,
                    f"No {_name(role)} supplied.",
                    f"Provide the dated {_name(role)} for this work order and asset.",
                    ["work order", role],
                    role,
                )
            continue
        failures = []
        for key, item in doc["fields"].items():
            if item["state"] != "candidate" and key not in scope:
                failures.append(f"{_name(key)} is {item['state']}")
        if doc["problems"]:
            failures.extend(
                _name(p["problem"]) + (f" on p.{p['page']}" if p["page"] else "")
                for p in doc["problems"]
            )
        expected = {"asset_id": asset, "document_type": TYPES[role]}
        if role != "issued":
            expected["work_order"] = order["work_order"]
        if role in {"issued", "returned"}:
            expected["drawing_id"] = order["drawing_id"]
        if role == "issued":
            expected["revision"] = order["issued_revision"]
        if role == "returned" and not field(doc, "submission_id"):
            failures.append("missing or ambiguous submission ID")
        if role in EVIDENCE and not field(doc, "reference"):
            failures.append("missing or ambiguous reference")
        if role in {"inspection", "test_certificate"}:
            expected["signed"] = "yes"
        if role in {"issued", "returned", "survey"}:
            expected["basis"] = order["basis"].casefold()
        for key, target in expected.items():
            got = field(doc, key)
            if got != target:
                failures.append(f"{_name(key)} expected {target}, found {got or 'unknown'}")
        dt = field(doc, "record_date")
        if not dt:
            failures.append("missing or ambiguous date")
        elif role == "issued" and dt > order["issued_date"]:
            failures.append("drawing postdates work order issue")
        elif role == "returned" and dt != order["return_date"]:
            failures.append("return date differs from work order record")
        elif role in EVIDENCE and not order["issued_date"] <= dt <= order["return_date"]:
            failures.append("date outside the work order period")
        if any(other != role and src["sha256"] == doc["sha256"] for other, src in sources.items()):
            failures.append("identical file supplied for multiple roles")
        if role in {"issued", "returned", "survey"}:
            values = {key: field(doc, key) for key in scope}
            if "chainage_start" in scope and any(
                values[k] is None for k in ("chainage_start", "chainage_end")
            ):
                failures.append("start and end chainage are required together")
            observed[role] = values
            length = _span(values)
            if length is not None and Decimal(length) <= 0:
                failures.append("end chainage must exceed start")
            if role == "survey" and any(v is None for v in values.values()):
                failures.append("missing or ambiguous survey measurements")
        usable[role] = not failures
        if failures:
            request = (
                f"Resolve the {_name(role)} exceptions and provide a legible, attributable record."
            )
            codes = {p["problem"] for p in doc["problems"]}
            if "check_record_basis" in codes:
                request += " Confirm the basis of the as-built information and identify any independent survey and its coverage."
            if codes & {
                "check_issue_conflict",
                "check_construction_history",
                "check_mixed_title",
                "check_watermark",
                "check_draft_text",
            }:
                request += " Reconcile the title and issue markings with the authorised issue history and confirm which features were recorded."
            flag(
                "document_mismatch" if role not in EVIDENCE else "evidence_mismatch",
                CONTROL if role == "issued" else CONTRACTOR,
                f"{_name(role).capitalize()} — " + ". ".join(failures) + ".",
                request,
                list(dict.fromkeys([_reference(doc, k) for k in (*expected, "record_date")])),
                role,
            )
        if role in EVIDENCE:
            checklist.append(
                {
                    "role": role,
                    "required": role in required,
                    "status": "needs_review" if failures else "present",
                    "reasons": failures,
                    "reference": field(doc, "reference"),
                }
            )

    issued, returned = sources["issued"], sources["returned"]
    rev = field(returned, "revision")
    revision_ok = rev == order["issued_revision"]
    if not revision_ok:
        flag(
            "revision_mismatch",
            CONTROL,
            f"Return cites {rev or 'no unique revision'}. The owner lists {order['issued_revision']}.",
            "Check the issue log and receipt. Confirm which drawing the contractor used and reissue the mark-up if needed.",
            ["work order", _reference(issued, "revision"), _reference(returned, "revision")],
            "revision",
        )
    change_ref = field(returned, "change_ref")
    change_matches = (change and change_ref == change["reference"]) or (
        not change and "change_ref" not in returned["fields"]
    )
    if not change_matches:
        flag(
            "change_reference",
            ENGINEER,
            f"Owner change {change['reference'] if change else 'none supplied'}. "
            f"Return reference {change_ref or 'missing or unclear'}.",
            "Check the signed change record, approved dimensions and applicable drawing revision.",
            ["work order", _reference(returned, "change_ref")],
            "change_ref",
        )
    invalid_link = "source_ref" in returned["fields"] and (
        not field(returned, "source_ref")
        or not usable.get("survey")
        or field(sources["survey"], "reference") != field(returned, "source_ref")
    )
    if invalid_link:
        flag(
            "survey_link",
            CONTRACTOR,
            "The cited survey could not be linked to a valid attachment.",
            "Supply the referenced survey and check its ID against the return.",
            [_reference(returned, "source_ref"), "survey"],
            "source_ref",
        )

    register_values = {k: v["mm"] for k, v in register["values"].items()}
    register_length = _span(register_values)
    if register_length is not None and Decimal(register_length) <= 0:
        register["problems"].append("reversed_extent")
        flag(
            "reversed_extent",
            OWNER,
            "Register end chainage does not exceed the start.",
            "Check chainage direction and the register limits.",
            [reg_ref],
        )
    approved = {k: mm(measurement(v, k)) for k, v in (change or {}).get("values", {}).items()}
    targets = {k: approved.get(k, observed["issued"][k]) for k in scope}
    target_length = _span(targets)
    invalid_change = target_length is not None and Decimal(target_length) <= 0
    if invalid_change:
        flag(
            "invalid_target_extent",
            ENGINEER,
            "The combined target has no positive length.",
            "Verify the approved start and end chainages against the baseline.",
            ["work order", "issued"],
        )
    comparisons = []
    for key in scope:
        reg = register_values.get(key)
        base = observed["issued"][key]
        ret = observed["returned"][key]
        target = targets[key]
        survey = observed.get("survey", {}).get(key)
        refs = [reg_ref, _reference(issued, key), _reference(returned, key)]
        if "survey" in sources:
            refs.append(_reference(sources["survey"], key))
        if key in approved:
            refs.append("owner change " + change["reference"])
        label = _name(key)
        if reg is None and not register["problems"]:
            flag(
                "register_measurement",
                OWNER,
                f"No usable register {label}.",
                f"Check the register {label} and units.",
                [reg_ref],
                key,
            )
        for role, value in (("issued", base), ("returned", ret)):
            if value is None:
                state = sources[role]["fields"].get(key, {}).get("state", "missing")
                flag(
                    "measurement_unresolved",
                    CONTROL if role == "issued" else CONTRACTOR,
                    f"{_name(role).capitalize()} {label} is {state}.",
                    f"Confirm the {label}, unit and page on the {_name(role)} drawing.",
                    [_reference(sources[role], key)],
                    key,
                )
        baseline_ok = usable["issued"] and base is not None
        register_ok = not register["problems"] and reg is not None
        if register_ok and baseline_ok and reg != base:
            flag(
                "register_conflict",
                OWNER,
                f"Register {label} {display(reg, key)} differs from issued {display(base, key)}.",
                f"Trace the register {label} to its source. Check issue history and independent measurements before proposing a correction.",
                refs,
                key,
            )
        # A superseded revision can still expose a numerical difference. Never mark it as a match.
        comparable = baseline_ok and usable["returned"] and ret is not None and not invalid_change
        delta = mm(Decimal(ret) - Decimal(target)) if comparable else None
        if comparable and ret != target:
            flag(
                "return_difference",
                CONTRACTOR,
                f"Returned {label} {display(ret, key)} differs from expected {display(target, key)}.",
                f"Explain the {label} difference. Provide a dated measurement and the applicable change record or correct the mark-up.",
                refs,
                key,
            )
        survey_ok = usable.get("survey", False)
        if survey_ok and (
            (usable["returned"] and ret is not None and ret != survey)
            or (baseline_ok and target != survey and not invalid_change)
        ):
            flag(
                "survey_conflict",
                ENGINEER,
                f"Survey {label} {display(survey, key)} conflicts with the return or target.",
                f"Reconcile the measured {label} with the mark-up, agreed scope and survey method.",
                refs,
                key,
            )
        if (
            key in approved
            and survey_ok
            and field(sources["survey"], "record_date") < change["approved_date"]
        ):
            flag(
                "survey_before_change",
                ENGINEER,
                f"Survey predates the change affecting {label}.",
                "Confirm that the survey covers the approved work.",
                refs,
                key,
            )
        if not comparable:
            outcome = "not_comparable"
        elif ret != target:
            outcome = "difference"
        elif not revision_ok or (key in approved and not change_matches):
            outcome = "unverified_basis"
        elif key in approved:
            outcome = "matches_change"
        else:
            outcome = "matches_drawing"
        proposal = None
        if (
            register_ok
            and comparable
            and not title_review
            and target != reg
            and ret == target == survey
            and survey_ok
            and revision_ok
            and change_matches
            and not invalid_change
            and (
                key not in approved
                or field(sources["survey"], "record_date") >= change["approved_date"]
            )
        ):
            proposal = {
                "before": display(reg, key),
                "proposed": display(target, key),
                "reason": "approved_change" if key in approved else "baseline_correction",
                "state": "owner_review_only",
            }
        comparisons.append(
            {
                "field": key,
                "register_mm": reg,
                "issued_mm": base,
                "target_mm": target,
                "proposed_edit": proposal,
                "returned_mm": ret,
                "survey_mm": survey,
                "delta_mm": delta,
                "result": outcome,
                "sources": refs,
                "baseline_comparable": bool(register_ok and baseline_ok),
                "survey_comparable": survey_ok,
                "display": {
                    k: display(v, key)
                    for k, v in (
                        ("register", reg),
                        ("issued", base),
                        ("target", target),
                        ("returned", ret),
                        ("survey", survey),
                        ("delta", delta),
                    )
                },
            }
        )

    # Never suggest an edit while any other evidence or document check is open.
    if invalid_link or any(q["code"] != "register_conflict" for q in findings):
        for row in comparisons:
            row["proposed_edit"] = None
    return {
        "kind": "infrastructure_asset_assurance",
        "schema_version": SCHEMA,
        "status": "partial" if findings else "ok",
        "decision": "resolve_queries" if findings else "owner_review",
        "technical_acceptance": None,
        "register_updated": False,
        "order": order,
        "order_sha256": fingerprint(order),
        "register": register,
        "documents": sources,
        "checks": checklist,
        "comparisons": comparisons,
        "queries": findings,
        "summary": {
            "open_queries": len(findings),
            "required_records": len(required),
            "required_present": sum(x["required"] and x["status"] == "present" for x in checklist),
            "submission": field(returned, "submission_id"),
            "return_revision": rev,
        },
        "limitations": [
            REVIEW_NOTE,
            "Verify the authenticity of the records, engineering tolerances and work quality separately.",
            "Check changes, dates, surveys and signatures. Count a survey and a return citing it as one observation.",
            "Only an authorised reviewer can accept the work or update the register.",
        ],
        "provenance": "Caller-supplied evidence. Owner permissions apply. No external sources queried.",
    }
