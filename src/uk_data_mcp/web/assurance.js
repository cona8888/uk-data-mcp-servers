/* Offline asset review. Untrusted values enter the DOM as text only. */
(() => {
  "use strict";
  const get = id => document.getElementById(id);
  const roles = ["issued", "returned", "inspection", "survey", "test_certificate", "photo_record"];
  const modes = ["demo", "own", "extract"];
  const outputs = { report: "report.html", queries: "queries.csv", evidence: "evidence.json" };
  const examples = {layout:"PDF", scan:"scan", faded:"faded scan"};
  const MiB = 1024 * 1024;
  let selected = "substation", stage = "first", generation = 0, lastRequest = null, active = false;
  let zoomSource = null, overview = null, drag = null;
  let pdfPin = null;
  const canvas = get("zoom-canvas"), edges = ["zoom-left", "zoom-top", "zoom-right", "zoom-bottom"];
  let evidenceLink = null;
  const words = value => String(value ?? "unknown").replaceAll("_", " ");
  const label = value => words(value).replace(/^./, x => x.toUpperCase());
  const join = items => items.filter(Boolean).join(" · ");
  const make = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = String(text);
    if (cls) node.className = cls;
    return node;
  };
  const row = (...children) => {
    const el = make("div", undefined, "row");
    el.append(...children);
    return el;
  };
  function message(title, note, error = false) {
    const el = get("message");
    el.classList.toggle("error", error);
    el.replaceChildren(make("h2", title), make("p", note));
    el.hidden = false;
  }
  function resetView() {
    generation++;
    pdfPin = null;
    for (const id of ["title-results","figures-results","widths-results","compare-results"]) {
      get(id).replaceChildren();
      get(id).hidden = true;
    }
    clearBridge();
    lastRequest = null;
    zoomSource = null;
    get("zoom-area").hidden = true;
    get("archive-panel").open = false;
    get("archive-results").replaceChildren();
    closeSelection();
    for (const key of ["review", "trace", "exports", "dimension-export", "message"]) get(key).hidden = true;
    for (const key of ["stamp", "ref", "headline", "action", "scope", "sources", "summary",
      "differences", "questions", "checks", "trace-note", "export-message", "dimensions-message", "message"]) {
      get(key).replaceChildren();
    }
    return generation;
  }
  function busy(value) {
    active = value;
    for (const id of ["mode", "first", "revised", "grid", "road", "clear", "dimensions", "bridge-read",
      "archive-read", "title-read", "figures-read", "widths-read", "zoom-open", "zoom-load", "zoom-example", "zoom-page", "zoom-turn", "zoom-read", ...edges,
      ...Object.keys(examples).map(k => "try-" + k), ...Object.keys(outputs)]) {
      get(id).disabled = value;
    }
    for (const form of [get("package"), get("single")]) {
      for (const field of form.elements) field.disabled = value;
    }
    get("results").setAttribute("aria-busy", String(value));
  }
  function drawMeasure(item) {
    const el = make("section", undefined, "measure");
    const status = {matches_change: "Matches owner change", matches_drawing: "Matches drawing",
      difference: "Difference", unverified_basis: "Verify revision or change",
      not_comparable: "Cannot compare"}[item.result];
    const warn = !item.result.startsWith("matches_");
    el.append(row(make("h3", label(item.field)), make("span", status, warn ? "flag warn" : "flag")));
    const values = make("dl");
    for (const key of ["register", "issued", "target", "returned", "survey", "delta"]) {
      const group = make("div");
      const highlight = (key === "delta" && warn) || (key === "register" && item.baseline_comparable
        && item.register_mm !== item.issued_mm);
      group.append(make("dt", key === "delta" ? "Difference" : label(key)),
        make("dd", item.display[key], highlight ? "exception" : ""));
      values.append(group);
    }
    el.append(values, make("div", join(item.sources), "meta"));
    if (item.proposed_edit) {
      const p = item.proposed_edit;
      el.append(make("p", "For owner review only · " + label(p.reason) +
        " from " + p.before + " to " + p.proposed + ". No update made.", "edit"));
    }
    return el;
  }
  const guidance = {
    check_cad_strips: "The drawing contains many small CAD strips. Verify fine linework.",
    check_pdf_view: "The PDF sets two opening views. Check layer visibility and annotations in the original.",
    check_reduced_mask: "A large monochrome image was reduced. Inspect the original at full resolution.",
    check_deskew: "OCR used a straightened copy. Check each position on the original.",
    check_contrast: "OCR used enhanced contrast. Check faint decimal points.",
    check_dimension_unit: "No repeated millimetre note for some figures. Check the units manually.",
    check_title_cells: "Some title cells were unreadable.",
    check_title_manually: "No complete drawing and revision pair. Check both on the sheet.",
    check_frame_limit: "The frame search stopped early. Inspect the remaining cells by eye.",
    check_variable_width: "Part of the section varies. No value has been calculated for it.",
    check_partial_extent: "The labelled components cover less than the overall arrow. Read each width separately. Check the end points and intervening details. No missing width has been inferred.",
    check_revision_prefix: "The issue contains only a digit. Check the left edge for a missing letter.",
    check_detail_limit: "The detail search is incomplete. Review the remaining cross-sections directly.",
    check_crop_limit: "Some close-ups are unavailable. Check the original at full resolution.",
    check_dimensions_manually: "No figure met the reading checks. Inspect the drawing manually.",
    check_linework: "The line search was incomplete. Review the original.",
    verify_title_block: "Compare title-block candidates with the original. These readings keep the review open.",
    ocr_unavailable: "OCR unavailable. Restart with launch.py --assurance to install local English OCR.",
    ocr_no_title_block: "OCR found no reliable title block. Read the original manually.",
    ocr_page_limit: "OCR reached its four-page limit. Inspect this page separately.",
    page_limit_or_empty: "The PDF is empty or exceeds 12 pages. Enter one PDF page to inspect it separately.",
    ocr_unreadable: "OCR could not read this page. Check the original.",
    title_area_unreadable: "The drawing layout could not be read. Check the original.",
    strict_pdf_rejected: "PDF structure failed validation. Check every reading against the original.",
    tiff_single_page_required: "Select a single-page TIFF.",
    tiff_raster_limit: "Image dimensions or colour mode are unsupported.",
    verify_image_text: "The PDF has a hidden or unverified text layer. Check the visible drawing before using any readings.",
    check_outline_evidence: "Only selected letter shapes could be checked on this complex sheet. Look for masking, overprints or missing text and verify each reading on the original.",
    check_title_units: "The two unlabelled units were inferred by matching both callouts to the structure sizes in the title. Check both units on the sheet.",
    pdf_raster_limit: "Image limit reached. Only the PDF text layer could be checked. Verify every reading against the visible sheet.",
    check_reduced_scan: "This large black-and-white scan was read at reduced resolution. Check fine details at full resolution in the source PDF.",
    check_orientation: "A sideways scan was turned to read its title. Check the position on the original page.",
    check_proposed_drawing: "The title appears to describe a proposed bridge deck for approval. Check small dimensions and units on the original. Confirm the as-built record separately.",
    check_turn_clockwise: "The heading reads upright after turning 90° clockwise. This rotation is preset for selected areas.",
    check_turn_anticlockwise: "The heading reads upright after turning 90° anticlockwise. This rotation is preset for selected areas.",
    check_ocr_number: "The drawing number may be incomplete or misread. Check all letters, digits and separators on the original.",
    check_ocr_revision: "OCR could not distinguish letters and digits in a revision. Confirm the characters manually.",
    check_marked_title: "The title block contains an uncertain code. Check the original for struck-out text, handwritten changes and the current issue.",
    check_drawing_references: "The sheet refers to another drawing or has a split reference. Check the full owner number and revision together.",
    check_application_reference: "The title shows an application number shared by several sheets. Check the individual drawing number in the printed footer against the register.",
    document_time_limit: "Processing time ran out before this file or page could be checked. Review it separately.",
    check_viewing_copy: "The drawing is marked for viewing only. Check the controlled master and its issue before use.",
    check_status_options: "Several issue options appear together. Check which one is marked.",
    check_record_basis: "The as-built mark has a qualification. Confirm the survey basis and scope with the owner.",
    check_mixed_title: "A proposed title and an as-built mark appear together. Verify which features are recorded.",
    check_issue_conflict: "The issue cell conflicts with the as-built mark. Obtain the authorised revision and issue history.",
    check_construction_history: "The sheet also mentions a final construction issue. Check the revision history and survey coverage.",
    check_revision_history: "An amendment may record earlier construction. Verify the dated entry against the latest authorised issue.",
    check_revision_layers: "Revision text overlaps in the PDF. Check the visible issue against the owner’s register and revision history.",
    check_draft_text: "Draft wording appears nearby. Check the issue panel and confirm the current revision with the owner.",
    check_watermark: "A diagonal as-built watermark is visible in the PDF text. Check its scope and the signed issue.",
    check_cad_text_limit: "Dense CAD linework prevented a complete text check. Only review evidence is available for this page.",
    check_render_limit: "The full sheet could not be rendered. Check the visible drawing before using these readings. Previews are unavailable for this page.",
    check_panel_view: "Only separate, reduced gantry panels and the PDF text layer were checked. Verify any overlays, obscured figures and missing clearances on the original.",
    ocr_time_limit: "OCR reached the processing limit. Some checks were skipped. Review this sheet separately or select a smaller region.",
    check_ocr_conflict: "OCR passes disagree. Read the missing field on the original.",
    check_stamp_text: "The mark or issue history needs review. Check the original and confirm the current status with the owner.",
    check_dimension_position: "PDF text may be hidden or displaced. Figures in blank areas are withheld. Check the original.",
    check_dimension_conflict: "Two readings disagree at the same position. The figure was withheld. Check the original.",
    check_dimension_sum: "The printed overall width and visible components differ. Check the extent, any omitted terms and the dimension lines with the issuer.",
    check_dimension_provisional: "Cross-section dimensions are marked TBC. Confirm the affected view and design status with the issuer.",
    check_frame_ocr: "OCR checked the ruled title cells and printed dimension lines. Verify the revision, measurement basis and status on the original.",
    check_reproduced_record: "The stamp is on a reproduced drawing. It does not certify the enclosing figure or its revision. Check the original record with the owner.",
    check_missing_issue: "The title cell gave no clear revision. Check the issue against the drawing register.",
    check_archive_number: "The drawing number was unclear. Check the title block and any handwritten suffix against the original.",
    check_dimension: "Check the printed dimensions, units and endpoints on the original.",
    check_dimension_units: "Conflicting unit notes. Figures without an explicit unit were withheld.",
    check_dimension_scale: "The sheet mentions metres alongside levels and chainages. Check the units of the long numbers and vertical clearances with the issuer before converting them.",
    check_crowded_widths: "Digits overlap or run together near a lane or verge. Check the individual widths on the original. Groundwork has left the combined figure unresolved.",
    check_panel_clearance: "No reliable clearance reading from the reduced gantry panels. Check the rear elevation and allowances directly.",
    check_dimension_limit: "Only part of the dimension list is shown. Review the remaining figures on the original.",
    check_dimension_unreadable: "Dimension details could not be read. Check the sheet manually.",
    check_dense_title: "Dense map lettering limited the title search. Inspect the entire title block.",
    ocr_detail_limit: "The scan contains too much detail for a full-page text check.",
    check_superseded: "The word ‘superseded’ appears on this page. Check the owner’s issue history.",
    check_preliminary: "A preliminary marking may be present. Check the issue history.",
    no_supported_labels: "No supported fields could be read. Check the original or obtain a clearer copy.",
    no_text: "No selectable text",
    image_only: "Image evidence only"
  };
  function titleEvidence(hit, key, expanded) {
    const el = make("div", undefined, "title-reading");
    const method = hit.method === "ocr" ? (hit.confidence == null && hit.review_required && key === "Possible stamp"
      ? "Visual hint" : "OCR") : "PDF layout";
    const score = hit.confidence == null ? "" : "recognition score " + hit.confidence + "/100 · engine score only";
    const turn = [90,270].includes(hit.rotate_ccw) ? "Read " + hit.rotate_ccw + "° anticlockwise" : "";
    const pass = {enhanced: "Contrast adjusted", footer: "Footer rechecked", stamp: "Stamp area",
      sharpen: "Sharpened", smooth: "Smoothed", detail: "Value rechecked",
      table: "Table rechecked", sideways: "Sideways title rechecked", outline: "Outlined lettering",
      ocr_heading: "Heading checked with OCR"}[hit.pass];
    const angle = hit.deskew_degrees ? "Crop deskewed " + hit.deskew_degrees + "°" : "";
    const pageAngle = hit.page_deskew_degrees ? "Page deskewed " + hit.page_deskew_degrees + "°" : "";
    const corrected = hit.contrast_adjusted ? "Faint ink enhanced" : "";
    el.append(make("small", join([method, pass, score, turn, corrected, pageAngle, angle, "Verify on original"])));
    if (hit.label && key === "document_type") el.append(make("small", hit.label));
    for (const [name, note] of [["Record qualification", hit.record_note], ["Issue cell", hit.issue_cell]]) {
      if (note?.bbox?.length !== 4) continue;
      el.append(make("p", name + " · “" + note.raw + "”", "exception"),
        make("small", "From top left · across " + note.bbox[0] / 10 + "% · down " + note.bbox[1] / 10 + "%"));
    }
    if (expanded && typeof hit.preview_png === "string" &&
        /^iVBORw0KGgo[A-Za-z0-9+/]{1,59000}={0,2}$/.test(hit.preview_png)) {
      const img = make("img");
      img.alt = label(key) + " highlighted on page " + hit.page;
      img.src = "data:image/png;base64," + hit.preview_png;
      el.append(img);
      if (hit.contrast_adjusted) {
        // The user can compare the faint ink with the unfiltered crop.
        // Do not alter the original pixels or send a new request.
        const toggle = make("button", "Boost preview contrast", "preview-contrast");
        toggle.type = "button";
        toggle.title = "Display only. The source file and readings stay unchanged.";
        const contrast = on => {
          img.classList.toggle("boost-ink", on);
          toggle.setAttribute("aria-pressed", String(on));
        };
        contrast(true);
        toggle.addEventListener("click", () => contrast(!img.classList.contains("boost-ink")));
        el.append(toggle);
      }
      if (hit.shape === "oval" && typeof hit.arc_preview_png === "string" &&
          /^iVBORw0KGgo[A-Za-z0-9+/]{1,59000}={0,2}$/.test(hit.arc_preview_png)) {
        const strip = make("img");
        strip.alt = "Lower rim of the possible stamp on page " + hit.page;
        strip.src = "data:image/png;base64," + hit.arc_preview_png;
        el.append(make("small", "Lower rim straightened for review. Check the lettering on the original."), strip);
      }
    }
    if (hit.bbox?.length === 4) {
      const [left, top, right, bottom] = hit.bbox.map(x => x / 10 + "%");
      el.append(make("small", "From top left · across " + left + "–" + right +
        " · down " + top + "–" + bottom));
    }
    return el;
  }
  function locator(hit, caption) {
    const button = make("button", "Locate on sheet", "locate-reading");
    button.type = "button";
    button.setAttribute("aria-label", "Locate " + caption + " on the original sheet");
    const source = zoomSource;
    button.addEventListener("click", async () => {
      if (active || drag || !source || source !== zoomSource) return;
      const page = hit.page;
      // Load the working sheet on demand. Do not run a manual transcription
      // or replace any automatic measurement when locating a figure.
      get("zoom-panel").hidden = false;
      get("zoom-open").textContent = "Close area check";
      get("zoom-open").setAttribute("aria-expanded", "true");
      get("zoom-page").value = String(page);
      if (overview?.page !== page) await inspectArea(false);
      if (source !== zoomSource) return;
      if (overview?.page === page) {
        const [left,top,right,bottom] = hit.bbox;
        const box = [Math.max(0,left-3), Math.max(0,top-3),
          Math.min(1000,right+3), Math.min(1000,bottom+3)];
        const turn = [90,180,270].includes(hit.rotate_ccw) ?
          360 - hit.rotate_ccw : source.turns?.get(page) || 0;
        get("zoom-turn").value = String(turn);
        setBox(box);
        evidenceLink = button;
        get("zoom-location").textContent = caption + " · Check the highlighted area and neighbouring labels.";
        get("zoom-back").hidden = false;
      }
      get("zoom-open").focus?.({preventScroll:true});
      get("zoom-area").scrollIntoView?.({block:"start"});
    });
    return button;
  }
  get("zoom-back").addEventListener("click", () => {
    if (active || !evidenceLink) return;
    const target = evidenceLink;
    closeSelection();
    target.focus?.({preventScroll:true});
    target.scrollIntoView?.({block:"center"});
  });
  const applicationNote = "This may be a planning application reference shared by several sheets. Check the individual drawing number below the frame and in the owner’s register.";
  function possibleApplication(value) {
    return typeof value === "string" && /^[A-Z]{2}\d{6}\s*\/\s*APP\s*\/\s*\d+(?:\.\d+)*(?:\/[A-Z0-9.-]+)?$/i.test(value.trim());
  }
  const suffixNote = "The number ends with the reported revision. Check both title cells and the register before keeping or removing the suffix.";
  function repeatedRevision(value, revision) {
    if (typeof value !== "string" || typeof revision !== "string") return false;
    const issue = revision.trim().toUpperCase(), number = value.trim().toUpperCase();
    return /^[A-Z]{1,2}[0-9]{1,3}(?:\.[0-9]{1,2})?$/.test(issue) &&
      ["-", "_", "/"].some(sep => number.endsWith(sep + issue));
  }
  function checkNumber(fields) {
    return fields.revision?.state === "candidate" && fields.drawing_id?.state === "candidate" &&
      repeatedRevision(fields.drawing_id.value, fields.revision.value);
  }
  function numericOCRRevision(field) {
    return field?.state === "candidate" && typeof field.value === "string" &&
      /^[0-9]+$/.test(field.value.trim()) && !!field.occurrences?.some(hit=>hit.method==="ocr");
  }
  function readingSummary(doc) {
    const list = make("dl", undefined, "reading-summary");
    const add = (caption, value, target, attention = false) => {
      const cell = make("div");
      const detail = make("dd", undefined, attention ? "exception" : "");
      if (target) {
        const link = make("a", value);
        link.href = "#" + target;
        detail.append(link);
      } else detail.textContent = value;
      cell.append(make("dt", caption), detail);
      list.append(cell);
    };
    for (const [name, key] of [["Drawing number", "drawing_id"], ["Revision", "revision"]]) {
      const field = doc.fields[key];
      const check = key === "drawing_id" && (possibleApplication(field?.value) || checkNumber(doc.fields)) ?
        "Check sheet number" : key === "revision" && numericOCRRevision(field) ? "Check full revision" : "";
      const single = field?.state === "candidate" && (check || field.value);
      add(name, single || (field?.state === "ambiguous" ? "Conflicting values" : "Check original"),
        field?.occurrences?.length && "reading-" + key, check || !single);
    }
    const type = doc.fields.document_type;
    const hints = doc.stamp_hints?.length;
    const issue = name => doc.problems.some(p => p.problem === name);
    const mark = type?.value === "as-built" && type.state === "candidate";
    const wording = issue("check_issue_conflict") ? "Issue conflict" :
      type?.state === "ambiguous" ? "Conflicting text" :
      mark && issue("check_reproduced_record") ? "Stamp on reproduced drawing" :
      mark && issue("check_record_basis") ? "Qualified wording" :
      mark ? "Wording found" : hints ? "Possible stamp" : "Check original";
    add("As-built", wording, hints && !mark && type?.state !== "ambiguous" ? "stamp-hints" :
      type?.occurrences?.length && "reading-document_type", wording !== "Wording found");
    const count = doc.dimensions?.length;
    add("Dimensions", count ? count + (count === 1 ? " figure" : " figures") : "Check original",
      count && "dimension-readings", !count);
    return list;
  }
  function drawSource(doc, expanded) {
    const source = make("details", undefined, "source");
    source.open = expanded;
    source.append(make("summary", join([label(doc.source), doc.fields.asset_id?.value,
      doc.fields.reference?.value, doc.fields.submission_id?.value,
      doc.status === "partial" && "Check original"])));
    if (expanded) {
      if (doc.source_document) {
        const original = doc.source_document;
        source.append(make("p", "Source PDF page " + original.page + " of " + original.pages +
          " is shown as page 1. Check the full PDF for other notes, units and revisions.", "exception"),
          make("small", "Source PDF SHA-256 " + original.sha256, "hash"));
      }
      source.append(readingSummary(doc), make("p",
        "These are suggestions. Check the original for missed fields and confirm the issue with the owner.", "quiet"));
    }
    const id = doc.fields.drawing_id;
    if (possibleApplication(id?.value) ||
        id?.occurrences?.some(hit => possibleApplication(hit.normalised) || possibleApplication(hit.raw))) {
      source.append(make("p",applicationNote,"exception"));
    }
    if (checkNumber(doc.fields)) source.append(make("p",suffixNote,"exception"));
    if (numericOCRRevision(doc.fields.revision)) {
      source.append(make("p","OCR found only digits in the revision. A leading letter may be missing. Check both edges of the printed cell and the issue register.","exception"));
    }
    const warnings = new Map();
    for (const {problem, page} of doc.problems) {
      if (!warnings.has(problem)) warnings.set(problem, new Set());
      if (page) warnings.get(problem).add(page);
    }
    for (const [problem, pages] of warnings) {
      const location = pages.size && (pages.size === 1 ? "Page " : "Pages ") +
        [...pages].sort((a,b) => a-b).join(", ");
      source.append(make("p", join([guidance[problem] || label(problem), location]), "exception"));
    }
    const dl = make("dl");
    const heading = (tag, text, id) => {
      const node = make(tag, text);
      if (expanded) {
        node.id = id;
        node.tabIndex = -1;
      }
      return node;
    };
    for (const [key, item] of Object.entries(doc.fields)) {
      for (const hit of item.occurrences) {
        const location = "p." + hit.page + (hit.line == null ? "" : " line " + hit.line);
        const evidence = join([hit.raw || "Empty", item.unit && hit.normalised !== null
          && hit.normalised + " " + item.unit, location, item.state !== "candidate" && label(item.state)]);
        const value = make("dd", evidence, item.state !== "candidate" ? "exception" : "");
        if (hit.method) value.append(titleEvidence(hit, key, expanded));
        const title = {drawing_id:"Drawing number",revision:"Revision",document_type:"Record wording"}[key];
        if (expanded && title && hit.bbox?.length===4 && Number.isInteger(hit.page) &&
            !doc.problems.some(p=>p.problem==="check_render_limit" && (!p.page || p.page===hit.page))) {
          value.append(locator(hit,title));
        }
        const first = hit === item.occurrences[0] && title;
        dl.append(first ? heading("dt", label(key), "reading-" + key) : make("dt", label(key)), value);
      }
    }
    for (const hit of doc.callouts || []) {
      dl.append(make("dt", hit.label), make("dd", join([hit.raw,
        "p." + hit.page + " line " + hit.line, "Check manually"])));
    }
    source.append(dl);
    for (const hint of doc.stamp_hints || []) {
      const text = (hint.label || "Unclear stamp") + " · no status assigned";
      source.append(hint === doc.stamp_hints[0] ? heading("h3", text, "stamp-hints") : make("h3", text),
        titleEvidence(hint, "Possible stamp", expanded));
      if (expanded && hint.bbox?.length === 4) source.append(locator(hint,"Possible stamp"));
    }
    for (const dispute of doc.disputed_figures || []) {
      const text = "Figure withheld on page " + dispute.page + ". The wider crop reads “" +
        dispute.wide_read + "” and the isolated figure reads “" + dispute.isolated_read +
        "”. Check the original. Neither reading is included in the dimensions CSV.";
      source.append(make("p", text, "dispute"), titleEvidence(dispute, "Disputed figure", expanded));
      if (expanded && dispute.bbox?.length === 4) source.append(locator(dispute, "Disputed figure"));
    }
    if (doc.dimensions?.length) {
      source.append(heading("h3", "Printed dimensions for review", "dimension-readings"),
        make("p", "Confirm the detail, unit and endpoints. An unassigned figure has no verified measurement basis. These readings cannot trigger a register edit.", "quiet"));
      const dims = make("dl");
      for (const [index, reading] of doc.dimensions.entries()) {
        const name = reading.kind === "unassigned" ? "Unassigned figure" : label(reading.label);
        const amount = make("dd");
        const firstTerm = reading.kind === "clearance" && /^Base term only\b/i.test(reading.label);
        amount.append(make("strong", firstTerm ? reading.value_mm + " mm base term only" :
          reading.value_mm + " mm", firstTerm ? "exception" : ""),
          make("small", join(["Printed “" + reading.raw + "”", "p." + reading.page])));
        if (expanded && reading.page === 1 && zoomSource?.references && reading.bbox) {
          const warning = make("p", "", "dispute");
          warning.hidden = true;
          amount.append(warning);
          zoomSource.references.push({message:warning,bbox:reading.bbox,value:reading.value_mm});
        }
        const note = reading.unit_note;
        if (note) {
          const kind = note.scope === "figure" ? "Figure caption" :
            reading.unit_basis === "title_pair" ? "Structure sizes in title" :
            reading.unit_basis === "table_heading" ? "Table heading" :
            reading.unit_basis === "row_unit" ? "Row unit" : "Unit note";
          amount.append(make("small", join([kind + " “" + note.raw + "”",
            note.method === "ocr" ? "OCR" : "PDF layout",
            "across " + note.bbox[0] / 10 + "%, down " + note.bbox[1] / 10 + "%"])));
        } else if (reading.unit_basis === "label") {
          amount.append(make("small", "Unit in label (" + reading.printed_unit + ")"));
        }
        if (reading.context) amount.append(make("small", reading.context));
        if (reading.text_layer_bbox?.length === 4 && reading.position_method === "ocr") {
          amount.append(make("small", "The highlight follows the printed ink. PDF text box " +
            reading.text_layer_bbox.map(v => v / 10 + "%").join(", ") + " (left, top, right, bottom)."));
        }
        amount.append(titleEvidence(reading, name, expanded));
        if (reading.line_bbox) {
          amount.append(make("small", "Dimension line on page " + reading.page + " · " +
            (reading.label === "Vertical dimension" ? "vertical · " : "") +
            reading.line_bbox.map(v => v / 10 + "%").join(", ") + " (left, top, right, bottom)"));
        }
        if (expanded && reading.bbox?.length === 4) {
          amount.append(locator(reading, "Figure " + (index + 1) + " · " + name + " · " + reading.value_mm + " mm"));
        }
        dims.append(make("dt", name), amount);
      }
      source.append(dims);
    }
    source.append(make("small", (doc.source_document ? "Working sheet SHA-256 " : "SHA-256 ") + doc.sha256, "hash"),
      make("small", doc.parser + " · Verify the original document."));
    return source;
  }
  function drawReview(report) {
    const s = report.summary, o = report.order, r = report.register;
    const open = s.open_queries;
    get("review").hidden = false;
    get("exports").hidden = false;
    get("stamp").textContent = report.example ? "Fictional · " + report.example.stage + " return" : "Local work package";
    get("lead").classList.toggle("hold", open > 0);
    get("ref").textContent = join([o.work_order, o.asset_id, s.submission, o.return_date]);
    get("headline").textContent = open === 0 ? "Ready for owner review" :
      open === 1 ? "1 question remains" : open + " questions to resolve";
    const conflicts = report.queries.filter(x => x.code === "register_conflict");
    const gap = report.comparisons.find(x => x.result === "difference");
    let message = open ? "Resolve the queries below before relying on the records."
      : "No outstanding text checks. The owner still needs to verify evidence and assess the work.";
    if (conflicts.length && open === conflicts.length) {
      message = "The owner’s register differs from the issued drawing. Trace the register entry before changing it.";
    } else if (gap) {
      message = label(gap.field) + " differs by " + gap.display.delta.replace(/^-/,"") +
        " from the target. " + (gap.baseline_comparable && gap.returned_mm === gap.register_mm
          && gap.issued_mm !== gap.register_mm ? "The return and register agree with each other, but the issued drawing differs."
          : "Check the mark-up, survey and any approved change.");
    }
    get("action").textContent = message;
    get("summary").replaceChildren(
      make("span", o.drawing_id + " · issued " + o.issued_revision + " · cited " + (s.return_revision || "unknown")),
      make("span", s.required_present + " of " + s.required_records + " required records present"));
    get("scope").textContent = join([o.basis, "Work order issued " + o.issued_date,
      "Drawing dated " + (report.documents.issued.fields.record_date?.value || "unknown"),
      o.approved_change && "Owner change " +
      o.approved_change.reference + " · " + o.approved_change.approved_date]);
    get("differences").replaceChildren(...report.comparisons.map(drawMeasure));
    const questions = report.queries.map(q => {
      const el = make("article", undefined, "q");
      el.append(row(make("h3", q.id + " · " + label(q.code)), make("span", q.reviewer, "flag warn")),
        make("p", q.detail), make("p", q.query, "request"), make("small", join(q.sources)));
      return el;
    });
    if (!open) questions.push(make("p", "No queries generated. Retain both versions and review the originals.", "quiet"));
    get("questions").replaceChildren(...questions);
    get("checks").replaceChildren(...report.checks.map(item => {
      const el = make("article", undefined, "check");
      el.append(row(make("h3", join([label(item.role), item.reference])),
        make("span", label(item.status), item.status === "present" ? "flag" : "flag warn")));
      if (item.reasons.length) el.append(make("p", item.reasons.join(". ")));
      el.append(make("small", item.required ? "Required by work order" : "Additional record"));
      return el;
    }));
    get("trace-note").textContent = join([
      "Register " + (r.record_ref || "unresolved"), r.row && "row " + r.row, r.record_date,
      "Use Inspect a drawing to check recognised values against image crops."]);
    get("sources").replaceChildren(...Object.values(report.documents).map(doc => drawSource(doc, false)));
    get("trace").hidden = false;
  }
  async function post(action, payload) {
    const endpoint = payload.file ? "page/" + payload.page + "/" + action : action;
    const headers = {"Content-Type":payload.file ? "application/pdf" : "application/json"};
    if (action === "dimensions") {
      if (!/^[a-f0-9]{64}$/.test(zoomSource?.reviewDigest || "")) {
        throw new Error("Could not verify the review. Reload Groundwork and read the drawing again.");
      }
      headers["X-Dimensions-SHA256"] = zoomSource.reviewDigest;
    }
    if (payload.file && payload.selection) headers["X-Drawing-Selection"] = JSON.stringify(payload.selection);
    if (payload.file && payload.digest) headers["X-Document-SHA256"] = payload.digest;
    const response = await fetch("/api/assurance/" + endpoint, {
      method:"POST", headers, body:payload.file || JSON.stringify(payload)
    });
    if (!response.ok) {
      let problem;
      try { problem = (await response.json()).error; } catch { /* No structured response. */ }
      throw new Error(problem || "Local review failed. Check the server and try again.");
    }
    return response;
  }
  // The first successful check pins the sheet, even after a stopped main read.
  function matchesSheet(source, result) {
    const body = source.body, original = result?.source_document;
    return Boolean(result?.sha256 && (!source.sha || source.sha === result.sha256) &&
      (!body.file || (original?.page === body.page && original.sha256 &&
        (!body.digest || body.digest === original.sha256))));
  }
  function rememberSheet(source, result) {
    if (source.body.file) source.body.digest = result.source_document.sha256;
    source.sha = result.sha256;
  }
  async function pdfBytes(file) {
    if (!file?.size || file.size > 3 * MiB) throw new Error("Choose a non-empty PDF or single-page TIFF up to 3 MiB.");
    const bytes = new Uint8Array(await file.arrayBuffer());
    let data = "";
    for (let i=0; i<bytes.length; i+=16384) data += String.fromCharCode(...bytes.subarray(i,i+16384));
    return btoa(data);
  }
  async function localInputs(mode) {
    if (mode === "extract") {
      const file = get("pdf").files[0], requested = get("source-page").value;
      if (requested) {
        const page = Number(requested);
        if (!Number.isInteger(page) || page < 1 || page > 500) throw new Error("Choose a PDF page from 1 to 500.");
        if (!file?.size || file.size > 48 * MiB) throw new Error("To inspect one page, choose a PDF up to 48 MiB.");
        return {file,page};
      }
      if (file?.size > 3 * MiB) throw new Error("The whole file exceeds 3 MiB. For a larger PDF, enter one page number.");
      return {pdf_base64:await pdfBytes(file)};
    }
    const order = get("order").files[0], register = get("register").files[0];
    if (!order || !register || order.size > 32768 || register.size > 300000) {
      throw new Error("Check the order JSON (32 KiB) and register CSV (300,000 bytes).");
    }
    const documents = {};
    let size = 0;
    for (const role of roles) {
      const file = get(role).files[0];
      if (!file) continue;
      size += file.size;
      if (size > 9 * MiB) throw new Error("All documents together must fit within 9 MiB.");
      documents[role] = await pdfBytes(file);
    }
    if (!documents.issued || !documents.returned) throw new Error("Choose both drawings.");
    const decode = async file => new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
    // Send raw JSON text so the server can detect duplicate keys.
    return {order:await decode(order), register_csv:await decode(register), documents};
  }
  // Keep reviewer-selected crops outside the automatic result and all downloads.
  function zoomStatus(note = "", error = false) {
    get("zoom-status").textContent = note;
    get("zoom-status").classList.toggle("error", error);
  }
  function clearSelection() {
    overview = drag = null;
    evidenceLink = null;
    get("zoom-location").textContent = "";
    get("zoom-back").hidden = true;
    canvas.width = canvas.height = 1;
    get("zoom-workspace").hidden = get("zoom-example").hidden = true;
    get("zoom-readings").replaceChildren();
    get("zoom-turn").value = "0";
    for (const id of edges) get(id).value = "";
    zoomStatus();
  }
  function closeSelection() {
    clearSelection();
    get("zoom-page").value = "1";
    get("zoom-page").max = zoomSource?.body.file ? "1" : "12";
    get("zoom-panel").hidden = true;
    get("zoom-open").textContent = "Select an area";
    get("zoom-open").setAttribute("aria-expanded", "false");
  }
  function boxValues() {
    const box = edges.map(id => get(id).value === "" ? NaN : Number(get(id).value));
    const [left, top, right, bottom] = box;
    if (box.some(v => !Number.isInteger(v) || v < 0 || v > 1000)) return null;
    return right >= left + 3 && bottom >= top + 3 ? box : null;
  }
  function paintSelection() {
    if (!overview) return;
    get("zoom-location").textContent = "";
    const ctx = canvas.getContext("2d");
    ctx.drawImage(overview.image, 0, 0);
    get("zoom-readings").replaceChildren();
    zoomStatus();
    const box = boxValues();
    if (!box) return;
    const [x, y, x2, y2] = box;
    const rect = [x * canvas.width / 1000, y * canvas.height / 1000,
      (x2-x) * canvas.width / 1000, (y2-y) * canvas.height / 1000];
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 7;
    ctx.strokeRect(...rect);
    ctx.strokeStyle = "#bc390c";
    ctx.lineWidth = 3;
    ctx.strokeRect(...rect);
    if ((x2-x)*(y2-y) > 120000) zoomStatus("Make the box smaller. Use up to 12% of the page.", true);
  }
  function setBox(values) {
    edges.forEach((id, i) => { get(id).value = String(values[i]); });
    paintSelection();
  }
  function point(event) {
    const bounds = canvas.getBoundingClientRect();
    const scale = v => Math.max(0, Math.min(1000, Math.round(v * 1000)));
    return [scale((event.clientX - bounds.left) / bounds.width),
      scale((event.clientY - bounds.top) / bounds.height)];
  }
  canvas.addEventListener("pointerdown", e => {
    if (active || !overview || drag || e.button !== 0) return;
    canvas.setPointerCapture(e.pointerId);
    drag = {start:point(e), id:e.pointerId};
  });
  function dragBox(e) {
    if (active || !drag || e.pointerId !== drag.id) return;
    const [x, y] = drag.start, [a, b] = point(e);
    setBox([Math.min(x,a), Math.min(y,b), Math.max(x,a), Math.max(y,b)]);
  }
  canvas.addEventListener("pointermove", dragBox);
  canvas.addEventListener("pointerup", e => {
    if (drag?.id !== e.pointerId) return;
    dragBox(e);
    drag = null;
    if (!boxValues()) zoomStatus("Drag to select a box at least 3 units wide and high.", true);
  });
  canvas.addEventListener("lostpointercapture", () => { drag = null; });
  function showReadings(data) {
    const out = get("zoom-readings"), crop = make("img");
    crop.src = "data:image/png;base64," + data.preview_png;
    crop.alt = "Selected area on page " + data.page + ", rotated " + data.rotate + "° clockwise";
    out.append(crop);
    if (data.enhanced_png) {
      const toggle = make("button", "Increase contrast");
      toggle.type = "button";
      let enhanced = false;
      toggle.addEventListener("click", () => {
        enhanced = !enhanced;
        crop.src = "data:image/png;base64," + (enhanced ? data.enhanced_png : data.preview_png);
        toggle.textContent = enhanced ? "Show original tones" : "Increase contrast";
      });
      out.append(toggle);
    }
    out.append(make("h3", "Transcription for manual review"));
    for (const item of data.readings) {
      const el = make("div", undefined, "reading");
      el.append(make("strong", item.text), make("p", item.passes.join(" · "), "quiet"));
      out.append(el);
    }
    out.append(make("p", "Check the original sheet, units and issue history. The OCR passes can agree and still be wrong.", "quiet"));
    if (data.issues.includes("ocr_unavailable")) {
      zoomStatus("Local OCR is unavailable. Install the OCR extra or read the crop visually.", true);
    } else if (!data.readings.length) {
      zoomStatus("No readable text. Try a tighter box or rotate the lettering.", true);
    } else if (data.readings.length > 1) {
      zoomStatus("The readings disagree. Check each against the drawing.", true);
    } else {
      zoomStatus(data.issues.length ? "Some OCR passes failed. Check the original." : "Compare the reading with the crop.");
    }
  }
  async function inspectArea(read) {
    if (!zoomSource || active || drag) return;
    const source = zoomSource, page = Number(get("zoom-page").value);
    const selection = {page};
    get("zoom-readings").replaceChildren();
    if (read) {
      if (!overview || overview.page !== page) return zoomStatus("Show this page first.", true);
      selection.bbox = boxValues();
      if (!selection.bbox) return zoomStatus("Select a box at least 3 units wide and high on the page.", true);
      const [a,b,c,d] = selection.bbox;
      if ((c-a)*(d-b) > 120000) return zoomStatus("Use a smaller area, up to 12% of the page.", true);
      selection.rotate = Number(get("zoom-turn").value);
    } else {
      clearSelection();
      if (!Number.isInteger(page) || page < 1 || page > Number(get("zoom-page").max)) {
        return zoomStatus("Choose a page between 1 and " + get("zoom-page").max + ".", true);
      }
    }
    busy(true);
    zoomStatus(read ? "Rereading the selected area…" : "Preparing the page…");
    try {
      const result = await (await post("selection", {...source.body, selection})).json();
      if (source !== zoomSource) return;
      if (result.page !== page || !result.preview_png || !matchesSheet(source,result)) {
        throw new Error("Could not verify this page. Read the original file again.");
      }
      if (read) return showReadings(result);
      const image = new Image();
      image.src = "data:image/png;base64," + result.preview_png;
      await image.decode();
      if (source !== zoomSource) return;
      rememberSheet(source,result);
      overview = {page, image};
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      get("zoom-page").max = String(result.page_count);
      const turn = source.turns?.get(page);
      if (turn) get("zoom-turn").value = String(turn);
      get("zoom-caption").textContent = (source.body.file ? "Source PDF page " + source.body.page :
        "Page " + page + " of " + result.page_count) +
        (result.contrast_adjusted ? " · Contrast enhanced for selection" : "") +
        (turn ? " · Suggested selection rotation " + turn + "° clockwise" : "") +
        (result.issues?.some(v => ["check_reduced_scan","check_reduced_mask"].includes(v))
          ? " · Reduced scan" : "") +
        (result.issues?.includes("check_cad_strips") ? " · Check fine linework on the original" : "");
      get("zoom-workspace").hidden = false;
      get("zoom-example").hidden = source.example !== "faded";
      paintSelection();
    } catch (e) {
      if (source === zoomSource) zoomStatus(e.message, true);
    } finally { busy(false); }
  }
  get("zoom-open").addEventListener("click", () => {
    if (!get("zoom-panel").hidden) return closeSelection();
    get("zoom-panel").hidden = false;
    get("zoom-open").textContent = "Close area check";
    get("zoom-open").setAttribute("aria-expanded", "true");
    return inspectArea(false);
  });
  get("zoom-page").addEventListener("input", clearSelection);
  get("zoom-load").addEventListener("click", () => inspectArea(false));
  get("zoom-read").addEventListener("click", () => inspectArea(true));
  get("zoom-example").addEventListener("click", () => {
    get("zoom-turn").value = "0";
    setBox([94, 360, 212, 398]);
  });
  for (const id of [...edges, "zoom-turn"]) get(id).addEventListener("input", paintSelection);
  function clearBridge() {
    get("bridge").hidden = true;
    const warning = get("dimension-conflict");
    warning.hidden = true;
    warning.replaceChildren();
    for (const d of zoomSource?.references || []) {
      d.message.hidden = true;
      d.message.replaceChildren();
    }
    const sheet = get("bridge-canvas");
    sheet.width = sheet.height = 1;
    for (const id of ["bridge-summary","bridge-location","bridge-readings"]) get(id).replaceChildren();
  }
  // Require a unique correspondence in both directions on the verified page.
  // Coincident numbers can have very different meanings. Do not join on value
  // or choose the closest of two plausible figures in a dimension chain.
  function corresponding(figures, main = zoomSource.references || []) {
    function overlaps(a, b) {
      if (![a,b].every(v => Array.isArray(v) && v.length === 4 &&
          v.every(t => Number.isFinite(t) && t >= 0 && t <= 1000) &&
          v[2] > v[0] && v[3] > v[1])) return false;
      for (const i of [0,1]) {
        const common = Math.min(a[i+2], b[i+2]) - Math.max(a[i], b[i]);
        if (common < Math.max(a[i+2]-a[i], b[i+2]-b[i]) / 2) return false;
      }
      return true;
    }
    const pairs = figures.map(d => main.filter(m => overlaps(m.bbox,d.bbox)));
    return pairs.map((found,i) => found.length === 1 &&
      !pairs.some((others,j) => j !== i && others.includes(found[0])) ? found[0] : null);
  }
  function conflicts(doc) {
    const result = new Map();
    if (!zoomSource?.sha || zoomSource.sha !== doc.sha256 || zoomSource.example) return result;
    const pairs = corresponding(doc.dimensions);
    for (const [i, other] of pairs.entries()) {
      if (!other) continue;
      const number = doc.dimensions[i].value_mm;
      if (Number(number) !== Number(other.value)) {
        const text = "Readings differ here. Read drawing returned " + other.value +
          " mm and the bridge check returned " + number + " mm. Verify the original figure and unit.";
        result.set(i, text);
        other.message.textContent = text;
        other.message.hidden = false;
      }
    }
    return result;
  }
  function drawBridge(doc, image) {
    const sheet = get("bridge-canvas"), ctx = sheet.getContext("2d");
    sheet.width = image.naturalWidth;
    sheet.height = image.naturalHeight;
    ctx.drawImage(image,0,0);
    const source = doc.source_document;
    const count = doc.dimensions.length;
    const summary = get("bridge-summary");
    summary.append(make("h3", (source ? "Source page " + source.page + " of " + source.pages : "Single sheet") +
      " · " + count + (count === 1 ? " figure" : " figures")));
    if (source) summary.append(make("p", "Original SHA-256 " + source.sha256, "hash"));
    summary.append(make("p", "Sheet SHA-256 " + doc.sha256, "hash"));
    const disputed = conflicts(doc);
    if (disputed.size) {
      const warning = get("dimension-conflict");
      warning.textContent = "Different values at the same position. Check " +
        [...disputed.keys()].map(i => "figure " + (i+1)).join(", ") +
        " on the bridge check. The CSV contains only the main readings and omits these warnings.";
      warning.hidden = false;
      summary.append(make("p",warning.textContent,"dispute"));
    }
    for (const issue of doc.issues) summary.append(make("p",guidance[issue] || label(issue),"quiet"));
    const readings = get("bridge-readings");
    const location = get("bridge-location");
    location.textContent = "Positions run from 0 to 1000 across and down from the top left.";
    function locate(title, text, box, rotation = 0) {
      const button = make("button", title);
      button.type = "button";
      button.setAttribute("aria-label", title + " for " + text);
      button.addEventListener("click", () => {
        ctx.drawImage(image,0,0);
        const [left, top, right, bottom] = box;
        const w = sheet.width / 1000, h = sheet.height / 1000;
        for (const [colour, size] of [["#fff",7], ["#bc390c",3]]) {
          ctx.strokeStyle = colour;
          ctx.lineWidth = size;
          ctx.strokeRect(left*w-3,top*h-3,(right-left)*w+6,(bottom-top)*h+6);
        }
        location.textContent = text + " · " + title + " · " + box.join(", ");
        const token = [...box,rotation].join(",");
        const pixels = doc.crops?.[token];
        if (typeof pixels === "string" && /^iVBORw0KGgo[A-Za-z0-9+/]{1,74000}={0,2}$/.test(pixels)) {
          const detail = make("img");
          detail.alt = title + " on the working sheet. Check units and adjacent notes on the original.";
          detail.src = "data:image/png;base64," + pixels;
          location.append(detail);
          const toggle = make("button","Boost close-up contrast","preview-contrast");
          toggle.type = "button";
          toggle.setAttribute("aria-pressed","false");
          toggle.addEventListener("click",() => {
            const on = !detail.classList.contains("boost-ink");
            toggle.setAttribute("aria-pressed",String(on));
            detail.classList.toggle("boost-ink",on);
          });
          location.append(toggle);
        }
        location.scrollIntoView?.({block:"nearest"});
      });
      return button;
    }
    if (doc.title) {
      const title = doc.title.drawing_id + " · Revision " + (doc.title.revision || "unresolved");
      const card = row(make("strong", title),locate("Number",title,doc.title.bbox,doc.title.rotate_ccw),
        locate("Revision",title,doc.title.revision_bbox,doc.title.rotate_ccw));
      if (possibleApplication(doc.title.drawing_id)) card.append(make("p",applicationNote,"exception"));
      if (repeatedRevision(doc.title.drawing_id,doc.title.revision)) card.append(make("p",suffixNote,"exception"));
      if (doc.title.format === "components") card.append(make("small",
        "Joined from two printed rows. Check separators and all components."));
      readings.append(card);
    }
    for (const [i,d] of doc.dimensions.entries()) {
      const name = "Figure " + (i+1) + " · " + d.printed + " (" + d.value_mm + " mm)";
      const buttons = make("div");
      buttons.append(locate("Figure",name,d.bbox,d.rotate_ccw),locate(d.line_type === "leader" ? "Leader" : "Arrows",name,d.line_bbox));
      if (d.unit_basis === "general_note") buttons.append(locate("Unit note",name,d.unit_bbox,d.unit_rotate_ccw));
      const card = row(make("strong",name),buttons);
      if (disputed.has(i)) card.append(make("p",disputed.get(i),"dispute"));
      readings.append(card);
    }
    if (doc.manual_checks?.length) {
      readings.append(make("h3","Read these areas manually"),make("p",
        "The highlighted areas may contain damaged figures. They add no automatic readings. Use the original sheet to check each one."));
      for (const [i,area] of doc.manual_checks.entries()) {
        const name = "Area " + (i+1);
        readings.append(row(make("strong",name),locate("Show area",name,area.bbox,area.rotate_ccw)));
      }
    }
    get("bridge").hidden = false;
  }
  async function crossCheck() {
    if (active || get("mode").value !== "extract") return;
    const id = generation, previous = zoomSource?.example ? null : zoomSource;
    const incomplete = previous?.failure;
    // Preserve an existing discrepancy on this sheet if a re-read stops.
    // resetView already clears both sets of readings on a file or page change.
    const hadResult = previous?.sha && !get("bridge").hidden && !get("dimension-conflict").hidden;
    if (!hadResult) clearBridge();
    busy(true);
    message("Cross-checking the sheet…","Reading dimension lines and title cells with local OCR.");
    try {
      const payload = previous?.body || await localInputs("extract");
      if (id !== generation) return;
      const result = await (await post("bridge",payload)).json();
      if (id !== generation) return;
      if (result.kind !== "bridge_scan_review" || !result.overview ||
          !matchesSheet(previous || {body:payload},result)) {
        throw new Error("Could not verify this working sheet. Choose the original file again.");
      }
      const image = new Image();
      image.src = "data:image/png;base64," + result.overview;
      await image.decode();
      if (id !== generation) return;
      if (previous) rememberSheet(previous,result);
      clearBridge();
      drawBridge(result,image);
      if (incomplete) message("Standard read unavailable",incomplete + " The bridge check is separate. No standard figures are available.",true);
      else get("message").hidden = true;
    } catch (e) {
      if (id === generation) {
        const suffix = hadResult && !get("bridge").hidden ?
          " The earlier bridge check is still displayed." : "";
        if (incomplete) message("Standard and bridge checks unavailable",incomplete + " " + e.message,true);
        else message("Bridge check unavailable",e.message + suffix,true);
      }
    } finally {
      busy(false);
    }
  }
  get("bridge-read").addEventListener("click",()=>crossCheck());

  function compareDetails(source, action, result) {
    // This view never supplies a missing field or adds together multiple
    // counts. A page or file change invalidates the entire comparison.
    if (!source?.checks || source !== zoomSource) return;
    const panel = get("compare-results"), checks = source.checks;
    if (action) checks[action] = result;
    const planned = source.body.file ? ["title","figures","widths"] : ["widths"];
    const names = {title:"PDF title",figures:"PDF dimensions",widths:"Visible widths"};
    const fields = source.fields || {};
    const candidate = k => fields[k]?.state === "candidate" ? fields[k].value : null;
    const clip = checks.widths, text = checks.title?.fields;
    const notes = source.disagreements;
    const rows = [
      ["Read drawing","trace",candidate("drawing_id"),candidate("revision"),source.count],
      ...(source.body.file ? [["PDF text","title-results",text?.drawing_id?.value,
        text?.revision?.value,checks.figures?.figures.length]] : []),
      ["Visible print","widths-results",clip?.title?.drawing_id,clip?.title?.revision,clip?.dimensions.length]
    ];
    panel.hidden = false;
    panel.replaceChildren(make("h2","Compare this sheet"));
    if (source.failure) panel.append(make("p","Standard read unavailable. No standard CSV is available.","exception"));
    if (!source.body.file) panel.append(make("p","For a PDF, enter a page number to include embedded text checks.","quiet"));
    const list = make("div",undefined,"comparison");
    const numeric = numericOCRRevision(fields) || clip?.issues?.includes("check_revision_prefix");
    for (const [name,anchor,number,issue,count] of rows) {
      const box = make("div");
      const link = make(get(anchor).hidden ? "strong" : "a",name);
      if (!get(anchor).hidden) link.href = "#" + anchor;
      box.append(link,make("span",number || "Number unresolved"),make("span",issue ? "Revision " + issue : "Revision unresolved"));
      if (Number.isInteger(count)) {
        const figures = make("a",count + (count === 1 ? " figure" : " figures"));
        figures.href = "#" + (anchor === "title-results" ? "figures-results" : anchor);
        box.append(figures);
      }
      list.append(box);
    }
    panel.append(list);
    for (const [column,heading] of [[2,"Drawing numbers"],[3,"Revisions"]]) {
      if (new Set(rows.map(row=>row[column]).filter(Boolean)).size > 1) {
        notes.add(heading + " differ across readings. Check the complete title block and owner’s register.");
      }
    }
    const primary = source.references || [];
    const visible = clip?.dimensions || [], printed = checks.figures?.figures || [];
    function inspectPairs(a, b, from, to) {
      for (const [i,item] of corresponding(b,a).entries()) {
        if (!item) continue;
        const value = item.value_mm ?? item.value;
        if (Number(value) === Number(b[i].value_mm)) continue;
        const [x,y] = b[i].bbox;
        notes.add("Near " + x/10 + "% across and " + y/10 + "% down, " + from +
          " returned " + value + " mm and " + to + " returned " + b[i].value_mm +
          " mm. Check the figure and units.");
      }
    }
    inspectPairs(primary,printed,"Read drawing","PDF text");
    inspectPairs(primary,visible,"Read drawing","visible print");
    inspectPairs(printed,visible,"PDF text","visible print");
    for (const entry of notes) panel.append(make("p",entry,"exception"));
    if (numeric) panel.append(make("p",guidance.check_revision_prefix,"exception"));
    if (rows.some(([, , number, issue])=>possibleApplication(number) || repeatedRevision(number,issue))) {
      panel.append(make("p","Check for a shared application number or a revision repeated in the number. Confirm the individual sheet reference.","exception"));
    }
    for (const key of planned) {
      if (checks[key] === null) panel.append(make("p",names[key] + " unavailable. See the check below.","exception"));
    }
    const waiting = planned.filter(k=>checks[k] === undefined);
    if (waiting.length) panel.append(make("p","Remaining checks · " + waiting.map(k=>names[k]).join(" → "),"quiet"));
    panel.append(make("p","Read each column separately. Counts can include the same figure. Only unique overlaps are compared. Verify all values on the original. Earlier disagreements remain until you start a new reading.","quiet"));
  }

  function displayWidths(panel, result, original) {
    const source = result.source_document, title = result.title;
    const ready = original?.sha === result.sha256 && original?.references;
    const matches = ready ? corresponding(result.dimensions) : [];
    const where = source ? "Source page " + source.page + " of " + source.pages : "Single sheet";
    const count = result.dimensions.length;
    panel.replaceChildren(make("h2","Printed widths and title"),
      make("p",where + " · local OCR · " + count + (count === 1 ? " width" : " widths")),
      make("p","Check each crop against the drawing and current issue. These suggestions stay outside the CSV and handback checks.","edit"));
    for (const issue of result.issues) panel.append(make("p",guidance[issue] || label(issue),
      issue === "check_partial_extent" ? "exception" : "quiet"));
    function evidence(name, value, box, extra) {
      const block = make("div",undefined,"title-reading");
      block.append(row(make("strong",name),make("span",value,"flag")));
      block.append(make("small",box[0]/10 + "% across · " + box[1]/10 + "% down"));
      const pixels = result.crops?.[[...box,0].join(",")];
      if (typeof pixels === "string" && /^iVBORw0KGgo[A-Za-z0-9+/]{1,74000}={0,2}$/.test(pixels)) {
        const image = make("img");
        image.alt = name + " on the working sheet. Check adjacent notes and the original print.";
        image.src = "data:image/png;base64," + pixels;
        block.append(image);
      }
      if (extra) block.append(make("p",extra,"exception"));
      if (ready) block.append(locator({page:1,bbox:box},name + " · " + value));
      panel.append(block);
    }
    if (title) {
      for (const [key,name,box] of [["drawing_id","Drawing number",title.bbox],
          ["revision","Revision",title.revision_bbox]]) {
        const field = original?.fields?.[key];
        const warning = field?.state === "candidate" && title[key] !== field.value ?
          "Read drawing returned " + field.value + ". Verify both values against the register." : "";
        evidence(name,title[key],box,warning);
      }
    }
    if (result.dimensions.some(item=>item.chain_bbox)) {
      panel.append(make("p","Read the overall width separately from the components. Verify each component’s position on the section before giving it a name.","edit"));
    }
    for (const [i,item] of result.dimensions.entries()) {
      const earlier = matches[i];
      const warning = earlier && Number(earlier.value) !== Number(item.value_mm) ?
        "Read drawing returned " + earlier.value + " mm here. Verify both figures and units." : "";
      evidence(item.label,item.printed + " (" + item.value_mm + " mm)",item.context_bbox,warning);
    }
    if (source) panel.append(make("p","Source SHA-256 " + source.sha256,"hash"));
    panel.append(make("p","Sheet SHA-256 " + result.sha256,"hash"));
  }

  async function checkWidths() {
    if (active || get("mode").value !== "extract") return;
    const id = generation, panel = get("widths-results");
    const prior = zoomSource?.example ? null : zoomSource;
    compareDetails(prior,"widths",undefined);
    busy(true);
    panel.hidden = false;
    panel.replaceChildren(make("h2","Checking printed widths…"));
    try {
      const body = await localInputs("extract");
      if (id !== generation) return;
      const known = prior?.body || pdfPin;
      if (known && (known.file !== body.file || known.page !== body.page ||
        known.pdf_base64 !== body.pdf_base64)) {
        throw new Error("Choose the original file and page again.");
      }
      if (known?.digest) body.digest = known.digest;
      const result = await (await post("widths",body)).json();
      if (id !== generation) return;
      if (result.kind !== "printed_width_review" || result.review_required !== true ||
        !matchesSheet(prior || {body},result) || !!result.source_document !== !!body.file) {
        throw new Error("Could not verify the sheet. Choose the original again.");
      }
      if (prior) rememberSheet(prior,result);
      if (body.file) pdfPin = {...body,digest:result.source_document.sha256};
      displayWidths(panel,result,prior);
      compareDetails(prior,"widths",result);
    } catch (e) {
      if (id === generation) compareDetails(prior,"widths",null);
      if (id === generation) panel.replaceChildren(make("h2","Printed widths unavailable"),make("p",e.message,"exception"));
    } finally {
      busy(false);
    }
  }
  get("widths-read").addEventListener("click",checkWidths);

  function displayTitle(panel, result, standard) {
    const source = result.source_document, fields = result.fields;
    panel.replaceChildren(make("h2","PDF title suggestions"),
      make("p","Source PDF page " + source.page + " of " + source.pages + " · embedded text only"));
    const box = make("div",undefined,"source"), list = make("dl",undefined,"reading-summary");
    for (const [key, heading] of [["drawing_id","Drawing number"],["revision","Revision"]]) {
      const item = fields[key], row = make("div");
      row.append(make("dt",heading), make("dd", item?.value || "Check by eye"));
      if (item) {
        const [x,y] = item.bbox;
        row.append(make("small",Math.round(x/10) + "% across · " + Math.round(y/10) + "% down"));
        const earlier = standard?.[key];
        if (earlier?.state === "candidate" && earlier.value !== item.value) {
          row.append(make("p","Differs from the standard reading of " + earlier.value +
            ". Check both against the original.", "exception"));
        }
      }
      list.append(row);
    }
    box.append(list);
    if (!fields.drawing_id && !fields.revision) {
      box.append(make("p", result.outcome === "uncertain_text" ?
        "The text layer is uncertain. Inspect the original title block." :
        "No clear labelled cells were found. Inspect the original title block.", "exception"));
    }
    const fingerprint = make("dl");
    fingerprint.append(make("dt","Source SHA-256"),make("dd",source.sha256));
    box.append(make("p",result.warning,"edit"),fingerprint);
    panel.append(box);
  }
  function displayFigures(panel, result) {
    const source = result.source_document, items = result.figures;
    const where = ([x,y]) => x/10 + "% across · " + y/10 + "% down";
    const ready = Boolean(zoomSource?.sha && zoomSource.references &&
      zoomSource.body.page === source.page && zoomSource.body.digest === source.sha256);
    const matches = ready ? corresponding(items) : [];
    panel.replaceChildren(make("h2","Bridge dimension suggestions"),
      make("p","Source PDF page " + source.page + " of " + source.pages + " · embedded text only"),
      make("p",result.warning,"edit"));
    if (!items.length) {
      const message = {
        uncertain_text:"The text layer is too dense or uncertain.",
        uncertain_units:"Check the sheet units and any exceptions.",
        no_text:"No embedded text was found. Try Read drawing with OCR.",
        ambiguous:"The readings are crowded or ambiguous."
      }[result.outcome] || "No supported span, section width or clearance note was found.";
      panel.append(make("p",message + " Inspect the original drawing.","exception"));
    } else {
      const note = items.find(v => v.unit_note)?.unit_note;
      const intro = make("div",undefined,"source");
      intro.append(make("strong",items.length + (items.length === 1 ? " figure" : " figures") +
        " to verify from the top left"));
      if (note) intro.append(make("p","Sheet note · " + note.raw), make("small",where(note.bbox)));
      panel.append(intro);
      for (const [i, item] of items.entries()) {
        const block = make("div",undefined,"source");
        const amount = item.unit_basis === "sheet_note"
          ? item.raw + " " + (item.printed_unit || item.unit_note?.unit || "· check unit")
          : item.raw;
        block.append(row(make("strong",item.label),make("span",amount,"flag")));
        block.append(make("small",join([where(item.bbox),
          item.unit_basis === "sheet_note" ? "Unit from sheet note" : "Printed unit",
          item.printed_unit === "m" ? item.value_mm + " mm" : "",
          item.duplicate_print ? "Repeated print · check both layers against the original" : "",
          item.translucent_text ? "Translucent text · verify the visible layer" : "",
          item.mixed_text ? "Hidden text elsewhere on page · verify the complete visible note" : "",
          item.text_rotation === 180 ? "Inverted text" : item.text_rotation ? "Vertical text" : ""])));
        if (matches[i] && Number(item.value_mm) !== Number(matches[i].value)) {
          block.append(make("p","Read drawing returned " + matches[i].value +
            " mm here. Check both values and units on the original.","exception"));
        }
        if (ready) block.append(locator({page:1,bbox:item.bbox},item.label + " · " + amount));
        panel.append(block);
      }
    }
    panel.append(make("p","Source SHA-256 " + source.sha256,"hash"));
  }
  async function checkSource(action) {
    if (active || get("mode").value !== "extract") return;
    const id = generation, panel = get(action + "-results"), title = action === "title";
    const subject = title ? "PDF title" : "Bridge dimensions";
    compareDetails(zoomSource,action,undefined);
    busy(true);
    panel.hidden = false;
    panel.replaceChildren(make("h2","Checking " + (title ? "PDF title" : "bridge dimensions") + "…"));
    try {
      if (!get("source-page").value) throw new Error("Enter one PDF page number, counting covers.");
      const payload = await localInputs("extract");
      if (id !== generation) return;
      const prior = zoomSource?.body || pdfPin;
      if (prior && (prior.file !== payload.file || prior.page !== payload.page)) {
        throw new Error("Select the original PDF and page again.");
      }
      if (prior?.digest) payload.digest = prior.digest;
      const result = await (await post(action, payload)).json();
      if (id !== generation) return;
      const src = result.source_document;
      const kind = title ? "source_title_review" : "source_dimension_review";
      if (result.kind !== kind || result.review_required !== true ||
          src?.page !== payload.page || !src.sha256 || (payload.digest && payload.digest !== src.sha256)) {
        throw new Error("Could not verify the PDF page. Choose the original file again.");
      }
      if (prior) prior.digest = src.sha256;
      pdfPin = {...payload,digest:src.sha256};
      if (title) displayTitle(panel, result, zoomSource?.fields);
      else displayFigures(panel, result);
      compareDetails(zoomSource,action,result);
    } catch (e) {
      if (id === generation) compareDetails(zoomSource,action,null);
      if (id === generation) panel.replaceChildren(make("h2",subject + " unavailable"),make("p",e.message,"exception"));
    } finally {
      busy(false);
    }
  }
  get("title-read").addEventListener("click",()=>checkSource("title"));
  get("figures-read").addEventListener("click",()=>checkSource("figures"));
  get("archive-read").addEventListener("click",()=>archiveCheck());
  async function archiveCheck() {
    const source = zoomSource, panel = get("archive-results");
    if (active || !source?.body || get("mode").value !== "extract") return;
    const body = source.body, id = generation;
    busy(true);
    panel.replaceChildren(make("p","Looking for archive marks…"));
    try {
      const result = await (await post("archive", body)).json();
      if (id !== generation || source !== zoomSource) return;
      if (result.kind !== "archive_marks" || !matchesSheet(source,result)) {
        throw new Error("Could not verify this working sheet. Choose the original file again.");
      }
      rememberSheet(source,result);
      const hit = result.footer || result.stamp || result.wording;
      panel.replaceChildren();
      if (source.failure) {
        const original = result.source_document;
        panel.append(make("p","Separate archive check. The standard read failed and no CSV is available.","exception"));
        if (original) panel.append(make("p","Source page " + original.page + " of " + original.pages +
          " · Original SHA-256 " + original.sha256,"hash"));
        panel.append(make("p","Sheet SHA-256 " + result.sha256,"hash"));
      }
      if (hit) {
        const title = result.footer ? "ProjectWise footer" :
          result.wording ? "Possible record wording" : "Possible stamp wording";
        const heading = make("strong",title);
        panel.append(result.issues.includes("check_render_limit") ? heading : row(heading,locator(hit,title)),make("p",hit.source_text),
          make("p",result.footer ?
            "Compare this file reference with the register and title. Stamp search skipped." :
            result.wording ? "Check the wording, issue panel and qualifications on the original. A label can be covered or superseded. Full scan search skipped." :
            "Read the full stamp and surrounding notes. Wording alone cannot confirm as-built status."));
        if (result.issues.includes("check_record_basis")) {
          panel.append(make("p","Read the qualification with this wording. Check who supplied the information and whether a site survey took place.","exception"));
          if (hit.note_bbox) panel.append(locator({...hit,bbox:hit.note_bbox},"Full qualification"));
        }
        if (result.issues.some(k=>["check_status_options","check_preliminary","check_superseded",
          "check_void","check_cancelled","check_withdrawn","check_obsolete"].includes(k))) {
          panel.append(make("p","Other status wording or choices appear on this sheet. Verify the issued version and look for cancellations.","exception"));
        }
      }
      if (result.number) {
        const other = {...result.number,bbox:result.number.repeat_bbox};
        const crops = result.issues.some(k=>["plot_titles_only","plot_crops_only"].includes(k));
        panel.append(make("strong","Possible drawing number"),make("p",result.number.source_text));
        if (crops) {
          panel.append(make("p","Check the top left and bottom right of the original. The full sheet exceeds the preview limits."));
        } else {
          panel.append(row(make("span","Heading"),locator(result.number,"Number under heading")),
            row(make("span","Repeated below"),locator(other,"Repeated number")));
        }
        if (result.revision_lead) {
          panel.append(make("p","Possible revision " + result.revision_lead.source_text +
            " · check the Rev cell beside the lower number and confirm the issue history."));
          if (!crops) panel.append(locator(result.revision_lead,"Revision cell"));
        }
        const span = result.main_span_lead;
        if (span) {
          panel.append(make("strong","Possible main span · " + span.printed_value),
            make("p",span.source_text),
            make("p",span.context === "note" ? "Check the note at the top right." : "Check the title at the bottom right."),
            make("p","This may describe a proposed option. Confirm the span definition and issued drawing before use.","exception"));
          if (!crops) panel.append(locator({...span,bbox:span.line_bbox},"Full span wording"));
        }
        panel.append(make("p","Check both copies and the issued register." +
          (result.issues.includes("stamp_not_checked") ? " Stamp search skipped." : "")));
      } else if (!hit && result.inset) {
        const [w,h] = result.inset.source_pixels;
        panel.append(make("strong","Embedded drawing · " + w + " × " + h + " pixels"));
        if (result.caption) panel.append(row(make("p",result.caption.source_text),
          locator(result.caption,"Possible bridge caption")));
        for (const lead of result.printed_leads || []) {
          panel.append(row(make("p",lead.source_text),
            locator({...lead,bbox:lead.label_bbox},"Printed width and unit")));
        }
        if (result.figure_note) {
          const note = result.figure_note;
          panel.append(make("p","Turn " + (360 - note.rotate_ccw) + "° clockwise. Verify the unit note and both tick marks for each figure. Check the component and survey date."),
            row(make("strong",note.source_text),locator(note,"Local unit note")));
          for (const fig of result.figure_leads) {
            panel.append(row(make("p",fig.source_text + " mm · unassigned"),
              locator({...fig,bbox:fig.line_bbox},"Dimension line")));
          }
          if (!result.figure_leads.length) panel.append(make("p","No clear figure. Read the original."));
          if (result.issues.includes("inset_conflict")) {
            panel.append(make("p","Conflicting figures withheld. Inspect the original.","exception"));
          }
        } else if (result.issues.includes("check_orientation")) {
          panel.append(make("p","The embedded image may be sideways. Choose a possible title corner, then read the selected area. Neither orientation has been verified."));
          for (const corner of result.inset.corners || []) {
            const note = "Try " + (360 - corner.rotate_ccw) + "° clockwise";
            panel.append(row(make("span",note),locator(corner,note)));
          }
        } else if (result.printed_leads?.length) {
          panel.append(make("p","Check the decimal point and the two ends of each width. It may describe an approach path or only part of the deck."));
        } else {
          panel.append(make("p","No clear width. Check the original or request a larger copy."));
        }
        panel.append(make("p","Stamp search skipped on this small drawing."));
      } else if (!hit) {
        if (result.issues.includes("stamp_not_checked") && !result.issues.includes("ocr_unavailable")) {
          panel.append(make("p","No clear reference. Check the standard result for status text. Framed stamp search skipped. Inspect the original."));
        } else if (result.issues.includes("ocr_unavailable")) {
          panel.append(make("p","No matching footer."));
        } else if (!result.issues.includes("ocr_time_limit")) {
          panel.append(make("p","No clear reading. A file number or stamp may still be present. Check the original."));
        }
      }
      if (result.issues.includes("ocr_time_limit")) {
        panel.append(make("p","The archive check ran out of time. Check the original or retry on its own.","exception"));
      }
      if (result.issues.includes("check_render_limit")) {
        panel.append(make("p","Text only. The sheet exceeds rendering limits here. Image check incomplete. Open the original PDF.","exception"));
      }
      if (result.issues.includes("plot_titles_only")) {
        panel.append(make("p","Only the two title areas were eligible for OCR. Check status and dimensions on the original plot.","exception"));
      }
      if (result.issues.includes("plot_crops_only")) {
        panel.append(make("p","Only small title and note areas were eligible for OCR. Check the full plot for status and dimensions.","exception"));
      }
      if (result.issues.includes("stamp_search_limit")) {
        panel.append(make("p","Too much linework to finish checking stamp frames. Check the original.","exception"));
      }
      if (result.issues.includes("ocr_unavailable")) {
        panel.append(make("p","Install the OCR extra to check scanned print.","exception"));
      }
      if (result.issues.includes("inset_search_limit") || (result.inset && result.issues.includes("ocr_time_limit"))) {
        panel.append(make("p","Some of the small drawing could not be checked. Inspect the original.","exception"));
      }
      panel.append(make("p","For visual review only. The standard result, CSV and assurance checks stay unchanged.","quiet"));
    } catch (e) {
      if (id === generation && source === zoomSource) panel.replaceChildren(make("p",e.message,"exception"));
    } finally {
      busy(false);
    }
  }
  async function run(sample = null) {
    if (active) return;
    const requestId = resetView(), mode = get("mode").value;
    const both = !sample && mode === "extract" && get("also-bridge").checked;
    const archive = !sample && mode === "extract" && get("also-archive").checked;
    const details = !sample && mode === "extract" && get("also-details").checked;
    let followUp = null;
    busy(true);
    message("Checking the documents…", "Reading the source on this computer. Scans can take a few seconds.");
    try {
      const sampleURL = "/api/assurance/title-example/" + sample;
      let body;
      if (mode === "extract" && Object.hasOwn(examples, sample)) {
        get("single").reset();
        const sheet = await fetch(sampleURL);
        if (!sheet.ok) throw new Error("The fictional drawing could not be loaded.");
        body = {pdf_base64:await pdfBytes(await sheet.blob())};
      } else {
        body = mode === "demo" ? {case:selected, stage} : await localInputs(mode);
      }
      if (requestId !== generation) return;
      if (mode === "extract") {
        zoomSource = {body, example:sample};
        get("zoom-page").max = body.file ? "1" : "12";
      }
      if (mode === "extract") followUp = zoomSource;
      const response = await post(mode === "extract" ? "extract" : "review", body);
      const result = await response.json();
      if (requestId !== generation) return;
      get("message").hidden = true;
      if (mode === "extract") {
        if (!matchesSheet(zoomSource,result)) {
          zoomSource = null;
          throw new Error("Could not verify the selected drawing. Choose the original file again.");
        }
        rememberSheet(zoomSource,result);
        zoomSource.fields = result.fields;
        zoomSource.count = result.dimensions?.length ?? 0;
        zoomSource.references = [];
        zoomSource.turns = new Map();
        for (const {page, problem} of result.problems) {
          if (problem === "check_turn_clockwise") zoomSource.turns.set(page, 90);
          if (problem === "check_turn_anticlockwise") zoomSource.turns.set(page, 270);
        }
        get("zoom-area").hidden = false;
        get("trace").hidden = false;
        get("trace-note").textContent = result.limitations[0];
        get("sources").replaceChildren(drawSource(result, true));
        if (result.dimensions?.length) {
          lastRequest = body;
          zoomSource.reviewDigest = response.headers.get("X-Dimensions-SHA256");
          get("dimension-export").hidden = false;
          const count = result.dimensions.length;
          get("dimensions-message").textContent = count + (count === 1 ? " figure" : " figures") +
            " for manual review. The CSV must match these readings and warnings. Images are excluded.";
        }
        if (sample) {
          const link = make("a", "Open the fictional " + examples[sample] + " ↗", "file-link");
          link.href = sampleURL;
          link.target = "_blank";
          link.rel = "noopener";
          get("sources").append(link);
        }
      } else {
        drawReview(result);
        lastRequest = body;
      }
    } catch (e) {
      if (requestId === generation) {
        const source = zoomSource;
        resetView();
        zoomSource = source;
        get("zoom-area").hidden = !source;
        message("Review unavailable", e.message, true);
        if (source) {
          source.failure = e.message || "Standard read failed.";
          delete source.fields;
          delete source.count;
          delete source.references;
        }
      }
    } finally {
      busy(false);
    }
    if (!followUp || followUp !== zoomSource) return;
    if (details) {
      followUp.checks = {};
      followUp.disagreements = new Set();
      if (followUp.body.file) {
        await checkSource("title");
        if (followUp !== zoomSource) return;
        await checkSource("figures");
        if (followUp !== zoomSource) return;
      }
      await checkWidths();
      if (followUp !== zoomSource) return;
    }
    if (both) await crossCheck();
    if (archive && followUp === zoomSource) {
      get("archive-panel").open = true;
      await archiveCheck();
    }
  }
  async function download(kind) {
    if (!lastRequest || active) return;
    const single = kind === "dimensions";
    if (single !== (get("mode").value === "extract")) return;
    const status = get(single ? "dimensions-message" : "export-message");
    const id = generation;
    busy(true);
    status.classList.remove("error");
    status.textContent = "Rechecking the input documents…";
    try {
      const blob = await (await post(kind,lastRequest)).blob();
      if (id !== generation) return;
      const a = make("a");
      a.href = URL.createObjectURL(blob);
      a.download = single ? (lastRequest.file ? "drawing-page-" + lastRequest.page + "-dimensions.csv" : "drawing-dimensions.csv") :
        (lastRequest.case ? selected + "-" + stage : "assurance") + "-" + outputs[kind];
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      status.textContent = "Prepared " + a.download;
    } catch (e) {
      status.classList.add("error");
      status.textContent = e.message;
    } finally { busy(false); }
  }
  function demo(which, version) {
    if (active) return;
    selected = which;
    stage = version;
    for (const [id, state] of Object.entries({grid:which === "substation",road:which === "highways",
      first:version === "first",revised:version === "revised"})) {
      get(id).setAttribute("aria-pressed",String(state));
    }
    get("case-note").textContent = which === "substation"
      ? "Surface repair only. Check the plinth width, drawing revision, survey and inspection tag."
      : "Compare the repaired extent with the authorised extension. Check all three evidence records.";
    get("inputs").href = "/api/assurance/examples/" + which + "/" + version;
    return run();
  }
  function changeMode() {
    const mode = get("mode").value;
    resetView();
    for (const k of modes) get(k + "-inputs").hidden = k !== mode;
    for (const k of ["single","package"]) get(k).reset();
    get("clear").hidden = mode === "demo";
    if (mode === "demo") return demo(selected, stage);
    message(mode === "own" ? "Choose the owner’s records" : "Inspect a drawing",
      "Only use approved documents. Review happens on this computer. Files are not sent to a public service.");
  }
  get("mode").addEventListener("change",changeMode);
  get("clear").addEventListener("click",changeMode);
  get("source-page").addEventListener("input", resetView);
  for (const id of ["single","package"]) {
    get(id).addEventListener("submit",e => {e.preventDefault(); return run();});
    get(id).addEventListener("change",e => {
      if (["also-bridge","also-archive","also-details"].some(id=>e.target === get(id))) return;
      resetView();
      message("Inputs changed", "Run a new check to review these files.");
    });
  }
  for (const k of Object.keys(examples)) get("try-" + k).addEventListener("click",()=>run(k));
  get("dimensions").addEventListener("click",()=>download("dimensions"));
  get("grid").addEventListener("click",()=>demo("substation",stage));
  get("road").addEventListener("click",()=>demo("highways",stage));
  get("first").addEventListener("click",()=>demo(selected,"first"));
  get("revised").addEventListener("click",()=>demo(selected,"revised"));
  for (const k of Object.keys(outputs)) get(k).addEventListener("click",()=>download(k));
  get("mode").value = "demo";
  changeMode();
})();
