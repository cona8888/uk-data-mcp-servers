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
if (bridges) {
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
for (const sample of nodes.sample.options) {
  change("sample",sample.value);
  for (const kind of nodes.copy.options) {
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
    for(const f of nodes.filter.options) change("filter",f.value);
    change("filter","all");
  }
}
if (bridges) {
  assert.ok(earlier && dispute);
  assert.match(html,/Reader 21d4b23/);
  assert.doesNotMatch(html,/scan-protocol\.md|aa021b4/);
} else {
  change("sample","supplement");
  change("scope","highways");
  change("sample","stamps");
  assert.equal(nodes.scope.value,"all");
  change("scope","fresh");
  check(13);
}
