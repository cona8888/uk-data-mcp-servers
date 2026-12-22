/* Offline asset review. Untrusted values enter the DOM as text only. */
(() => {
  "use strict";
  const get = id => document.getElementById(id);
  const roles = ["issued", "returned", "inspection", "survey", "test_certificate", "photo_record"];
  const modes = ["demo", "own", "extract"];
  const outputs = { report: "report.html", queries: "queries.csv", evidence: "evidence.json" };
  const MiB = 1024 * 1024;
  let selected = "substation", stage = "first", generation = 0, lastRequest = null, active = false;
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
    lastRequest = null;
    for (const key of ["review", "trace", "exports", "message"]) get(key).hidden = true;
    for (const key of ["stamp", "ref", "headline", "action", "scope", "sources", "summary",
      "differences", "questions", "checks", "trace-note", "export-message", "message"]) {
      get(key).replaceChildren();
    }
    return generation;
  }
  function busy(value) {
    active = value;
    for (const id of ["mode", "first", "revised", "grid", "road", "clear", ...Object.keys(outputs)]) {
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
  function drawSource(doc, expanded) {
    const source = make("details", undefined, "source");
    source.open = expanded;
    source.append(make("summary", join([label(doc.source), doc.fields.asset_id?.value,
      doc.fields.reference?.value, doc.fields.submission_id?.value,
      doc.status === "partial" && "Check original"])));
    for (const p of doc.problems) {
      source.append(make("p", join([label(p.problem), p.page && "Page " + p.page]), "exception"));
    }
    const dl = make("dl");
    for (const [key, item] of Object.entries(doc.fields)) {
      for (const hit of item.occurrences) {
        const evidence = join([hit.raw || "Empty", item.unit && hit.normalised !== null
          && hit.normalised + " " + item.unit, "p." + hit.page + " line " + hit.line,
          item.state !== "candidate" && label(item.state)]);
        dl.append(make("dt", label(key)), make("dd", evidence,
          item.state !== "candidate" ? "exception" : ""));
      }
    }
    for (const hit of doc.callouts || []) {
      dl.append(make("dt", hit.label), make("dd", join([hit.raw,
        "p." + hit.page + " line " + hit.line, "Check manually"])));
    }
    source.append(dl, make("small", "SHA-256 " + doc.sha256, "hash"),
      make("small", doc.parser + " · Verify the original PDF."));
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
      "PDF lines refer to extracted text. Confirm them against the drawing."]);
    get("sources").replaceChildren(...Object.values(report.documents).map(doc => drawSource(doc, false)));
    get("trace").hidden = false;
  }
  async function post(action, payload) {
    const response = await fetch("/api/assurance/" + action, {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)
    });
    if (!response.ok) {
      let problem;
      try { problem = (await response.json()).error; } catch { /* No structured response. */ }
      throw new Error(problem || "Local review failed. Check the server and try again.");
    }
    return response;
  }
  async function pdfBytes(file) {
    if (!file?.size || file.size > 3 * MiB) throw new Error("Choose a non-empty PDF up to 3 MiB.");
    const bytes = new Uint8Array(await file.arrayBuffer());
    let data = "";
    for (let i=0; i<bytes.length; i+=16384) data += String.fromCharCode(...bytes.subarray(i,i+16384));
    return btoa(data);
  }
  async function localInputs(mode) {
    if (mode === "extract") return {pdf_base64:await pdfBytes(get("pdf").files[0])};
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
      if (size > 9 * MiB) throw new Error("All PDFs together must fit within 9 MiB.");
      documents[role] = await pdfBytes(file);
    }
    if (!documents.issued || !documents.returned) throw new Error("Choose both drawings.");
    const decode = async file => new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
    // Send raw JSON text so the server can detect duplicate keys.
    return {order:await decode(order), register_csv:await decode(register), documents};
  }
  async function run() {
    if (active) return;
    const requestId = resetView(), mode = get("mode").value;
    busy(true);
    message("Checking the documents…", "Reading labelled text on this computer.");
    try {
      const body = mode === "demo" ? {case:selected, stage} : await localInputs(mode);
      const result = await (await post(mode === "extract" ? "extract" : "review", body)).json();
      if (requestId !== generation) return;
      get("message").hidden = true;
      if (mode === "extract") {
        get("trace").hidden = false;
        get("trace-note").textContent = result.limitations[0];
        get("sources").replaceChildren(drawSource(result, true));
      } else {
        drawReview(result);
        lastRequest = body;
      }
    } catch (e) {
      if (requestId === generation) {
        resetView();
        message("Review unavailable", e.message, true);
      }
    } finally {
      busy(false);
    }
  }
  async function download(kind) {
    if (!lastRequest || active) return;
    const status = get("export-message");
    const id = generation;
    busy(true);
    status.classList.remove("error");
    status.textContent = "Rechecking the input documents…";
    try {
      const blob = await (await post(kind,lastRequest)).blob();
      if (id !== generation) return;
      const a = make("a");
      a.href = URL.createObjectURL(blob);
      a.download = (lastRequest.case ? selected + "-" + stage : "assurance") + "-" + outputs[kind];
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
  for (const id of ["single","package"]) {
    get(id).addEventListener("submit",e => {e.preventDefault(); return run();});
    get(id).addEventListener("change",() => {
      resetView();
      message("Inputs changed", "Run a new check to review these files.");
    });
  }
  get("grid").addEventListener("click",()=>demo("substation",stage));
  get("road").addEventListener("click",()=>demo("highways",stage));
  get("first").addEventListener("click",()=>demo(selected,"first"));
  get("revised").addEventListener("click",()=>demo(selected,"revised"));
  for (const k of Object.keys(outputs)) get(k).addEventListener("click",()=>download(k));
  get("mode").value = "demo";
  changeMode();
})();
