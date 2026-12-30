/* Exercise the standalone comparison using its literal controls and validated source rows. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const html = fs.readFileSync(process.argv[2], "utf8");
class Element {
  constructor() { this.children=[]; this.handlers={}; this.style={}; }
  set textContent(v) { this.children=[String(v)]; }
  get textContent() { return this.children.map(x=>typeof x==="string"?x:x.textContent).join(" "); }
  set innerHTML(v) { throw Error("Unexpected HTML assignment"); }
  replaceChildren(...nodes) { this.children=nodes; }
  append(...nodes) { this.children.push(...nodes); }
  addEventListener(event, fn) { this.handlers[event]=fn; }
}
const ids = Array.from(html.matchAll(/ id="([^"]+)"/g),m=>m[1]);
const nodes = Object.fromEntries(ids.map(id=>[id,new Element()]));
assert.equal(ids.length,Object.keys(nodes).length);
for (const [,id,markup] of html.matchAll(/<select id="([^"]+)">([\s\S]*?)<\/select>/g)) {
  const options = Array.from(markup.matchAll(/<option value="([^"]+)">/g),m=>({value:m[1]}));
  nodes[id].options=options;
  nodes[id].value=options[0].value;
}
nodes.data.textContent=html.split('id="data">')[1].split("</script>")[0];
const context = {document:{createElement:()=>new Element(),getElementById:id=>{
  assert.ok(nodes[id],"missing "+id);
  return nodes[id];
}}};
const source=html.split("<script>")[1].split("</script>")[0];
vm.runInNewContext(source,context,{timeout:3000});
function change(id,value) {
  assert.ok(nodes[id].options.some(o=>!o.disabled && o.value===value));
  nodes[id].value=value;
  nodes[id].handlers.change();
}
function check(count, text) {
  assert.match(nodes.shown.textContent,new RegExp("^Review "+count+" of "));
  if (count) assert.equal(nodes.rows.children.length,count);
  if (text) assert.ok(nodes.counts.textContent.includes(text),text);
}
const bridges = nodes.sample.value==="structures";
const sheets = nodes.sample.value==="prospective";
const latest = nodes.sample.options.some(o=>o.value==="reserve");
if (nodes.reader) {
  check(32);
  assert.equal(nodes.reader.value,"final");
  change("sample","film28");
  check(74,"96 / 262");
  assert.match(nodes.counts.textContent,/40 \/ 71.*39 \/ 71/);
  assert.match(nodes.errors.textContent,/Named features 96 \/ 258/);
  const fullScores = nodes.counts.textContent;
  for (const [filter, size] of [["stop",3],["wrong",11],["stamp",3],["timeLimit",3]]) {
    change("filter",filter);
    check(size);
    assert.equal(nodes.counts.textContent, fullScores);
  }
  change("filter","all");
  change("sample","serial_film28");
  check(74,"96 / 262");
  assert.match(nodes.counts.textContent,/41 \/ 71.*40 \/ 71/);
  change("filter","stop");
  check(0);
  change("filter","all");
  change("sample","film28");
  assert.match(nodes.basis.textContent,/River Coquet/);
  change("scope","scanned");
  check(5);
  change("scope","marked");
  check(3);
  change("scope","scan");
  check(1);
  change("scope","highways");
  check(60);
  change("scope","independent");
  check(4);
  change("scope","all");
  change("sample","film_us");
  check(32);
  assert.match(nodes.basis.textContent,/imperial|Louisiana/);
  change("filter","timeLimit");
  check(4);
  change("filter","all");
  for (const [sample,size] of [["serial_film_us",32],["serial_film28",74],["serial_trial27",46],
    ["serial_structures",32],["serial_highways",16],["serial_lines",24]]) {
    change("sample",sample);
    check(size);
    assert.match(nodes.basis.textContent,/Both readers ran one at a time/);
    assert.equal(nodes.copy.value,"original");
    assert.ok(nodes.copy.options.find(o=>o.value==="mono").disabled);
  }
  change("sample","film_us");
  change("reader","previous");
  check(32);
  assert.ok(nodes.sample.options.find(o=>o.value==="film28").disabled);
  assert.ok(nodes.sample.options.find(o=>o.value==="serial_film28").disabled);
  change("sample","trial27");
  check(46);
  assert.match(nodes.errors.textContent,/Named features \d+ \/ 135/);
  change("scope","highways");
  check(29);
  change("scope","scanned");
  check(15);
  assert.match(nodes.counts.textContent,/Drawing numbers/);
  assert.match(nodes.errors.textContent,/Named features \d+ \/ 10/);
  assert.match(nodes.basis.textContent,/River Coquet/);
  change("scope","marked");
  check(15);
  change("scope","independent");
  check(17);
  change("scope","all");
  change("reader","earlier");
  check(32);
  assert.ok(nodes.sample.options.find(o=>o.value==="trial27").disabled);
  change("sample","late");
  check(50);
  assert.ok(nodes.copy.options.find(o=>o.value==="mono").disabled);
  assert.match(nodes.errors.textContent,/Named features \d+ \/ 90/);
  change("scope","independent");
  check(39);
  change("scope","scanned");
  check(10);
  change("scope","scan");
  check(12);
  change("scope","all");
  change("sample","drainage");
  check(17);
  assert.match(nodes.errors.textContent,/Named features \d+ \/ 34/);
  change("reader","archive");
  check(32);
  assert.ok(nodes.sample.options.find(o=>o.value==="late").disabled);
  change("copy","degraded");
  change("reader","final");
  assert.equal(nodes.copy.value,"degraded");
  assert.ok(!nodes.copy.options.find(o=>o.value==="degraded").disabled);
  change("reader","previous");
  assert.equal(nodes.copy.value,"original");
  assert.ok(nodes.copy.options.find(o=>o.value==="degraded").disabled);
  change("reader","archive");
}
if (sheets) {
  check(92,"8 / 13");
  assert.match(nodes.counts.textContent,/Correct revisions/);
  assert.match(nodes.basis.textContent,/13 selected figures/);
  change("sample","newhighways");
  check(21,"5 / 5");
  assert.match(nodes.originalCheck.textContent,/New sheets.*4 \/ 21\s+title pairs.*5 \/ 5\s+figures/);
  change("filter","sourceGain");
  check(0);
  change("sample","portishead");
  change("filter","figureLoss");
  check(3);
  change("filter","idLoss");
  check(2);
  change("filter","all");
  change("sample","nounits");
  check(4);
  change("sample","prospective");
  const originalStats=nodes.originalCheck.textContent;
  assert.match(originalStats,/Development sheets.*17 \/ 92\s+title pairs.*9 \/ 13\s+figures/);
  change("filter","sourceGain");
  check(2);
  const extra=nodes.rows.children[0];
  extra.open=true;
  extra.handlers.toggle();
  assert.match(extra.textContent,/Separate check on the original PDF.*after → PDF check/);
  change("filter","sourceLoss");
  check(1);
  assert.equal(originalStats,nodes.originalCheck.textContent);
  change("filter","sourceRevision");
  check(7);
  change("filter","all");
  change("scope","converted");
  check(7,"0 / 7");
  assert.match(nodes.originalCheck.textContent,/7 \/ 7\s+revisions/);
  assert.match(nodes.errors.textContent,/Revisions 0 \/ 7 correct, 6 wrong/);
  change("filter","wrong");
  check(6);
  change("filter","all");
  change("scope","pdfInput");
  check(85,"84 / 85");
  change("scope","targets");
  check(10);
  change("scope","all");
  change("sample","figures303");
  check(38,"38 / 38");
  assert.match(nodes.counts.textContent,/ID left blank/);
  assert.match(nodes.counts.textContent,/Correct revisions.*0 \/ 38/);
  change("filter","revisionMiss");
  check(38);
  change("filter","all");
  change("sample","a83");
  check(23,"14 / 89");
  const totals=nodes.counts.textContent;
  assert.match(nodes.errors.textContent,/Right number without feature 26/);
  change("filter","labelNeeded");
  check(14);
  const record=nodes.rows.children[0];
  record.open=true;
  record.handlers.toggle();
  assert.match(record.textContent,/Value matches, feature missing/);
  change("filter","valueWrong");
  check(0);
  assert.equal(nodes.counts.textContent,totals);
  change("filter","all");
  change("sample","regional");
  check(24,"37 / 146");
  change("filter","excluded");
  check(2);
  const unit=nodes.rows.children[0];
  unit.open=true;
  unit.handlers.toggle();
  assert.match(unit.textContent,/Excluded from dimension totals.*unit conflict/);
  change("filter","all");
  change("sample","wording");
  check(5,"1 / 2");
  assert.match(nodes.errors.textContent,/0 false as-built calls on 3 negatives/);
  change("filter","status");
  check(1);
  assert.match(nodes.rows.textContent,/Hill Farm/);
  change("filter","all");
  change("sample","grove");
  check(8,"33 / 60");
  assert.match(nodes.basis.textContent,/cannot identify/);
  change("filter","labelNeeded");
  check(2);
  change("filter","valueWrong");
  check(0);
  change("filter","all");
  change("sample","piffs");
  check(5,"18 / 55");
  change("filter","stop");
  check(1);
  const stopped=nodes.rows.children[0];
  stopped.open=true;
  stopped.handlers.toggle();
  assert.match(stopped.textContent,/001806/);
  change("filter","all");
  change("sample","land");
  check(10,"10 / 10");
  change("sample","arrange");
  check(5,"6 / 6");
  change("sample","roads");
  check(102);
  assert.equal(nodes.originalCheck.textContent,"");
  assert.ok(nodes.filter.options.find(o=>o.value==="sourceGain").disabled);
  if (nodes.sample.options.some(o=>o.value==="coquet")) {
    change("sample","coquet");
    check(18,"18 / 18");
    assert.match(nodes.counts.textContent,/15 \/ 18.*18 \/ 18/);
    change("filter","miss");
    assert.match(nodes.shown.textContent,/of 18 sheets/);
    change("filter","all");
    change("copy","degraded");
    check(18,"18 / 18");
    change("sample","prospective");
    assert.equal(nodes.copy.value,"original");
    change("sample","highways");
    check(16);
  } else {
    change("sample","thames");
    check(116,"193 / 247");
    change("filter","pairLoss");
    check(2);
    change("filter","idLoss");
    check(6);
    change("filter","all");
  }
} else if (latest) {
  check(32);
  assert.match(nodes.errors.textContent,/Revision history hints 20 \/ 20/);
  change("sample","highways");
  check(16, "13 / 13");
  change("sample","proof");
  check(57);
  assert.match(nodes.errors.textContent,/Named features \d+ \/ 250/);
  change("scope","independent");
  check(28);
  change("scope","scanned");
  check(6);
  change("scope","scan");
  check(3);
  change("scope","all");
  change("copy","mono");
  check(56);
  change("copy","original");
  change("sample","proof_tfl");
  check(4);
  change("sample","proof_us");
  check(5);
  change("sample","technical");
  check(14);
  assert.ok(!nodes.counts.textContent.includes("title pairs"));
  assert.match(nodes.counts.textContent,/\d+ \/ 45/);
  assert.ok(nodes.copy.options.find(o=>o.value==="mono").disabled);
  change("scope","targets");
  check(7);
  change("scope","all");
  change("sample","inspection");
  check(5);
  change("sample","digital");
  check(2);
  change("sample","holdout21");
  check(36);
  change("scope","independent");
  check(17);
  change("scope","scan");
  check(13);
  change("scope","all");
  change("copy","mono");
  check(36);
  change("copy","original");
  change("sample","holdout_tfl");
  check(4);
  change("sample","holdout_us");
  check(4);
  change("sample","reserve");
  check(20);
  assert.ok(nodes.copy.options.find(o=>o.value==="faded").disabled);
  change("copy","mono");
  check(19);
  change("sample","serial_structures");
  assert.equal(nodes.copy.value,"original");
  check(32);
  change("sample","lines");
  check(24);
  assert.match(nodes.errors.textContent,/Named features \d+ \/ 51/);
  change("sample","extension");
  check(27);
  change("sample","new");
  check(104);
  change("scope","scan");
  check(50);
  change("scope","all");
} else if (bridges) {
  check(32,"25 / 26");
  assert.ok(nodes.counts.textContent.includes("13 / 15"));
  assert.match(nodes.errors.textContent,/Revision history hints 20 \/ 20/);
  assert.match(nodes.errors.textContent,/Readings 29 · unassigned 10/);
  change("filter","history");
  check(20);
  change("filter","unassigned");
  check(3);
  change("filter","all");
  change("copy","degraded");
  check(32,"9 / 26");
  assert.ok(nodes.counts.textContent.includes("2 / 15"));
  change("copy","original");
  change("sample","new");
  check(104);
  change("scope","scan");
  check(50);
  change("scope","all");
  change("sample","known");
  check(4);
  change("sample","trial");
  check(73,"41 / 57");
  change("sample","development");
  check(73);
  change("sample","archive");
  check(34);
  change("scope","marked");
  check(25);
  change("sample","forth_only");
  assert.equal(nodes.scope.value,"all");
  check(14);
  change("sample","next_a1");
  check(13);
  change("sample","next_scotland");
  check(7);
  change("scope","marked");
  check(6);
  change("scope","all");
} else {
  check(122,"56 / 97");
  change("filter","wrong");
  check(3,"8 / 101");
  change("filter","lost");
  check(2);
  assert.match(nodes.rows.textContent,/Beaver Road/);
  change("filter","dimension");
  check(7);
  change("scope","highways");
  check(4,"6 / 45");
  change("scope","scan");
  check(0,"0 / 12");
  change("scope","all");
  change("filter","status");
  check(15);
  change("filter","all");
  change("sample","highways");
  check(16,"13 / 13");
  change("scope","scan");
  check(6);
  change("sample","structures");
  check(32);
  change("scope","targets");
  check(3);
  change("scope","all");
  change("sample","transfer");
  check(32,"6 / 20");
  change("scope","marked");
  check(20);
  change("scope","all");
}
let earlier = false, dispute = false;
for (const version of (nodes.reader ? ["archive","earlier","previous","final"] : ["single"])) {
if (nodes.reader) change("reader",version);
for (const sample of nodes.sample.options) {
  if (sample.disabled) continue;
  change("sample",sample.value);
  for (const kind of nodes.copy.options) {
    if (kind.disabled) continue;
    change("copy",kind.value);
    for(const row of nodes.rows.children) {
      row.open=true;
      row.handlers.toggle();
      row.handlers.toggle();
      assert.equal(row.children.length,2);
      const content = row.children[1].textContent;
      assert.ok(content.includes("Open publisher"));
      earlier ||= content.includes("Earlier readings");
      dispute ||= content.includes("The locked reference reads 0");
      assert.ok(!/undefined|NaN|[Oo]bject Object/.test(content));
    }
    for(const f of nodes.filter.options) if (!f.disabled) change("filter",f.value);
    change("filter","all");
  }
}
}
if (sheets) {
  assert.ok(earlier);
  assert.match(html,/Previous version 4ce27e6/);
  assert.doesNotMatch(html,/scan-protocol\.md|aa021b4|67caa30/);
} else if (bridges) {
  assert.ok(earlier && dispute);
  assert.match(html,nodes.reader?/Reader 4ce27e6 · Previous 3250815 · Earlier 1814e4f · Archive ad161d8/:latest?/Reader ad161d8/:/Reader 21d4b23/);
  assert.doesNotMatch(html,/scan-protocol\.md|aa021b4/);
} else {
  change("sample","supplement");
  change("scope","highways");
  change("sample","stamps");
  assert.equal(nodes.scope.value,"all");
  change("scope","fresh");
  check(13);
}
