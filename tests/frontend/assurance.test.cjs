/* Exercise the actual workspace controller with the identifiers from its HTML. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const asset = suffix => fs.readFileSync(path.join(__dirname, "../../src/uk_data_mcp/web/assurance." + suffix), "utf8");
const source = asset("js"), html = asset("html");
const file = content => new Blob([content]);
const receipt = JSON.parse(fs.readFileSync(path.join(__dirname,
  "../../docs/validation/asset-assurance-2026-12-24.json"), "utf8"));
const raw = "<img src=x onerror=bad()>";
const drawing = {
  source:"issued", fields:{asset_id:{value:"P-17", state:"candidate",
    occurrences:[{raw,page:1,line:3}]}}, callouts:[], problems:[], sha256:"abc", parser:"test"
};
function response(body) {
  const run = receipt.runs.find(x => x.case === (body.case || "substation") && x.stage === (body.stage || "first"));
  const details = run.measurements.map(r => ({...r, display:r, sources:["issued p.1"],
    issued_mm:r.issued, register_mm:r.register, returned_mm:r.returned, baseline_comparable:true}));
  return {
    order:{...run, issued_date:"2026-09-08", basis:"Outer faces", return_date:"2026-09-14"},
    example:body.case ? body : null,
    register:{record_ref:"R-1",row:2}, comparisons:details, summary:run, documents:{issued:drawing},
    checks:[{role:"inspection",required:true,status:"missing",reasons:["not supplied"]}],
    queries:run.query_codes.map((code,i) => ({id:"Q"+i,code,reviewer:"Owner",sources:["issued p.1"],
      detail:raw,query:"Check the record"})),
  };
}
const reviewDigest = "c".repeat(64);
async function harness(inspect=drawing, digest=reviewDigest, archiveResult=null, titleResult=null, figuresResult=null, widths=null) {
  const requests = [], downloads = [], faults = [];
  const reviewHeaders = {get:key=>key==="X-Dimensions-SHA256" ? digest : null};
  class Element {
    constructor(tag) {
      this.tag = tag;
      this.children = []; this.attrs = {}; this.handlers = {};
      this.files = []; this.elements = [];
      const set = new Set();
      this.classList = {toggle:(v,on)=>on?set.add(v):set.delete(v),add:v=>set.add(v),
        remove:v=>set.delete(v),contains:v=>set.has(v)};
    }
    set textContent(value) { this.children = [String(value)]; }
    get textContent() { return this.children.map(x=>typeof x==="string"?x:x.textContent).join(" "); }
    set innerHTML(value) { throw new Error("Unexpected HTML injection"); }
    setAttribute(k,v) { this.attrs[k]=v; }
    append(...items) { this.children.push(...items); }
    replaceChildren(...items) { this.children=items; }
    reset() { for (const n of this.elements) { n.files=[]; n.value=""; } }
    remove() {}
    getContext() { return {drawImage(){}, strokeRect(){}}; }
    getBoundingClientRect() { return {left:100,top:50,width:500,height:250}; }
    setPointerCapture() {}
    addEventListener(k,callback) { this.handlers[k]=callback; }
    async emit(k) { assert.ok(!this.disabled); return this.handlers[k]({preventDefault(){}}); }
    click() { return this.tag==="a" ? downloads.push(this.download) : this.emit("click"); }
  }
  const ids = Array.from(html.matchAll(/<([a-z0-9]+)[^>]*\sid="([^"]+)"/g));
  const nodes = Object.fromEntries(ids.map(([,tag,id])=>[id,new Element(tag)]));
  assert.equal(Object.keys(nodes).length,ids.length);
  for (const [,id,body] of html.matchAll(/<form id="([^"]+)"[^>]*>([\s\S]+?)<\/form>/g)) {
    nodes[id].elements=Array.from(body.matchAll(/<input id="([^"]+)"/g),m=>nodes[m[1]]);
  }
  const document = {body:new Element("body"), getElementById:id=>{
    assert.ok(nodes[id],"missing HTML control "+id);return nodes[id];}, createElement:tag=>new Element(tag)};
  const fetch=async (url,options)=>{
    if (url.startsWith("/api/assurance/title-example/")) {
      assert.match(url,/\/(scan|layout|faded)$/);
      return {ok:true,blob:async()=>file(url.split("/").at(-1))};
    }
    const cross = {kind:"bridge_scan_review",overview:"png",sha256:"abc",issues:["check_deskew"],
      manual_checks:[{bbox:[764,230,784,248],rotate_ccw:270,reason:"read_original"}],
      crops:{"764,230,784,248,270":"iVBORw0KGgo1234","45,98,56,119,0":raw},
      title:{drawing_id:raw,revision:"A01",bbox:[900,930,950,983],revision_bbox:[950,930,980,983],format:"components"},
      dimensions:[{printed:"2.4m",value_mm:"2400",bbox:[164,190,180,203],line_bbox:[25,210,250,213],unit_basis:"printed_suffix"},
        {printed:"234",value_mm:"234",bbox:[45,98,56,119],line_bbox:[27,121,78,124],line_type:"leader",
         unit_basis:"general_note",unit_bbox:[608,782,807,795]}]};
    const archive = archiveResult || {kind:"archive_marks",sha256:"abc",issues:["stamp_not_checked"],
      footer:{source_text:raw,bbox:[122,971,181,980],page:1}};
    const isolated = url.match(/^\/api\/assurance\/page\/(\d+)\/(extract|selection|dimensions|bridge|archive|title|figures|widths)$/);
    if (isolated) {
      assert.equal(options.headers["Content-Type"],"application/pdf");
      requests.push({url,...options});
      if (faults.length) return {ok:false, json:async()=>({error:faults.shift()})};
      if (isolated[2] === "title") return {ok:true,json:async()=>titleResult};
      if (isolated[2] === "figures") return {ok:true,json:async()=>figuresResult};
      if (isolated[2] === "widths") return {ok:true,json:async()=>widths};
      const fields = isolated[2]==="selection" ?
        {...JSON.parse(options.headers["X-Drawing-Selection"]),page_count:1,preview_png:"png",sha256:"abc"} : inspect;
      return {ok:true, headers:reviewHeaders, json:async()=>({...(isolated[2]==="bridge"?cross:isolated[2]==="archive"?archive:fields),limitations:["Check"], source_document:{
        page:Number(isolated[1]),pages:64,sha256:"source-fingerprint"}}),blob:async()=>file("export")};
    }
    assert.match(url,/^\/api\/assurance\/(review|extract|selection|report|queries|evidence|dimensions|bridge|archive|widths)$/);
    assert.equal(options.method,"POST");
    const body=JSON.parse(options.body);
    if (url.endsWith("/dimensions")) assert.equal(options.headers["X-Dimensions-SHA256"],reviewDigest);
    else assert.equal(options.headers["X-Dimensions-SHA256"],undefined);
    requests.push({url,body});
    if (faults.length) return {ok:false, json:async()=>({error:faults.shift()})};
    if (url.endsWith("bridge")) return {ok:true,json:async()=>cross};
    if (url.endsWith("archive")) return {ok:true,json:async()=>archive};
    if (url.endsWith("widths")) return {ok:true,json:async()=>widths};
    if (url.endsWith("selection")) {
      return {ok:true,json:async()=>({...body.selection,page_count:2,sha256:"abc",preview_png:"png",enhanced_png:"high",
        readings:[{text:raw,passes:["Contrast"]},{text:"1.80",passes:["Basic contrast"]}],
        issues:["different_readings"]})};
    }
    const result=url.endsWith("extract")?{...inspect,limitations:["Check source"]}:response(body);
    return {ok:true, headers:reviewHeaders, json:async()=>result, blob:async()=>file("example")};
  };
  class Image {
    async decode() { this.naturalWidth=1500; this.naturalHeight=800; }
  }
  vm.runInNewContext(source,{document,fetch,TextDecoder,btoa,Uint8Array,Image,
    URL:{createObjectURL:()=>"blob:test", revokeObjectURL(){}}, setTimeout:fn=>fn()});
  await new Promise(setImmediate);
  assert.equal(nodes.review.hidden,false,nodes.message.textContent);
  const mode=async name=>{nodes.mode.value=name;await nodes.mode.emit("change");};
  return {n:nodes,requests,downloads,mode,faults};
}

function automaticChecks() {
  const source_document={page:7,pages:64,sha256:"source-fingerprint"};
  const title={kind:"source_title_review",review_required:true,source_document,warning:"Check print",
    fields:{drawing_id:{value:raw,bbox:[803,910,912,943]},revision:{value:"P02",bbox:[920,915,956,923]}}};
  const figures={kind:"source_dimension_review",review_required:true,source_document,warning:"Check print",
    figures:[{label:"Footway",raw:"3.00m",value_mm:"3000",bbox:[400,315,420,324]}]};
  const widths={kind:"printed_width_review",review_required:true,sha256:"abc",source_document,
    issues:["check_revision_prefix"],title:{drawing_id:"DR-012",revision:"2",
      bbox:[800,900,910,944],revision_bbox:[921,912,966,952]},
    dimensions:[{label:"Footway width",printed:"3.90m",value_mm:"3900",bbox:[401,315,420,324],context_bbox:[335,300,441,344]}]};
  return {title, figures, widths};
}

test("Automatic comparison keeps independent title and width evidence on the same page",async()=>{
  const {title,figures,widths}=automaticChecks();
  const {n,mode,requests,downloads}=await harness(drawing,reviewDigest,null,title,figures,widths);
  await mode("extract");
  n.pdf.files=[file("report")]; n["source-page"].value="7";
  n["also-details"].checked=true;
  await n.single.emit("submit");
  const panel=n["compare-results"];
  assert.deepEqual(requests.slice(-4).map(r=>r.url.split("/").at(-1)),["extract","title","figures","widths"]);
  for (const request of requests.slice(-3)) assert.equal(request.headers["X-Document-SHA256"],"source-fingerprint");
  assert.equal(panel.hidden,false);
  assert.ok(panel.textContent.includes(raw));
  assert.match(panel.textContent,/Revisions differ/);
  assert.match(panel.textContent,/Drawing numbers differ/);
  assert.match(panel.textContent,/3000 mm and visible print returned 3900 mm/);
  assert.match(panel.textContent,/missing letter/);
  assert.equal(n["dimension-export"].hidden,true);
  assert.equal(downloads.length,0);
  widths.title.revision="P02"; widths.dimensions[0].value_mm="3000";
  await n["widths-read"].click();
  assert.match(panel.textContent,/Revisions differ/);
  assert.match(panel.textContent,/3900 mm/);
  n["source-page"].value="6";
  await n["source-page"].emit("input");
  assert.equal(panel.textContent,"");
  assert.equal(panel.hidden,true);
});

test("Automatic comparison keeps an unavailable main read and a mismatched input visible",async()=>{
  const {title,figures,widths}=automaticChecks();
  widths.source_document={...widths.source_document,sha256:"different"};
  const {n,mode,requests,faults}=await harness(drawing,reviewDigest,null,title,figures,widths);
  await mode("extract");
  n.pdf.files=[file("report")]; n["source-page"].value="7"; n["also-details"].checked=true;
  faults.push("Page too large");
  await n.single.emit("submit");
  const panel=n["compare-results"];
  assert.equal(panel.hidden,false);
  assert.match(panel.textContent,/Standard read unavailable/);
  assert.match(panel.textContent,/Visible widths unavailable/);
  assert.doesNotMatch(panel.textContent,/DR-012|3900/);
  assert.equal(requests.at(-1).headers["X-Document-SHA256"],"source-fingerprint");
  assert.match(panel.textContent,/P02/);
  assert.equal(n["dimension-export"].hidden,true);
  await n.clear.click();
  assert.equal(panel.textContent,"");
});

test("Automatic comparison skips PDF-only calls on a raw scan and never runs on a demo",async()=>{
  const {widths}=automaticChecks();
  delete widths.source_document;
  const {n,mode,requests}=await harness(drawing,reviewDigest,null,null,null,widths);
  await mode("extract");
  n.pdf.files=[file("scan")]; n["also-details"].checked=true;
  await n.single.emit("submit");
  assert.deepEqual(requests.slice(-2).map(r=>r.url),["/api/assurance/extract","/api/assurance/widths"]);
  assert.match(n["compare-results"].textContent,/enter a page number/);
  await n["try-faded"].click();
  assert.equal(n["compare-results"].hidden,true);
  assert.equal(requests.filter(r=>r.url.endsWith("widths")).length,1);
});

test("visible widths stay on the selected sheet and outside the CSV",async()=>{
  const widths = {kind:"printed_width_review",review_required:true,sha256:"abc",
    source_document:{page:5,pages:8,sha256:"source-fingerprint"},
    issues:["check_revision_prefix","check_variable_width","check_partial_extent"],
    title:{drawing_id:raw,revision:"0",bbox:[802,940,933,973],revision_bbox:[933,940,964,973]},
    dimensions:[{label:"Section width",printed:"2.50m",value_mm:"2500",bbox:[187,620,213,643],
      context_bbox:[131,612,246,651],chain_bbox:[131,612,683,651]}],
    crops:{"131,612,246,651,0":"iVBORw0KGgo1234","802,940,933,973,0":raw}};
  const main={...drawing,fields:{revision:{value:"P01",state:"candidate",occurrences:[{page:1,raw:"P01",line:1}]}}};
  const {n,mode,requests,downloads}=await harness(main,reviewDigest,null,null,null,widths);
  await mode("extract");
  const panel=n["widths-results"], pdf=file("source");
  n.pdf.files=[pdf]; n["source-page"].value="5";
  await n.single.emit("submit");
  await n["widths-read"].click();
  assert.equal(requests.at(-1).url,"/api/assurance/page/5/widths");
  assert.equal(requests.at(-1).headers["X-Document-SHA256"],"source-fingerprint");
  assert.equal(panel.hidden,false);
  assert.ok(panel.textContent.includes(raw));
  assert.match(panel.textContent,/Read drawing returned P01/);
  assert.match(panel.textContent,/2\.50m \(2500 mm\)/);
  assert.match(panel.textContent,/No value has been calculated/);
  assert.match(panel.textContent,/cover less than the overall arrow/);
  assert.match(panel.textContent,/missing letter/);
  const crops=panel.children.flatMap(c=>c.children||[]).filter(c=>c.tag==="img");
  assert.deepEqual(crops.map(c=>c.src),["data:image/png;base64,iVBORw0KGgo1234"]);
  assert.equal(n["dimension-export"].hidden,true);
  assert.equal(downloads.length,0);
  widths.sha256="different";
  await n["widths-read"].click();
  assert.match(panel.textContent,/Could not verify/);
  assert.doesNotMatch(panel.textContent,/2500/);
  await n["source-page"].emit("input");
  assert.equal(panel.hidden,true);
  n["source-page"].value="";
  delete widths.source_document;
  await n["widths-read"].click();
  assert.equal(requests.at(-1).url,"/api/assurance/widths");
  assert.match(panel.textContent,/Single sheet/);
  await n.clear.click();
  assert.equal(panel.textContent,"");
  assert.equal(panel.hidden,true);
});

test("PDF title check can follow an oversized sheet without making an export",async()=>{
  const title = {kind:"source_title_review",review_required:true,warning:"Inspect the original",fields:{
    drawing_id:{value:raw,bbox:[835,940,931,948]},revision:{value:"R03",bbox:[950,940,970,948]}},
    source_document:{page:17,pages:40,sha256:"source-fingerprint"}};
  const {n,mode,requests,downloads,faults} = await harness(drawing,reviewDigest,null,title);
  await mode("extract");
  const pdf={size:29*1024*1024};
  n.pdf.files=[pdf];
  const before=requests.length, panel=n["title-results"];
  await n["title-read"].emit("click");
  assert.match(panel.textContent,/Enter one PDF page/);
  assert.equal(requests.length,before);
  n["source-page"].value="17";
  faults.push("This page alone exceeds 3 MiB.");
  await n.single.emit("submit");
  await n["title-read"].emit("click");
  assert.equal(requests.at(-1).url,"/api/assurance/page/17/title");
  assert.equal(requests.at(-1).body,pdf);
  assert.equal(panel.hidden,false);
  assert.match(panel.textContent,/Source PDF page 17 of 40/);
  assert.ok(panel.textContent.includes(raw));
  assert.match(panel.textContent,/R03/);
  assert.match(panel.textContent,/Inspect the original/);
  assert.match(n.message.textContent,/exceeds 3 MiB/);
  assert.equal(n["dimension-export"].hidden,true);
  assert.equal(downloads.length,0);
  await n["source-page"].emit("input");
  assert.equal(panel.hidden,true);
  assert.equal(panel.textContent,"");
});

test("Original PDF checks bind to the same page and never create a CSV or show stale values",async()=>{
  const src={page:3,pages:18,sha256:"source-fingerprint"};
  const figures={kind:"source_dimension_review",review_required:true,source_document:src,
    warning:"Check the original and issue",figures:[
      {label:"Minimum freeboard",raw:"740",bbox:[120,253,133,295],value_mm:"740",
        unit_basis:"sheet_note",printed_unit:"mm",text_rotation:270,unit_note:{raw,bbox:[620,921,780,928]}},
      {label:"Minimum clearance envelope",raw:"5.7m",bbox:[400,660,420,669],value_mm:"5700",
        unit_basis:"value",text_rotation:0}
    ]};
  const title={kind:"source_title_review",review_required:true,source_document:{...src},fields:{}};
  const {n,mode,requests,downloads,faults}=await harness(drawing,reviewDigest,null,title,figures);
  await mode("extract");
  const pdf={size:35*1024*1024};
  n.pdf.files=[pdf];
  const panel=n["figures-results"];
  await n["figures-read"].click();
  assert.match(panel.textContent,/Enter one PDF page/);
  n["source-page"].value="3";
  await n["figures-read"].click();
  assert.equal(requests.at(-1).url,"/api/assurance/page/3/figures");
  assert.equal(requests.at(-1).body,pdf);
  assert.match(panel.textContent,/Source PDF page 3 of 18/);
  assert.match(panel.textContent,/Minimum freeboard.*740 mm.*12% across.*Vertical text/);
  assert.match(panel.textContent,/Minimum clearance envelope.*5.7m.*Printed unit/);
  assert.ok(panel.textContent.includes(raw));
  const original = figures.figures;
  figures.figures = [
    {label:"Lane 2 width",raw:"3.65",bbox:[305,872,311,876],value_mm:"3650",
      printed_unit:"m",unit_basis:"sheet_note",duplicate_print:true,text_rotation:0,
      unit_note:{unit:"m",raw:"All dimensions are metres unless otherwise stated.",bbox:[10,700,121,706]}}
  ];
  await n["figures-read"].click();
  assert.match(panel.textContent,/Lane 2 width.*3\.65 m.*Unit from sheet note.*3650 mm.*Repeated print/);
  assert.doesNotMatch(panel.textContent,/3\.65 mm/);
  figures.figures = original;
  assert.doesNotMatch(panel.textContent,/Locate on sheet/);
  assert.equal(n["dimension-export"].hidden,true);
  assert.equal(downloads.length,0);
  await n["title-read"].click();
  assert.equal(requests.at(-1).headers["X-Document-SHA256"],src.sha256);
  src.sha256="changed";
  await n["figures-read"].click();
  assert.match(panel.textContent,/Could not verify/);
  assert.doesNotMatch(panel.textContent,/freeboard/);
  faults.push("The dimension check timed out.");
  await n["figures-read"].click();
  assert.match(panel.textContent,/timed out/);
  await n["source-page"].emit("input");
  assert.equal(panel.hidden,true);
  assert.equal(panel.textContent,"");
  assert.equal(n["title-results"].hidden,true);
});

test("Printed dimensions highlight only unique disagreements on the pinned sheet",async()=>{
  const bbox=[120,253,133,295];
  const value={label:"Minimum freeboard",raw:"740mm",value_mm:"740",bbox,unit_basis:"value"};
  const standard={kind:"unassigned",method:"layout",raw:"7400mm",page:1,value_mm:"7400",bbox,unit_basis:"printed_suffix"};
  const doc={kind:"source_dimension_review",review_required:true,
    source_document:{page:3,pages:64,sha256:"source-fingerprint"},figures:[value],warning:"Check"};
  const {n,mode,requests}=await harness({...drawing,dimensions:[standard]},reviewDigest,null,null,doc);
  await mode("extract");
  n.pdf.files=[{size:22*1024*1024}];
  n["source-page"].value="3";
  await n.single.emit("submit");
  const earlier=n.sources.textContent;
  await n["figures-read"].click();
  const panel=n["figures-results"];
  assert.equal(requests.at(-1).headers["X-Document-SHA256"],"source-fingerprint");
  assert.match(panel.textContent,/Read drawing returned 7400 mm/);
  assert.match(panel.textContent,/Locate on sheet/);
  assert.equal(n.sources.textContent,earlier);
  assert.equal(n["dimension-export"].hidden,false);
  doc.figures=[value,value];
  await n["figures-read"].click();
  assert.doesNotMatch(panel.textContent,/Read drawing returned/);
  doc.figures=[];
  doc.outcome="uncertain_units";
  await n["figures-read"].click();
  assert.match(panel.textContent,/Check the sheet units/);
  assert.doesNotMatch(panel.textContent,/freeboard/);
  assert.equal(n.sources.textContent,earlier);
});

test("PDF title disagreement preserves the standard reading and binds to the same source",async()=>{
  const title = {kind:"source_title_review",review_required:true,warning:"Verify",fields:{
    revision:{value:"R03",bbox:[950,940,970,948]}},
    source_document:{page:17,pages:40,sha256:"source-fingerprint"}};
  const {n,mode,requests} = await harness({...drawing,fields:{
    revision:{value:"03",state:"candidate",occurrences:[]}}},reviewDigest,null,title);
  await mode("extract");
  n.pdf.files=[{size:6*1024*1024}];
  n["source-page"].value="17";
  await n.single.emit("submit");
  const earlier=n.sources.textContent;
  await n["title-read"].emit("click");
  assert.equal(requests.at(-1).headers["X-Document-SHA256"],"source-fingerprint");
  assert.match(n["title-results"].textContent,/Differs from the standard reading of 03/);
  assert.equal(n.sources.textContent,earlier);
  title.source_document.sha256="changed";
  await n["title-read"].emit("click");
  assert.match(n["title-results"].textContent,/Could not verify/);
  assert.doesNotMatch(n["title-results"].textContent,/R03/);
  assert.equal(n.sources.textContent,earlier);
});

test("Both stages show the correct owner decision, issue counts and download paths",async()=>{
  const {n,requests,downloads}=await harness();
  assert.equal(n.headline.textContent,"5 questions to resolve");
  assert.match(n.action.textContent,/200 mm/);
  assert.ok(n.lead.classList.contains("hold"));
  assert.ok(n.questions.textContent.includes(raw));
  assert.equal(n.questions.children.length,5);
  assert.equal(n.inputs.href,"/api/assurance/examples/substation/first");
  await n.revised.click();
  assert.equal(n.headline.textContent,"1 question remains");
  assert.match(n.action.textContent,/register differs/);
  assert.match(n.differences.textContent,/from 2,000 mm to 2,200 mm/);
  await n.road.click();
  assert.equal(n.headline.textContent,"Ready for owner review");
  assert.equal(n.road.attrs["aria-pressed"],"true");
  assert.ok(!n.lead.classList.contains("hold"));
  assert.match(n.action.textContent,/owner still needs to verify/);
  assert.equal(n.inputs.href,"/api/assurance/examples/highways/revised");
  await n.first.click();
  assert.equal(n.questions.children.length,4);
  assert.match(n.action.textContent,/3 m/);
  n.headline.textContent="edited text";
  for(const kind of ["report","queries","evidence"]) {
    await n[kind].click();
    assert.deepEqual(requests.at(-1),{url:"/api/assurance/"+kind,body:{case:"highways",stage:"first"}});
  }
  assert.deepEqual(downloads,["highways-first-report.html","highways-first-queries.csv","highways-first-evidence.json"]);
});

test("Private uploads send exact text and PDF bytes and changing files clears all exports",async()=>{
  const {n,mode,requests,downloads}=await harness();
  await mode("own");
  assert.equal(n.exports.hidden,true);
  assert.equal(n.questions.children.length,0);
  for(const id of ["order","register","issued","returned","photo_record"]) n[id].files=[file(id)];
  await n.package.emit("submit");
  const expected={order:"order",register_csv:"register",documents:{issued:btoa("issued"),
    returned:btoa("returned"),photo_record:btoa("photo_record")}};
  assert.equal(n.review.hidden,false,n.message.textContent);
  assert.equal(n.stamp.textContent,"Local work package");
  assert.deepEqual(requests.at(-1).body,expected);
  await n.queries.click();
  assert.deepEqual(downloads,["assurance-queries.csv"]);
  assert.deepEqual(requests.at(-1).body,expected);
  await n.package.emit("change");
  assert.equal(n.exports.hidden,true);
  assert.equal(n.sources.children.length,0);
  await n.report.click();
  assert.equal(downloads.length,1);
  await n.clear.click();
  assert.equal(n.order.files.length,0);
  assert.equal(n.issued.files.length,0);
});

test("One PDF inspection keeps HTML-like text inert, excludes pack data and handles limits",async()=>{
  const {n,mode,requests}=await harness();
  await mode("extract");
  n.pdf.files=[file("%PDF-1.7")];
  await n.single.emit("submit");
  assert.deepEqual(requests.at(-1),{url:"/api/assurance/extract",body:{pdf_base64:btoa("%PDF-1.7")}});
  assert.equal(n.review.hidden,true);
  assert.equal(n.exports.hidden,true);
  assert.equal(n.trace.hidden,false,n.message.textContent);
  assert.ok(n.sources.textContent.includes(raw));
  assert.match(n.sources.textContent,/p.1 line 3/);
  n.pdf.files=[{size:3*1024*1024+1}];
  const count=requests.length;
  await n.single.emit("submit");
  assert.equal(requests.length,count);
  assert.equal(n.trace.hidden,true);
  assert.match(n.message.textContent,/3 MiB/);
  await mode("demo");
  assert.equal(n.pdf.files.length,0);
  assert.equal(n.review.hidden,false);
});

test("One page of a large PDF keeps its source through an area check and export",async()=>{
  const {n,mode,requests,downloads}=await harness({...drawing,dimensions:[
    {page:1,kind:"width",label:"Width",raw:"2 m",value_mm:"2000"}]});
  await mode("extract");
  const pdf={size:48*1024*1024};
  n.pdf.files=[pdf];
  n["source-page"].value="36";
  await n.single.emit("submit");
  assert.equal(n.trace.hidden,false,n.message.textContent);
  assert.equal(requests.at(-1).url,"/api/assurance/page/36/extract");
  assert.equal(requests.at(-1).body,pdf);
  assert.match(n.sources.textContent,/Source PDF page 36 of 64/);
  assert.match(n.sources.textContent,/source-fingerprint/);
  assert.equal(n["zoom-page"].max,"1");
  await n["zoom-open"].click();
  assert.match(n["zoom-caption"].textContent,/Source PDF page 36/);
  assert.equal(requests.at(-1).url,"/api/assurance/page/36/selection");
  assert.equal(requests.at(-1).headers["X-Drawing-Selection"],'{"page":1}');
  await n.dimensions.click();
  assert.equal(requests.at(-1).url,"/api/assurance/page/36/dimensions");
  assert.equal(requests.at(-1).headers["X-Dimensions-SHA256"],reviewDigest);
  assert.equal(requests.at(-1).headers["X-Document-SHA256"],"source-fingerprint");
  assert.equal(requests.at(-1).body,pdf);
  assert.equal(requests.at(-1).headers["X-Drawing-Selection"],undefined);
  assert.deepEqual(downloads,["drawing-page-36-dimensions.csv"]);
  n["source-page"].value="35";
  await n["source-page"].emit("input");
  assert.equal(n["dimension-export"].hidden,true);
  assert.equal(n["zoom-area"].hidden,true);
  const count=requests.length;
  n["source-page"].value="0";
  await n.single.emit("submit");
  assert.match(n.message.textContent,/1 to 500/);
  n["source-page"].value="2";
  n.pdf.files=[{size:48*1024*1024+1}];
  await n.single.emit("submit");
  assert.match(n.message.textContent,/48 MiB/);
  assert.equal(requests.length,count);
  await n["try-faded"].click();
  assert.equal(n["source-page"].value,"");
  assert.equal(requests.at(-1).url,"/api/assurance/extract");
});

test("Server errors discard stale results, release controls and never trigger downloads",async()=>{
  const {n,faults,downloads}=await harness();
  faults.push("Check the asset ID");
  await n.revised.click();
  assert.match(n.message.textContent,/Check the asset ID/);
  assert.equal(n.review.hidden,true);
  assert.equal(n.exports.hidden,true);
  assert.equal(n.results.attrs["aria-busy"],"false");
  assert.equal(n.mode.disabled,false);
  await n.first.click();
  faults.push("Cannot regenerate");
  await n.evidence.click();
  assert.equal(downloads.length,0);
  assert.match(n["export-message"].textContent,/Cannot regenerate/);
});

test("OCR shows the page, source crop and review limits without trusting arbitrary images",async()=>{
  const item = src => ({state:"candidate",value:"RW-5123",occurrences:[
    {raw:"RW-5123",page:1,line:null,method:"ocr",confidence:82,bbox:[825,901,908,924],preview_png:src}
  ]});
  const {n,mode}=await harness({...drawing,problems:[{problem:"verify_title_block",page:1}],
    fields:{drawing_id:item("iVBORw0KGgoAAA=="),revision:item("https://invalid.example/") }});
  await mode("extract");
  n.pdf.files=[file("synthetic TIFF")];
  await n.single.emit("submit");
  assert.match(n.sources.textContent,/OCR.*recognition score 82\/100/);
  assert.match(n.sources.textContent,/across 82.5%/);
  assert.match(n.sources.textContent,/keep the review open/);
  assert.doesNotMatch(n.sources.textContent,/line null|invalid\.example/);
  function images(node) {
    if (node.tag==="img") return [node];
    return (node.children || []).flatMap(images);
  }
  const imgs=images(n.sources);
  assert.equal(imgs.length,1);
  assert.ok(imgs[0].src.startsWith("data:image/png;base64,"));
  assert.match(imgs[0].alt,/Drawing id highlighted on page 1/);
  await n.clear.click();
  assert.equal(images(n.sources).length,0);
});

test("Stamp notes, issue conflicts and transformations stay with the reading",async()=>{
  const mark={raw:"AS BUILT",page:1,method:"ocr",confidence:92,
    label:"Qualified as-built mark",bbox:[754,610,827,631],
    contrast_adjusted:true,page_deskew_degrees:1.4,
    record_note:{raw:"BASED ON CONTRACTOR INFORMATION",bbox:[751,608,921,671]},
    issue_cell:{raw:"FOR CONSTRUCTION",bbox:[862,840,968,899]}};
  const {n,mode}=await harness({...drawing,problems:[
    {problem:"check_record_basis",page:1},{problem:"check_issue_conflict",page:1}],
    fields:{document_type:{state:"candidate",value:"as-built",occurrences:[mark]}}});
  await mode("extract");
  n.pdf.files=[file("test")];
  await n.single.emit("submit");
  assert.match(n.sources.textContent,/survey basis/);
  assert.match(n.sources.textContent,/issue cell conflicts/);
  assert.match(n.sources.textContent,/Qualified as-built mark/);
  assert.match(n.sources.textContent,/BASED ON CONTRACTOR INFORMATION/);
  assert.match(n.sources.textContent,/FOR CONSTRUCTION/);
  assert.match(n.sources.textContent,/Faint ink enhanced.*1.4°/);
  assert.match(n.sources.textContent,/across 75.1%/);
});

test("Numeric OCR revisions prompt a check of the full cell and keep the reported digits",async()=>{
  for (const [method,value,warning] of [["ocr","02",true],["layout","02",false],["ocr","C02",false]]) {
    const revision={state:"candidate",value,
      occurrences:[{page:1,raw:value,method,bbox:[971,885,975,889]}]};
    const {n,mode,requests}=await harness({...drawing,fields:{revision}});
    await mode("extract");
    await n["try-scan"].click();
    assert.equal(n.sources.textContent.includes("Check full revision"),warning);
    assert.equal(n.sources.textContent.includes("leading letter"),warning);
    assert.ok(n.sources.textContent.includes(value));
    const walk=x=>[x,...(x.children||[]).flatMap(walk)];
    const buttons=walk(n.sources).filter(x=>x.className==="locate-reading");
    assert.equal(buttons.length,1);
    await buttons[0].click();
    assert.deepEqual(requests.at(-1).body.selection,{page:1});
    assert.match(n["zoom-location"].textContent,/Revision/);
    assert.equal(n["zoom-left"].value,"968");
    assert.equal(n["zoom-right"].value,"978");
    assert.equal(n["zoom-readings"].textContent,"");
    await n["zoom-read"].click();
    assert.deepEqual(requests.at(-1).body.selection,{page:1,bbox:[968,882,978,892],rotate:0});
    assert.equal(revision.value,value);
    assert.equal(n.sources.textContent.includes("leading letter"),warning);
  }
});
test("Record and title locators skip blocked pages and do not go on an unrelated document",async()=>{
  const item=page=>({state:"candidate",value:"AB-1",
    occurrences:[{page,raw:"AB-1",method:"layout",bbox:[150,250,220,400]}]});
  const {n,mode,requests}=await harness({...drawing,fields:{
    drawing_id:item(1),revision:item(2),document_type:item(1),asset_id:item(1)
  },problems:[{problem:"check_render_limit",page:2}]});
  await mode("extract");
  await n["try-scan"].click();
  const walk=x=>[x,...(x.children||[]).flatMap(walk)];
  const buttons=walk(n.sources).filter(x=>x.className==="locate-reading");
  assert.equal(buttons.length,2);
  assert.match(buttons[0].attrs["aria-label"],/Drawing number/);
  assert.match(buttons[1].attrs["aria-label"],/Record wording/);
  await n["try-faded"].click();
  const prior=requests.length;
  await buttons[0].click();
  assert.equal(requests.length,prior);
});
test("A repeated revision prompts verification without silently shortening a drawing number",async()=>{
  for (const [value,revision,state,flag] of [
    ["PLAN-011-P01","P01","candidate",true],
    ["PLAN-011_P01.02","p01.02","candidate",true],
    ["PLAN-011/AB2","AB2","candidate",true],
    ["PLAN-011-P01","P02","candidate",false],
    ["PLAN-011-P01","P01","ambiguous",false],
    ["PLAN-011P01","P01","candidate",false],
    ["PLAN-011/AB","AB","candidate",false]
  ]) {
    const {n,mode}=await harness({...drawing,fields:{
      drawing_id:{state:"candidate",value,occurrences:[{page:1,raw:value}]},
      revision:{state,value:revision,occurrences:[{page:1,raw:revision}]}
    }});
    await mode("extract");
    await n["try-faded"].click();
    assert.equal(n.sources.textContent.includes("Check sheet number"),flag);
    assert.equal(n.sources.textContent.includes("ends with the reported revision"),flag);
    assert.ok(n.sources.textContent.includes(value));
  }
});
test("A shared application reference stays visible without presenting it as the sheet number",async()=>{
  for (const [value,shared] of [["AA100002/APP/2.10",true],["tr123456 / app / 3.1/A-01",true],
    ["TR123456/APPROVED/31",false],["X-TR123456/APP/3",false]]) {
    const {n,mode}=await harness({...drawing,fields:{
      drawing_id:{state:"candidate",value,occurrences:[{page:1,raw:value}]}
    }});
    await mode("extract");
    await n["try-faded"].click();
    assert.equal(n.sources.textContent.includes("Check sheet number"),shared);
    assert.equal(n.sources.textContent.includes("below the frame"),shared);
    assert.ok(n.sources.textContent.includes(value));
  }
});
test("Inspection links to readings, groups repeated warnings and shows gaps without choosing a revision",async()=>{
  const hit = (value,page=1)=>({page,raw:value});
  const {n,mode}=await harness({...drawing,fields:{
    drawing_id:{state:"candidate",value:"BX-7216",occurrences:[hit("BX-7216")]},
    revision:{state:"ambiguous",value:null,occurrences:[hit("A"),hit("B",2)]},
    document_type:{state:"candidate",value:"as-built",occurrences:[hit("AS BUILT")]}
  },dimensions:[{kind:"length",label:"Length",page:1,raw:"24 m",value_mm:"24000"}],
    problems:[{problem:"check_issue_conflict",page:1},
      ...[10,2,10].map(page=>({problem:"check_dimension",page}))]});
  await mode("extract");
  await n["try-faded"].click();
  const items=(x)=>[x,...(x.children||[]).flatMap(items)];
  const all=items(n.sources);
  const summary=all.find(x=>x.className==="reading-summary");
  assert.match(summary.textContent,/Drawing number BX-7216 Revision Conflicting values As-built Issue conflict Dimensions 1 figure/);
  const links=items(summary).filter(x=>x.tag==="a");
  assert.equal(links.length,4);
  for(const {href} of links){
    const targets=all.filter(x=>x.id===href.slice(1));
    assert.equal(targets.length,1);
    assert.equal(targets[0].tabIndex,-1);
  }
  assert.equal(n.sources.textContent.match(/Check the printed dimensions/g).length,1);
  assert.match(n.sources.textContent,/Pages 2, 10/);
  await mode("demo");
  assert.doesNotMatch(n.sources.textContent,/BX-7216|Conflicting values/);
});

test("An unreadable sheet never implies an absent stamp, zero dimensions or approval",async()=>{
  const {n,mode}=await harness({...drawing,fields:{},problems:[{problem:"no_supported_labels"}]});
  await mode("extract");
  await n["try-scan"].click();
  assert.match(n.sources.textContent,/As-built Check original Dimensions Check original/);
  assert.match(n.sources.textContent,/No supported fields could be read/);
  assert.doesNotMatch(n.sources.textContent,/0 figures|Wording found|approved/);
  assert.equal(n["dimension-export"].hidden,true);
});

test("Faded ink contrast is reversible, local and leaves the preview bytes alone",async()=>{
  const evidence={page:2,method:"ocr",review_required:true,contrast_adjusted:true,
    bbox:[523,829,651,899],label:"Possible oval stamp, check curved lettering",
    confidence:null,preview_png:"iVBORw0KGgoAAA==",
    shape:"oval",arc_preview_png:"iVBORw0KGgoBBB=="};
  const {n,mode,requests}=await harness({...drawing,stamp_hints:[evidence]});
  await mode("extract");
  await n["try-faded"].click();
  const find=(node,tag)=>node.tag===tag?[node]:(node.children||[]).flatMap(x=>find(x,tag));
  const [button]=find(n.sources,"button"),[img]=find(n.sources,"img");
  const before=requests.length;
  assert.equal(button.type,"button");
  assert.equal(button.attrs["aria-pressed"],"true");
  assert.equal(img.classList.contains("boost-ink"),true);
  assert.match(n.sources.textContent,/As-built Possible stamp/);
  assert.doesNotMatch(n.sources.textContent,/Wording found/);
  assert.match(n.sources.textContent,/Possible oval stamp.*no status assigned.*Visual hint/);
  assert.match(n.sources.textContent,/Lower rim straightened for review/);
  assert.equal(find(n.sources,"img")[1].src,"data:image/png;base64,"+evidence.arc_preview_png);
  await button.click();
  assert.equal(button.attrs["aria-pressed"],"false");
  assert.equal(img.classList.contains("boost-ink"),false);
  await button.click();
  assert.equal(img.src,"data:image/png;base64,"+evidence.preview_png);
  assert.equal(requests.length,before);
});

test("Dimension evidence and uncertain stamps remain review-only with the original boxes",async()=>{
  const note={raw:"All dimensions in mm",method:"layout",bbox:[822,25,900,40]};
  const evidence={page:2,method:"ocr",confidence:91,review_required:true,
    bbox:[668,769,677,774],preview_png:"iVBORw0KGgoAAA=="};
  const {n,mode}=await harness({...drawing,stamp_hints:[evidence],
    problems:[{problem:"check_dimension",page:2},{problem:"check_stamp_text",page:2}],
    dimensions:[
      {...evidence,kind:"unassigned",raw:"2286",value_mm:"2286",unit_basis:"sheet_note",
        unit_note:note,line_bbox:[605,775,739,775]},
      {...evidence,kind:"span",raw:"20",value_mm:"20000",unit_basis:"sheet_note",
        unit_note:{...note,scope:"figure",raw:"Figure 2. Dimensions in metres"}},
      {...evidence,kind:"clearance",label:"Base term only, sag allowance required",
        raw:"5.8M PLUS SAG CURVE COMPENSATION MINIMUM CLEARANCE",value_mm:"5800",
        context:"Check the allowances on the source.",unit_basis:"value",printed_unit:"m"},
      {...evidence,kind:"width",label:"Footway width",raw:"1.8",value_mm:"1800",
        unit_basis:"label",printed_unit:"m",pass:"detail"}
    ]});
  await mode("extract");
  n.pdf.files=[file("synthetic TIFF")];
  await n.single.emit("submit");
  assert.match(n.sources.textContent,/Unclear stamp · no status assigned/);
  assert.match(n.sources.textContent,/Unassigned figure.*2286 mm.*All dimensions in mm/);
  assert.match(n.sources.textContent,/Figure caption.*Figure 2. Dimensions in metres/);
  assert.match(n.sources.textContent,/Dimension line on page 2.*60.5%/);
  assert.match(n.sources.textContent,/5800 mm base term only.*5\.8M PLUS SAG.*Check the allowances/);
  assert.match(n.sources.textContent,/1800 mm.*Unit in label \(m\).*Value rechecked/);
  assert.match(n.sources.textContent,/cannot trigger a register edit/);
  assert.equal(n.exports.hidden,true);
});

test("Switching to a title example clears the private upload and reads only the example",async()=>{
  const {n,mode,requests}=await harness();
  await mode("extract");
  for (const kind of ["layout","scan","faded"]) {
    n.pdf.files=[file("private")];
    await n["try-"+kind].click();
    assert.equal(n.pdf.files.length,0);
    assert.deepEqual(requests.at(-1).body,{pdf_base64:btoa(kind)});
    assert.equal(n.sources.children.at(-1).href,"/api/assurance/title-example/"+kind);
    assert.equal(n["dimension-export"].hidden,true);
    assert.equal(n.exports.hidden,true);
  }
});

test("CSV stays unavailable if the result cannot be tied to the reviewed figures",async()=>{
  for (const digest of [null,"","bad","f".repeat(65)]) {
    const {n,mode,requests,downloads}=await harness({...drawing,dimensions:[
      {page:1,kind:"width",label:"Width",raw:"2 m",value_mm:"2000"}
    ]},digest);
    await mode("extract");
    await n["try-scan"].click();
    const count=requests.length;
    await n.dimensions.click();
    assert.equal(requests.length,count);
    assert.equal(downloads.length,0);
    assert.match(n["dimensions-message"].textContent,/verify the review/);
  }
});

test("Dimension CSV rechecks only the selected drawing and clears on input changes", async()=>{
  const {n,mode,requests,downloads,faults}=await harness({...drawing,dimensions:[
    {kind:"width",label:"Width",value_mm:"1800",raw:"1.80 m",method:"layout",page:1}
  ]});
  await mode("extract");
  await n["try-faded"].click();
  assert.equal(n["dimension-export"].hidden,false);
  assert.match(n["dimensions-message"].textContent,/1 figure for manual review/);
  await n.report.click();
  assert.equal(downloads.length,0);
  await n.dimensions.click();
  assert.deepEqual(requests.at(-1),{url:"/api/assurance/dimensions",body:{pdf_base64:btoa("faded")}});
  assert.deepEqual(downloads,["drawing-dimensions.csv"]);
  faults.push("No printed dimensions available");
  await n.dimensions.click();
  assert.match(n["dimensions-message"].textContent,/No printed/);
  await n.single.emit("change");
  assert.equal(n["dimension-export"].hidden,true);
  await n.dimensions.click();
  await mode("demo");
  await n.dimensions.click();
  assert.equal(downloads.length,1);
});

test("Locate a figure beyond the preview limit and return without changing the CSV", async()=>{
  const numbered=Array.from({length:6},(_,i)=>({page:2, kind:"width",
    label:"Carriageway width", raw:String(7300+i), value_mm:String(7300+i),
    method:"ocr", bbox:[i*15,400,i*15+12,407], rotate_ccw:90}));
  const {n,mode,requests,downloads}=await harness({...drawing, dimensions:numbered});
  await mode("extract");
  await n["try-scan"].click();
  const locate=node=>node.className==="locate-reading"?[node]:(node.children||[]).flatMap(locate);
  const buttons=locate(n.sources);
  assert.equal(buttons.length,6);
  await buttons[5].click();
  assert.deepEqual(requests.at(-1).body,{pdf_base64:btoa("scan"),selection:{page:2}});
  assert.equal(n["zoom-panel"].hidden,false);
  assert.equal(n["zoom-turn"].value,"270");
  assert.match(n["zoom-location"].textContent,/Figure 6.*7305 mm/);
  assert.equal(n["zoom-readings"].textContent,"");
  const count=requests.length;
  await buttons[0].click();
  assert.equal(requests.length,count);
  assert.equal(n["zoom-left"].value,"0");
  await n["zoom-read"].click();
  assert.deepEqual(requests.at(-1).body.selection,{page:2,rotate:270,bbox:[0,397,15,410]});
  await n["zoom-back"].click();
  assert.equal(n["zoom-panel"].hidden,true);
  assert.equal(n["zoom-location"].textContent,"");
  await n.dimensions.click();
  assert.deepEqual(requests.at(-1),{url:"/api/assurance/dimensions",body:{pdf_base64:btoa("scan")}});
  assert.deepEqual(downloads,["drawing-dimensions.csv"]);
  await n["try-faded"].click();
  const limit=requests.length;
  await buttons[2].click();
  assert.equal(requests.length,limit);
});

test("Disputed figures keep both OCR readings and a locator outside the dimensions list",async()=>{
  const dispute={page:1,bbox:[359,738,366,742],method:"ocr",review_required:true,
    wide_read:"2760",isolated_read:"2750"};
  const {n,mode,requests}=await harness({...drawing,dimensions:[],disputed_figures:[dispute]});
  await mode("extract");
  await n["try-scan"].click();
  const children=n.sources.children[0].children;
  const message=children.find(x=>x.className==="dispute");
  assert.match(message.textContent,/withheld.*2760.*2750.*CSV/);
  const button=children.find(x=>x.className==="locate-reading");
  await button.click();
  assert.deepEqual(requests.at(-1).body.selection,{page:1});
  assert.match(n["zoom-location"].textContent,/Disputed figure/);
  assert.equal(n["zoom-left"].value,"356");
});

test("A stamp locator preserves the large source and only opens working page 1",async()=>{
  const hint={page:1,bbox:[992,996,999,1000],method:"ocr",review_required:true};
  const {n,requests,mode}=await harness({...drawing,stamp_hints:[hint]});
  await mode("extract");
  const pdf=file("owner document");
  n.pdf.files=[pdf];
  n["source-page"].value="53";
  await n.single.emit("submit");
  const locate=n.sources.children[0].children.find(x=>x.className==="locate-reading");
  await locate.click();
  const msg=requests.at(-1);
  assert.equal(msg.url,"/api/assurance/page/53/selection");
  assert.equal(msg.headers["X-Document-SHA256"],"source-fingerprint");
  assert.equal(msg.body,pdf);
  assert.deepEqual(JSON.parse(msg.headers["X-Drawing-Selection"]),{page:1});
  assert.match(n["zoom-location"].textContent,/Possible stamp/);
  assert.equal(n["zoom-right"].value,"1000");
  assert.equal(n["zoom-bottom"].value,"1000");
  await n["zoom-left"].emit("input");
  assert.equal(n["zoom-location"].textContent,"");
});

test("Approval headings suggest rotation for the current page only", async()=>{
  const {n,mode}=await harness({...drawing,problems:[
    {problem:"check_proposed_drawing",page:1},{problem:"check_turn_clockwise",page:1}
  ]});
  await mode("extract");
  await n["try-faded"].click();
  assert.match(n.sources.textContent,/proposed bridge deck/);
  await n["zoom-open"].click();
  assert.equal(n["zoom-turn"].value,"90");
  assert.match(n["zoom-caption"].textContent,/90° clockwise/);
  n["zoom-page"].value="2";
  await n["zoom-load"].click();
  assert.equal(n["zoom-turn"].value,"0");
  assert.doesNotMatch(n["zoom-caption"].textContent,/clockwise/);
});

test("Manual area selection reads original bytes, handles disagreement and clears on changes", async()=>{
  const {n,mode,requests}=await harness();
  assert.equal(n["zoom-area"].hidden,true);
  await mode("extract");
  await n["try-faded"].click();
  assert.equal(n["zoom-area"].hidden,false);
  assert.equal(n["zoom-panel"].hidden,true);
  await n["zoom-open"].click();
  assert.deepEqual(requests.at(-1),{url:"/api/assurance/selection",body:{pdf_base64:btoa("faded"),selection:{page:1}}});
  assert.equal(n["zoom-workspace"].hidden,false);
  assert.match(n["zoom-caption"].textContent,/Page 1 of 2/);
  assert.equal(n["zoom-example"].hidden,false);
  await n["zoom-example"].click();
  await n["zoom-read"].click();
  assert.deepEqual(requests.at(-1).body.selection,{page:1,rotate:0,bbox:[94,360,212,398]});
  assert.match(n["zoom-status"].textContent,/disagree/);
  const [crop,toggle]=n["zoom-readings"].children;
  await toggle.click();
  assert.match(crop.src,/base64,high$/);
  await toggle.click();
  assert.match(crop.src,/base64,png$/);
  assert.ok(n["zoom-readings"].textContent.includes(raw));
  assert.equal(n["dimension-export"].hidden,true);
  const events = n["zoom-canvas"].handlers;
  events.pointerdown({pointerId:1,button:0,clientX:200,clientY:110});
  events.pointerup({pointerId:1,clientX:160,clientY:100});
  assert.equal(n["zoom-readings"].textContent,"");
  n["zoom-turn"].value="270";
  await n["zoom-read"].click();
  assert.deepEqual(requests.at(-1).body.selection,{page:1,rotate:270,bbox:[120,200,200,240]});
  n["zoom-page"].value="2";
  await n["zoom-page"].emit("input");
  assert.equal(n["zoom-readings"].textContent,"");
  assert.equal(n["zoom-workspace"].hidden,true);
  await n["zoom-load"].click();
  assert.equal(requests.at(-1).body.selection.page,2);
  const count = requests.length;
  for(const k of ["left","top","right","bottom"]) n["zoom-"+k].value=["left","top"].includes(k)?"0":"1000";
  await n["zoom-read"].click();
  assert.match(n["zoom-status"].textContent,/12%/);
  await n.clear.click();
  assert.equal(n["zoom-area"].hidden,true);
  assert.equal(n["zoom-canvas"].width,1);
  await n["zoom-read"].click();
  assert.equal(requests.length,count);
});

test("A bridge cross-check highlights the figure, note and title outside standard exports",async()=>{
  const {n,mode,requests,faults}=await harness();
  await mode("extract");
  n.pdf.files=[file("page")];
  await n["bridge-read"].click();
  assert.equal(requests.at(-1).url,"/api/assurance/bridge");
  assert.equal(n.bridge.hidden,false);
  assert.equal(n["dimension-export"].hidden,true);
  assert.ok(n["bridge-readings"].textContent.includes(raw));
  assert.match(n["bridge-readings"].textContent,/2.4m \(2400 mm\)/);
  const card=n["bridge-readings"].children[2];
  await card.children[1].children[2].click();
  assert.match(n["bridge-location"].textContent,/Unit note.*608, 782, 807, 795/);
  await n["bridge-readings"].children[0].children[2].click();
  assert.match(n["bridge-location"].textContent,/Revision.*950, 930, 980, 983/);
  await n["bridge-readings"].children.at(-1).children[1].click();
  assert.match(n["bridge-location"].textContent,/Area 1.*764, 230, 784, 248/);
  const closeup=n["bridge-location"].children.at(-2);
  assert.equal(closeup.src,"data:image/png;base64,iVBORw0KGgo1234");
  const button=n["bridge-location"].children.at(-1);
  await button.click();
  assert.equal(closeup.classList.contains("boost-ink"),true);
  await button.click();
  assert.equal(closeup.classList.contains("boost-ink"),false);
  await card.children[1].children[0].click();
  assert.equal(n["bridge-location"].children.length,1);
  faults.push("No OCR");
  await n["bridge-read"].click();
  assert.match(n.message.textContent,/No OCR/);
  assert.equal(n.bridge.hidden,true);
  assert.equal(n["bridge-canvas"].width,1);
  await n.single.emit("submit");
  await n["bridge-read"].click();
  assert.equal(n.trace.hidden,false);
  assert.equal(n.bridge.hidden,false);
  n["source-page"].value="19";
  await n["source-page"].emit("input");
  assert.equal(n.bridge.hidden,true);
  assert.equal(n["bridge-readings"].textContent,"");
  await n.single.emit("submit");
  await n["bridge-read"].click();
  assert.equal(requests.at(-1).url,"/api/assurance/page/19/bridge");
  assert.equal(requests.at(-1).headers["X-Document-SHA256"],"source-fingerprint");
  assert.match(n["bridge-summary"].textContent,/Source page 19 of 64/);
  await n.clear.click();
  assert.equal(n.bridge.hidden,true);
});

test("A stopped automatic read still allows independent crop review",async()=>{
  const {n,mode,requests,faults}=await harness();
  await mode("extract");
  faults.push("Stopped");
  n.pdf.files=[file("page")];
  await n.single.emit("submit");
  assert.match(n.message.textContent,/Stopped/);
  assert.equal(n["zoom-area"].hidden,false);
  assert.equal(n.trace.hidden,true);
  await n["zoom-open"].click();
  assert.equal(n["zoom-example"].hidden,true);
  assert.equal(requests.at(-1).body.pdf_base64,btoa("page"));
  for (const [id,value] of Object.entries({left:10,top:20,right:80,bottom:60})) {
    n["zoom-"+id].value=String(value);
    await n["zoom-"+id].emit("input");
  }
  await n["zoom-read"].click();
  assert.ok(n["zoom-readings"].textContent.includes(raw));
  await n["zoom-open"].click();
  assert.equal(n["zoom-readings"].textContent,"");
  await n.single.emit("change");
  assert.equal(n["zoom-area"].hidden,true);
  assert.equal(n["zoom-panel"].hidden,true);
});

test("Only uniquely overlapping readings on the same sheet can flag a disagreement", async()=>{
  const fig = {kind:"unassigned",method:"ocr",raw:"2450",page:1,value_mm:"2450",
    bbox:[163,191,179,204],unit_basis:"printed_suffix"};
  for (const [dimensions,mismatch] of [
    [[fig],true],
    [[fig,{...fig,page:2}],true],
    [[fig,{...fig,bbox:[164,192,180,205]}],false],
    [[{...fig,page:2}],false],
    [[{...fig,bbox:[165,206,182,218]}],false],
    [[{...fig,value_mm:"2400"}],false],
    [[{...fig,value_mm:"2400.0"}],false],
    [[{...fig,bbox:[0,0,1000,1000]}],false],
  ]) {
    const {n,mode,requests,faults}=await harness({...drawing,dimensions});
    await mode("extract");
    n.pdf.files=[file("sheet")];
    await n.single.emit("submit");
    assert.equal(n["dimension-conflict"].hidden,true);
    await n["bridge-read"].click();
    assert.equal(n["dimension-conflict"].hidden,!mismatch);
    assert.equal(n["bridge-readings"].textContent.includes("Readings differ here"),mismatch);
    assert.equal(n.sources.textContent.includes("Readings differ here"),mismatch);
    if (mismatch) {
      assert.match(n["bridge-readings"].textContent,/2450 mm .*2400 mm/);
      assert.match(n["dimension-conflict"].textContent,/figure 1/);
      await n.dimensions.click();
      assert.equal(requests.at(-1).url,"/api/assurance/dimensions");
      assert.deepEqual(requests.at(-1).body,{pdf_base64:btoa("sheet")});
      assert.equal(n["dimension-conflict"].hidden,false);
      faults.push("Read stopped");
      await n["bridge-read"].click();
      assert.match(n.message.textContent,/earlier bridge check/);
      assert.equal(n["dimension-conflict"].hidden,false);
      assert.equal(n.sources.textContent.includes("Readings differ here"),true);
    }
    await n.single.emit("change");
    assert.equal(n["dimension-conflict"].hidden,true);
    assert.equal(n["dimension-conflict"].textContent,"");
  }
});

test("The optional two-pass review uses the original file and page sequentially",async()=>{
  const {n,requests,mode}=await harness({...drawing,dimensions:[
    {kind:"width",page:1,raw:"2450",method:"ocr",value_mm:"2450",bbox:[163,191,179,204]}]});
  await mode("extract");
  const pdf=file("Report");
  n.pdf.files=[pdf];
  n["source-page"].value="53";
  n["also-bridge"].checked=true;
  await n.single.emit("submit");
  const [first,last]=requests.slice(-2);
  assert.equal(first.url,"/api/assurance/page/53/extract");
  assert.equal(last.url,"/api/assurance/page/53/bridge");
  assert.equal(first.body,pdf);
  assert.equal(last.body,pdf);
  assert.equal(last.headers["X-Document-SHA256"],"source-fingerprint");
  assert.equal(n["dimension-conflict"].hidden,false);
  assert.equal(n.trace.hidden,false);
  assert.equal(n.bridge.hidden,false);
  assert.equal(n.message.hidden,true);
  n["source-page"].value="54";
  await n["source-page"].emit("input");
  assert.equal(n.bridge.hidden,true);
  assert.equal(n.trace.hidden,true);
  assert.equal(n["dimension-conflict"].hidden,true);
});

test("Small drawings offer both rotations, distinct from confirmed readings",async()=>{
  const inset={source_pixels:[600,800],corners:[
    {page:1,bbox:[750,164,878,291],rotate_ccw:270},
    {page:1,bbox:[164,695,311,852],rotate_ccw:90},
  ]};
  const report={kind:"archive_marks",sha256:"abc",issues:["check_orientation"],inset};
  const {n,mode}=await harness(drawing,reviewDigest,report);
  await mode("extract");
  n.pdf.files=[file("test")];
  await n.single.emit("submit");
  const prior=n.sources.textContent;
  await n["archive-read"].click();
  const panel=n["archive-results"];
  assert.match(panel.textContent,/600 × 800/);
  assert.match(panel.textContent,/Neither orientation/);
  const locate=node=>node.className==="locate-reading"?[node]:(node.children||[]).flatMap(locate);
  const buttons=locate(panel);
  assert.equal(buttons.length,2);
  await buttons[0].click();
  assert.equal(n["zoom-turn"].value,"90");
  await buttons[1].click();
  assert.equal(n["zoom-turn"].value,"270");
  assert.equal(n.sources.textContent,prior);
});

test("Printed leads, captions and repeated references stay in archive review",async()=>{
  const hit={page:1,source_text:raw,bbox:[98,76,245,78]};
  for (const items of [
    {number:{...hit,repeat_bbox:[783,929,976,968]}},
    {inset:{source_pixels:[880,690]},caption:hit,printed_leads:[{...hit,source_text:"3.0m wide",
      label_bbox:[98,76,252,85],rotate_ccw:270}]},
    {footer:hit,issues:["check_render_limit","stamp_not_checked"]},
  ]) {
    const check={kind:"archive_marks",sha256:"abc",issues:["stamp_not_checked"],...items};
    const {n,mode}=await harness(drawing,reviewDigest,check);
    await mode("extract");
    n.pdf.files=[file("test")];
    await n.single.emit("submit");
    const prior=n.sources.textContent;
    await n["archive-read"].click();
    const panel=n["archive-results"];
    assert.ok(panel.textContent.includes(raw));
    if (items.footer) {
      assert.match(panel.textContent,/Text only/);
      assert.doesNotMatch(panel.textContent,/Locate on sheet/);
    } else {
      assert.equal(panel.textContent.match(/Locate on sheet/g).length,2);
      assert.match(panel.textContent,items.number?/Repeated below/:/3\.0m wide/);
    }
    assert.equal(n.sources.textContent,prior);
  }
});

test("Plotted title leads keep a printed zero and do not offer an unavailable full preview",async()=>{
  const check={kind:"archive_marks",sha256:"abc",issues:["check_cad_strips","plot_crops_only","no_full_scan","stamp_not_checked"],
    number:{page:1,source_text:raw,bbox:[36,39,109,48],repeat_bbox:[845,935,921,944]},
    main_span_lead:{page:1,source_text:"380m MAIN SPAN",printed_value:"380m",context:"title",line_bbox:[849,870,932,878]},
    revision_lead:{page:1,source_text:"0",bbox:[966,934,974,944]}};
  const {n,mode}=await harness(drawing,reviewDigest,check);
  await mode("extract");
  n.pdf.files=[file("test")];
  await n.single.emit("submit");
  const prior=n.sources.textContent;
  await n["archive-read"].click();
  const panel=n["archive-results"];
  assert.ok(panel.textContent.includes(raw));
  assert.match(panel.textContent,/Possible revision 0/);
  assert.match(panel.textContent,/Possible main span · 380m/);
  assert.match(panel.textContent,/proposed option/);
  assert.match(panel.textContent,/title at the bottom right/);
  assert.match(panel.textContent,/Only small title and note/);
  assert.match(panel.textContent,/issue history/);
  assert.match(panel.textContent,/Stamp search skipped/);
  assert.doesNotMatch(panel.textContent,/Locate on sheet/);
  assert.equal(n.sources.textContent,prior);
});

test("Show the full qualification with an archive label and keep skipped images explicit",async()=>{
  const wording={page:1,source_text:"AS BUILT",bbox:[120,110,185,130]};
  for (const skipped of [false,true]) {
    const check={kind:"archive_marks",sha256:"abc",issues:["stamp_not_checked"],
      wording:skipped ? wording : {...wording,note_bbox:[100,100,200,200]}};
    check.issues.push(skipped?"check_render_limit":"check_record_basis");
    const {n,mode}=await harness(drawing,reviewDigest,check);
    await mode("extract");
    n.pdf.files=[file("test")];
    await n.single.emit("submit");
    const prior=n.sources.textContent;
    await n["archive-read"].click();
    const output=n["archive-results"].textContent;
    assert.match(output,/Possible record wording/);
    assert.doesNotMatch(output,/Possible stamp wording/);
    if (skipped) {
      assert.match(output,/Image check incomplete/);
      assert.doesNotMatch(output,/Locate on sheet/);
    } else {
      assert.match(output,/site survey/);
      assert.equal(output.match(/Locate on sheet/g).length,2);
    }
    assert.equal(n.sources.textContent,prior);
  }
});

test("Include archive diagrams on request with the correct source page and units",async()=>{
  const note={page:1,source_text:"Dimensions in (mm)",rotate_ccw:270,bbox:[810,70,860,130]};
  const entry={kind:"archive_marks",sha256:"abc",issues:["stamp_not_checked"],
    inset:{source_pixels:[1500,900]},figure_note:note,
    figure_leads:[{page:1,source_text:"710",line_bbox:[455,312,491,525],rotate_ccw:270}]};
  for (const alsoBridge of [false,true]) {
    const {n,mode,requests}=await harness(drawing,reviewDigest,entry);
    await mode("extract");
    n.pdf.files=[file("test")];
    n["source-page"].value="53";
    n["also-archive"].checked=true;
    n["also-bridge"].checked=alsoBridge;
    await n.single.emit("submit");
    assert.equal(requests.at(-1).url,"/api/assurance/page/53/archive");
    assert.equal(requests.at(-1).headers["X-Document-SHA256"],"source-fingerprint");
    assert.equal(n["archive-panel"].open,true);
    const text=n["archive-results"].textContent;
    assert.match(text,/710 mm · unassigned/);
    assert.match(text,/90° clockwise/);
    assert.match(text,/Dimensions in \(mm\)/);
    assert.equal(text.match(/Locate on sheet/g).length,2);
    assert.doesNotMatch(n.sources.textContent,/710 mm/);
  }
});

test("The reproduced drawing is identified in the summary and the review note",async()=>{
  const {n,mode}=await harness({...drawing,fields:{document_type:{state:"candidate",value:"as-built",
    occurrences:[{raw:"AS CONSTRUCTED",page:1,method:"ocr",confidence:91}]}},
    problems:[{problem:"check_reproduced_record",page:1},{problem:"check_panel_clearance",page:1}]});
  await mode("extract");
  await n["try-faded"].click();
  assert.match(n.sources.textContent,/As-built Stamp on reproduced drawing/);
  assert.match(n.sources.textContent,/does not certify the enclosing figure/);
  assert.match(n.sources.textContent,/Check the rear elevation/);
  assert.doesNotMatch(n.sources.textContent,/Wording found/);
});

test("Crowded stamps require manual review",async()=>{
  const check={kind:"archive_marks",sha256:"abc",issues:["stamp_search_limit"]};
  const {n,mode}=await harness(drawing,reviewDigest,check);
  await mode("extract");
  n.pdf.files=[file("test")];
  await n.single.emit("submit");
  await n["archive-read"].click();
  assert.match(n["archive-results"].textContent,/Too much linework/);
  assert.doesNotMatch(n["archive-results"].textContent,/Possible stamp wording/);
});

test("An archive lead stays on one verified sheet and outside the main review",async()=>{
  for (const page of ["","53"]) {
    const {n,requests,mode,faults}=await harness();
    await mode("extract");
    n.pdf.files=[file("test")];
    n["source-page"].value=page;
    await n.single.emit("submit");
    const text=n.sources.textContent;
    const panel=n["archive-results"];
    assert.equal(panel.textContent,"");
    await n["archive-read"].click();
    const last=requests.at(-1);
    assert.equal(last.url,page?"/api/assurance/page/53/archive":"/api/assurance/archive");
    if (page) assert.equal(last.headers["X-Document-SHA256"],"source-fingerprint");
    assert.match(panel.textContent,/ProjectWise footer/);
    assert.ok(panel.textContent.includes(raw));
    assert.match(panel.textContent,/Locate on sheet/);
    assert.equal(n.sources.textContent,text);
    if (!page) {
      faults.push("Stopped");
      await n["archive-read"].click();
      assert.equal(panel.textContent,"Stopped");
      assert.equal(n.sources.textContent,text);
    }
    n["source-page"].value="9";
    await n["source-page"].emit("input");
    assert.equal(panel.textContent,"");
    assert.equal(n["zoom-area"].hidden,true);
  }
});

test("An archive lead with a different drawing hash is withheld",async()=>{
  const {n,mode}=await harness({...drawing,sha256:"other"});
  await mode("extract");
  n.pdf.files=[file("test")];
  await n.single.emit("submit");
  await n["archive-read"].click();
  assert.match(n["archive-results"].textContent,/Could not verify/);
  assert.ok(!n["archive-results"].textContent.includes(raw));
});

test("A bridge-only result after a failed read never conceals the failed call",async()=>{
  for (const bothFailed of [false,true]) {
    const {n,requests,mode,faults}=await harness();
    await mode("extract");
    n.pdf.files=[file("Report")];
    n["also-bridge"].checked=true;
    faults.push("First read stopped");
    if (bothFailed) faults.push("Limit exceeded");
    await n.single.emit("submit");
    assert.equal(requests.at(-2).url,"/api/assurance/extract");
    assert.equal(requests.at(-1).url,"/api/assurance/bridge");
    assert.match(n.message.textContent,/First read stopped/);
    assert.match(n.message.textContent,bothFailed?/Limit exceeded/:/bridge check is separate/);
    assert.equal(n["dimension-export"].hidden,true);
    assert.equal(n.bridge.hidden,bothFailed);
    assert.equal(n.trace.hidden,true);
    assert.equal(n["zoom-area"].hidden,false);
  }
});

test("Do not cross-check a demo, missing file or a changed sheet",async()=>{
  const {n,mode,requests}=await harness({...drawing,sha256:"different"});
  await mode("extract");
  n["also-bridge"].checked=true;
  await n.single.emit("submit");
  await n["try-layout"].click();
  assert.equal(requests.filter(r=>r.url.endsWith("bridge")).length,0);
  n.pdf.files=[file("a")];
  n["also-bridge"].checked=true;
  await n.single.emit("submit");
  assert.match(n.message.textContent,/Could not verify/);
  assert.equal(n.trace.hidden,false);
  assert.equal(n.bridge.hidden,true);
  assert.equal(n["dimension-conflict"].hidden,true);
});

test("Requested archive checks survive a stopped standard or bridge read",async()=>{
  for (const page of [null, 53]) for (const bridge of ["off","ok","stopped"]) {
    const {n,requests,mode,faults}=await harness();
    await mode("extract");
    n.pdf.files=[file("Report")];
    if (page) n["source-page"].value=String(page);
    n["also-archive"].checked=true;
    n["also-bridge"].checked=bridge!=="off";
    faults.push("First read stopped");
    if (bridge==="stopped") faults.push("Bridge stopped");
    await n.single.emit("submit");
    const path="/api/assurance/"+(page?"page/53/":"");
    assert.equal(requests.at(-1).url,path+"archive");
    assert.equal(requests.filter(r=>r.url===path+"archive").length,1);
    assert.match(n.message.textContent,/First read stopped/);
    if (bridge==="stopped") assert.match(n.message.textContent,/Bridge stopped/);
    assert.equal(n.bridge.hidden,bridge!=="ok");
    assert.equal(n["archive-panel"].open,true);
    assert.match(n["archive-results"].textContent,/ProjectWise footer/);
    assert.match(n["archive-results"].textContent,/Sheet SHA-256 abc/);
    assert.match(n["archive-results"].textContent,/no CSV is available/);
    if (page) assert.match(n["archive-results"].textContent,/Source page 53 of 64/);
    assert.equal(n["dimension-export"].hidden,true);
    assert.equal(n.trace.hidden,true);
    if (page) {
      assert.equal(requests.at(-1).headers["X-Document-SHA256"],
        bridge==="ok"?"source-fingerprint":undefined);
      await n["bridge-read"].click();
      assert.equal(requests.at(-1).headers["X-Document-SHA256"],"source-fingerprint");
      assert.match(n.message.textContent,/First read stopped/);
      n["source-page"].value="12";
      await n["source-page"].emit("input");
      assert.equal(n["archive-results"].textContent,"");
      assert.equal(n.bridge.hidden,true);
    }
  }
});

test("Hold conflicting archive results after a bridge-only recovery",async()=>{
  const wrong={kind:"archive_marks",sha256:"different",issues:[],
    footer:{source_text:raw,bbox:[122,971,181,980],page:1}};
  const {n,mode,faults}=await harness(drawing,reviewDigest,wrong);
  await mode("extract");
  n.pdf.files=[file("Report")];
  n["also-archive"].checked=true;
  n["also-bridge"].checked=true;
  faults.push("First read stopped");
  await n.single.emit("submit");
  assert.match(n.message.textContent,/First read stopped/);
  assert.match(n["archive-results"].textContent,/Could not verify/);
  assert.ok(!n["archive-results"].textContent.includes(raw));
  assert.equal(n.bridge.hidden,false);
  assert.equal(n["dimension-export"].hidden,true);
});

test("Keep archive and standard failures visible without exporting a partial result",async()=>{
  const {n,mode,faults}=await harness();
  await mode("extract");
  n.pdf.files=[file("Report")];
  n["also-archive"].checked=true;
  faults.push("First read stopped","Archive unavailable");
  await n.single.emit("submit");
  assert.match(n.message.textContent,/First read stopped/);
  assert.match(n["archive-results"].textContent,/Archive unavailable/);
  assert.equal(n["dimension-export"].hidden,true);
  assert.equal(n["zoom-area"].hidden,false);
});

test("Do not retry an unverified first response on a selected report page",async()=>{
  const {n,mode,requests}=await harness({...drawing,sha256:""});
  await mode("extract");
  n.pdf.files=[file("Report")];
  n["source-page"].value="53";
  n["also-archive"].checked=true;
  n["also-bridge"].checked=true;
  await n.single.emit("submit");
  assert.match(n.message.textContent,/Could not verify/);
  assert.equal(requests.at(-1).url,"/api/assurance/page/53/extract");
  assert.equal(n["archive-results"].textContent,"");
  assert.equal(n["zoom-area"].hidden,true);
  assert.equal(n["dimension-export"].hidden,true);
});
