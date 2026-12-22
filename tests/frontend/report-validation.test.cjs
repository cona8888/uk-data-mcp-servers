/* Synthetic DOM harness: tests the actual validation code, not browser rendering. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../src/uk_data_mcp/web/app.js"), "utf8");
const parameters = ["effective_stress_friction_angle_deg", "undrained_shear_strength_kPa",
  "soil_stiffness_MPa", "permeability_m_per_s", "design_groundwater_level_mAOD",
  "allowable_bearing_pressure_kPa", "buried_utility_clearance_m"];
function fixture() {
  return {
    kind: "geotechnical_desk_study", schema_version: "1.0", status: "ok",
    generated_at_utc: "2026-10-29T00:00:00Z", project: { project_name: "Synthetic study" },
    site: { latitude: 52.45, longitude: -1.93, nation: "England", radius_km: 1 }, summary: {},
    evidence: [{ id: "q1", tool: "bgs_features", status: "ok", arguments: {},
      result: { status: "ok", data: [], warnings: [], provenance: [] } }],
    investigations: [{ id: "i1", review: { status: "unreviewed", notes: "" }, evidence_ids: ["q1"], links: [] }],
    gaps: [{ id: "g1", title: "Review", reason: "Synthetic", status: "open", notes: "", actions: [], evidence_ids: ["q1"] }],
    groundwater: [{ evidence_id: "q1", readings: [], warnings: [] }],
    design_parameters: Object.fromEntries(parameters.map(key => [key, { value: null }])),
    warnings: [], omitted_queries: [],
  };
}
function harness(reply) {
  const calls = [];
  const nodes = new Map();
  const document = {
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, { addEventListener() {}, querySelectorAll() { return []; } });
      return nodes.get(id);
    },
    querySelectorAll() { return []; },
  };
  const window = { addEventListener() {} };
  const context = vm.createContext({ document, window, URL, console,
    fetch: async (url, options) => {
      calls.push({ url, options });
      return reply ? reply(url, options) : { ok: true, json: async () => JSON.parse(options.body) };
    },
  });
  vm.runInContext(source, context, { timeout: 1000 });
  return { api: window.Groundwork, calls };
}

test("loading the application does not fetch providers or a saved workspace", () => {
  const { api, calls } = harness();
  assert.equal(calls.length, 0);
  assert.equal(api.getReport(), null);
});

// Exercise the packaged UI handlers in memory, without starting a web browser
// or making network calls. Missing/renamed static IDs must fail these tests.
function workspaceHarness() {
  const ui = fs.readFileSync(path.join(__dirname, "../../src/uk_data_mcp/web/index.html"), "utf8");
  const demo = fs.readFileSync(path.join(__dirname, "../../src/uk_data_mcp/demo_groundwork_1_1.json"), "utf8");
  const calls = [];
  const downloads = [];
  const node = (tag = "div") => ({
    tag, children: [], handlers: {}, textContent: "", options: [], value: "", hidden: false,
    addEventListener(type, handler) { this.handlers[type] = handler; },
    setAttribute(key, value) { this[key] = value; },
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
    querySelectorAll() { return []; },
    classList: { toggle() {}, remove() {} },
    elements: { namedItem() { return null; } },
    focus() { this.focused = true; },
    click() { if (this.download) downloads.push(this.download); },
    remove() {},
  });
  const ids = new Map([...ui.matchAll(/\bid="([^"]+)"/g)].map(m => [m[1], node()]));
  const get = id => { assert.ok(ids.has(id), "Missing element " + id); return ids.get(id); };
  const document = { getElementById: get, createElement: node, querySelectorAll: () => [], body: node("body") };
  const window = { addEventListener() {}, confirm: () => true };
  const context = vm.createContext({
    window, document, URL, Blob, console, setTimeout: (fn) => fn(),
    fetch: async (url, options) => {
      calls.push(url);
      if (url === "/api/demo") return { ok: true, json: async () => JSON.parse(demo) };
      const study = JSON.parse(options.body);
      if (study.investigations[0].depth_m === 123456)
        return { ok: false, json: async () => ({error: "Evidence mismatch"}) };
      if (url === "/api/validate-report") return { ok: true, json: async () => study };
      if (url.startsWith("/api/export/")) return { ok: true, blob: async () => new Blob(["export"]) };
      assert.fail("Unexpected request " + url);
    },
  });
  vm.runInContext(source, context, { timeout: 1000 });
  const all = root => [root, ...(root.children || []).flatMap(all)];
  const text = id => all(get(id)).map(n => n.textContent).join(" ");
  return {api: window.Groundwork, get, calls, downloads, all, text};
}

test("Birmingham demo renders nearby records, provisional seasons and filtered candidates", async () => {
  const {api, get, text, calls} = workspaceHarness();
  await get("load-demo").handlers.click();
  assert.ok(api.getReport(), text("notice"));
  assert.deepEqual(calls, ["/api/demo", "/api/validate-report"]);
  assert.match(text("proximity-summary"), /168.7 m/);
  assert.match(text("proximity-summary"), /6 added/);
  assert.match(text("groundwater-context"), /200.7 m/);
  assert.match(text("groundwater-context"), /Unchecked · 129.14–129.38 mAOD/);
  assert.match(text("groundwater-context"), /Aquifer unconfirmed/);
  assert.match(text("groundwater-context"), /Winter/);
  assert.match(text("groundwater-context"), /2026-03, 2026-04, 2026-12/);
  assert.equal(get("candidate-body").children.length, 9);
  get("candidate-radius").value = "close";
  get("candidate-radius").handlers.change();
  assert.match(text("candidate-results"), /0 of 9/);
});

test("GI decisions require a note and reopen when that note is erased", async () => {
  const {api, get, all, text} = workspaceHarness();
  await get("load-demo").handlers.click();
  const controls = all(get("gap-list").children[0]);
  const select = controls.find(n => n.tag === "select");
  const notes = controls.find(n => n.tag === "textarea");
  const task = api.getReport().gaps[0];
  select.value = "closed";
  select.handlers.change();
  assert.equal(task.status, "open");
  assert.equal(notes.focused, true);
  assert.match(text("notice"), /review note/);
  notes.value = "Drawing reviewed by the project engineer";
  notes.handlers.input();
  select.value = "closed";
  select.handlers.change();
  assert.equal(task.status, "closed");
  notes.value = " ";
  notes.handlers.input();
  assert.equal(task.status, "in_progress");
});

test("all downloads go through local checks and a rejected edit keeps the previous study", async () => {
  const {api, get, calls, downloads, text} = workspaceHarness();
  await get("load-demo").handlers.click();
  for (const id of ["download-workspace", "export-report", "export-investigations", "export-gaps"])
    await get(id).handlers.click();
  assert.deepEqual(calls.slice(-4), ["/api/validate-report", "/api/export/report", "/api/export/investigations", "/api/export/gaps"]);
  assert.equal(downloads.length, 4, text("notice"));
  const saved = api.getReport();
  const altered = JSON.parse(JSON.stringify(saved));
  altered.investigations[0].depth_m = 123456;
  get("workspace-file").files = [{size: 1000, text: async () => JSON.stringify(altered)}];
  await get("workspace-file").handlers.change();
  assert.equal(api.getReport(), saved);
  assert.match(text("notice"), /Evidence mismatch/);
  saved.investigations[0].depth_m = 123456;
  await get("download-workspace").handlers.click();
  assert.equal(downloads.length, 4);
  assert.match(text("notice"), /Evidence mismatch/);
});

test("raw JSON is kept intact for duplicate-key validation by the local service", async () => {
  const {api, calls} = harness(() => ({ok:false, json:async () => ({error:"Duplicate JSON keys"})}));
  const raw = '{"kind":1,"kind":2}';
  await assert.rejects(api.validateWorkspace(raw), /Duplicate/);
  assert.equal(calls[0].options.body, raw);
});
test("valid synthetic source and human notes are retained by preflight", () => {
  const { api } = harness();
  const report = fixture();
  report.investigations[0].review.notes = "Human review, not a source measurement";
  assert.equal(api.validateReport(report), report);
});
for (const [name, change] of [
  ["coordinates", r => { r.site.latitude = 999; }],
  ["outer/result disagreement", r => { r.evidence[0].result.status = "error"; }],
  ["error payload under success", r => { r.evidence[0].result.error = { message: "Failed" }; }],
  ["investigation reference", r => { r.investigations[0].evidence_ids = ["missing"]; }],
  ["gap reference", r => { r.gaps[0].evidence_ids = ["missing"]; }],
  ["groundwater reference", r => { r.groundwater[0].evidence_id = "missing"; }],
  ["non-finite measurement", r => { r.groundwater[0].readings = [{ value: Infinity }]; }],
]) {
  test(`preflight rejects invalid ${name}`, () => {
    const { api, calls } = harness();
    const report = fixture(); change(report);
    assert.throws(() => api.validateReport(report));
    assert.equal(calls.length, 0);
    assert.equal(api.getReport(), null);
  });
}
test("workspace validation uses the local authoritative endpoint and returned summary", async () => {
  const { api, calls } = harness((_url, options) => {
    const report = JSON.parse(options.body);
    report.summary = { query_count: 1, investigation_count: 1, open_gap_count: 1 };
    return { ok: true, json: async () => report };
  });
  const result = await api.validateWorkspace(fixture());
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "/api/validate-report");
  assert.equal(calls[0].options.method, "POST");
  assert.equal(result.summary.query_count, 1);
  assert.equal(api.getReport(), null); // validation alone cannot replace the active workspace
});
test("backend semantic rejection cannot install a workspace", async () => {
  const { api } = harness(() => ({ ok: false, status: 400, json: async () => ({ error: "Invalid timestamp" }) }));
  const report = fixture(); report.generated_at_utc = "not-a-date";
  await assert.rejects(api.validateWorkspace(report), /Invalid timestamp/);
  assert.equal(api.getReport(), null);
});
test("backend output is checked again before use", async () => {
  const { api } = harness(() => {
    const report = fixture(); report.evidence[0].result.status = "error";
    return { ok: true, json: async () => report };
  });
  await assert.rejects(api.validateWorkspace(fixture()));
  assert.equal(api.getReport(), null);
});
