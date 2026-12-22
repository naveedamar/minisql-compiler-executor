"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const bundle = JSON.parse(fs.readFileSync(0, "utf8"));
const { fixtures } = bundle;
const cells = new Map();
const copied = [];
const downloads = [];
const storage = new Map();
const calls = [];
let blob;
let rejectFetch = false;
let delayNext;

class Element {
  constructor(data = {}) {
    this.tagName = data.tag;
    this.attributes = new Map(Object.entries(data.attributes ?? {}));
    this.id = this.attributes.get("id");
    this.value = data.value ?? "";
    this.defaultValue = this.value;
    this.hidden = this.attributes.has("hidden");
    this.disabled = this.attributes.has("disabled");
    this.dataset = {};
    this.properties = new Map();
    this.style = { setProperty: (name, value) => this.properties.set(name, value) };
    this.classList = new Set();
    this.classList.remove = this.classList.delete.bind(this.classList);
    this.scrollTop = this.scrollLeft = this.selectionStart = this.selectionEnd = 0;
    this.offsetWidth = 12;
    this.clientHeight = 220;
    this.clientWidth = 520;
    this.events = new Map();
    this.textContent = this.innerHTML = "";
    this.clicks = 0;
  }

  addEventListener(type, handler) {
    if (!this.events.has(type)) this.events.set(type, []);
    this.events.get(type).push(handler);
  }

  dispatchEvent(event) {
    event.target ??= this;
    for (const handler of this.events.get(event.type) ?? []) handler(event);
  }

  fire(type, props = {}) {
    const event = new Event(type);
    Object.assign(event, props);
    this.dispatchEvent(event);
    return event;
  }

  click() {
    this.clicks++;
    if (this.tagName === "a") downloads.push({ name: this.download, blob });
    else if (!this.disabled) this.fire("click");
  }

  getAttribute(name) { return this.attributes.get(name); }
  setAttribute(name, value) { this.attributes.set(name, value); }
  removeAttribute(name) { this.attributes.delete(name); }
  setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
  setRangeText(text, start, end) {
    this.value = this.value.slice(0, start) + text + this.value.slice(end);
    this.setSelectionRange(start + text.length, start + text.length);
  }
  append() {}
  remove() {}
  select() { this.focus(); this.setSelectionRange(0, this.value.length); }
  focus() { document.activeElement = this; this.fire("focus"); }
  showModal() { this.open = true; }
  close() { this.open = false; this.fire("close"); }
  getBoundingClientRect() { return { width: 1000 }; }
  setPointerCapture() {}
}

class Event {
  constructor(type) { this.type = type; this.defaultPrevented = false; }
  preventDefault() { this.defaultPrevented = true; }
}

for (const [id, element] of Object.entries(bundle.elements)) cells.set(id, new Element(element));
const byId = id => cells.get(id);
const document = new Element();
Object.assign(document, {
  getElementById: byId,
  querySelectorAll: () => Array.from(cells.values()).filter(cell => cell.getAttribute("role") === "tab"),
  createElement: tag => new Element({ tag }),
  documentElement: new Element(),
  body: new Element(),
  execCommand(command) {
    if (command !== "copy") return false;
    copied.push(this.activeElement.value);
    return true;
  }
});
document.body.dataset = {
  runUrl: bundle.body["data-run-url"], datasetUrl: bundle.body["data-dataset-url"],
  uploadBytes: bundle.body["data-upload-bytes"], requestBytes: bundle.body["data-request-bytes"]
};

const navigator = { clipboard: { async writeText(text) { copied.push(text); } } };
const sandbox = vm.createContext({
  document, navigator, window: {}, Event, Blob, TextDecoder, TextEncoder, AbortController, performance,
  URL: { createObjectURL(value) { blob = value; return "blob:fixture"; }, revokeObjectURL() {} },
  localStorage: { getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value) },
  getComputedStyle: () => ({ lineHeight: "24px" }),
  clearTimeout, setTimeout: (callback, delay) => setTimeout(callback, Math.min(delay, 12)),
  async fetch(path, options) {
    assert.equal(options.method, "POST");
    assert.equal(options.headers["Content-Type"], "application/json");
    const payload = JSON.parse(options.body);
    calls.push({ path, payload });
    if (delayNext) {
      const delay = delayNext;
      delayNext = null;
      await delay;
    }
    if (rejectFetch) throw new Error("connection lost");
    const fixture = fixtures.find(item => item.path === path &&
      Object.keys(payload).every(key => item.payload[key] === payload[key]));
    assert.ok(fixture, "No Flask response for " + path + " " + JSON.stringify(payload));
    return { ok: fixture.status < 400, async text() { return fixture.response; } };
  }
});

const tick = () => new Promise(resolve => setTimeout(resolve, 25));
const press = (id, key, properties = {}) => byId(id).fire("keydown", { key, ...properties });
const click = id => byId(id).click();

function change(id, value, event = "input") {
  byId(id).value = value;
  byId(id).fire(event);
}

function file(name, content) {
  const bytes = new TextEncoder().encode(content);
  return { name, size: bytes.length, async arrayBuffer() { return bytes.buffer; } };
}

function tab(id) {
  click("tab-" + id);
  assert.equal(byId("tab-" + id).getAttribute("aria-selected"), "true");
  assert.equal(byId("output-" + id).hidden, false);
}

function delegated(id, selector, dataset = {}) {
  return byId(id).fire("click", { target: { dataset, closest: candidate => candidate === selector ? { dataset } : null } });
}

async function verify() {
  for (const script of bundle.scripts) vm.runInContext(script, sandbox);
  await tick();
  assert.equal(calls.length, 2);
  assert.equal(byId("examples").value, "filter");
  assert.equal(document.documentElement.dataset.theme, "dark");
  assert.match(byId("dataset-stats").textContent, /7 rows · 5 columns/);
  assert.match(byId("preview").innerHTML, /INT/);
  assert.equal(byId("preview-size").value, "5");
  assert.doesNotMatch(byId("preview").innerHTML, /Monitor/);
  assert.match(byId("result").innerHTML, /Laptop.*Desk Chair/);
  assert.match(byId("run-stats").textContent, /2 rows.*tokens.*ms round trip/);
  assert.match(byId("code-display").innerHTML, /sql-keyword/);
  assert.match(byId("gutter").innerHTML, /<span>6<\/span>/);

  click("theme");
  assert.equal(document.documentElement.dataset.theme, "light");
  assert.equal(byId("theme-text").textContent, "Dark mode");
  assert.equal(JSON.parse([...storage.values()][0]).theme, "light");
  click("theme");
  assert.equal(document.documentElement.dataset.theme, "dark");
  click("docs-open");
  assert.equal(byId("docs").open, true);
  // Native dialog form submission closes the dialog independently of the app script.
  assert.equal(byId("docs-close").tagName, "button");
  byId("docs").close();
  assert.equal(document.activeElement, byId("docs-open"));

  press("workspace-divider", "ArrowRight");
  assert.equal(byId("workspace-divider").getAttribute("aria-valuenow"), "61");
  byId("workspace-divider").fire("pointerdown", { button: 0, pointerId: 1, clientX: 600 });
  byId("workspace-divider").fire("pointermove", { pointerId: 1, clientX: 650 });
  byId("workspace-divider").fire("lostpointercapture");
  assert.equal(byId("workspace").properties.get("--editor-share"), "66fr");
  assert.equal(JSON.parse([...storage.values()][0]).split, 66);

  for (const [option, expected] of [
    ["projection", "inventory_value"], ["boolean", "in_stock"], ["wildcard", "SELECT *"], ["filter", bundle.initial]
  ]) {
    change("examples", option, "change");
    assert.ok(byId("query").value.includes(expected));
    assert.equal(byId("examples").value, option);
  }
  assert.equal(calls.length, 2);
  click("copy-query");
  await tick();
  assert.equal(copied.at(-1), bundle.initial);
  navigator.clipboard = null;
  click("copy-query");
  await tick();
  assert.equal(copied.at(-1), bundle.initial);

  click("clear-query");
  assert.equal(byId("query").value, "");
  assert.equal(byId("examples").value, "");
  click("run");
  assert.match(byId("query-error").textContent, /Enter a SQL query/);
  change("query", "SELECT (");
  assert.equal(byId("examples").value, "custom");
  assert.equal(byId("result-count").textContent, "Query failed · Previous run");
  assert.match(byId("result").innerHTML, /previous query failed/);
  byId("query").setSelectionRange(8, 8);
  press("query", "Enter");
  assert.equal(byId("query").value, "SELECT (\n  ");
  change("query", "SELECT (2)");
  byId("query").setSelectionRange(8, 8);
  byId("query").fire("keyup");
  assert.equal((byId("code-display").innerHTML.match(/matched/g) ?? []).length, 2);
  assert.match(byId("cursor-position").textContent, /Ln 1, Col 9/);
  change("query", "SELECT '<script>alert(1)</script>'");
  assert.doesNotMatch(byId("code-display").innerHTML, /<script>/);

  change("query", bundle.selection);
  document.fire("keydown", { key: "Enter", ctrlKey: true });
  assert.equal(byId("run").disabled, true);
  await tick();
  assert.equal(byId("run").disabled, false);
  assert.match(byId("result").innerHTML, /product.*missing.*Laptop.*NULL/);
  click("copy-results");
  await tick();
  assert.equal(copied.at(-1), "product\tmissing\nLaptop\tNULL\nMouse\tNULL\n");
  click("export-results");
  assert.equal(downloads.at(-1).name, "minisql-results.csv");
  assert.equal(await downloads.at(-1).blob.text(), "product,missing\r\nLaptop,\r\nMouse,\r\n");

  click("explain");
  await tick();
  assert.equal(byId("tab-plan").getAttribute("aria-selected"), "true",
    JSON.stringify({ request: calls.at(-1), error: byId("query-error").textContent }));
  assert.match(byId("output-plan").innerHTML, /Scan.*Sort.*Limit.*Project/);
  tab("tokens");
  assert.match(byId("output-tokens").innerHTML, /EXPLAIN.*Lexeme|Lexeme.*EXPLAIN/);
  press("tab-tokens", "ArrowRight");
  assert.equal(document.activeElement, byId("tab-ast"));
  click("json-format");
  assert.equal(byId("ast").hidden, false);
  assert.match(byId("ast").textContent, /SelectStmt/);
  click("tree-format");
  click("optimized-ast");
  assert.equal(byId("optimized-ast").getAttribute("aria-pressed"), "true");
  click("original-ast");
  assert.equal(byId("original-ast").getAttribute("aria-pressed"), "true");
  tab("symbols");
  assert.match(byId("output-symbols").innerHTML, /Nullable.*price/);
  tab("optimizations");
  assert.match(byId("output-optimizations").innerHTML, /No optimizations applied/);
  press("tab-optimizations", "Home");
  assert.equal(document.activeElement, byId("tab-results"));
  press("tab-results", "End");
  assert.equal(document.activeElement, byId("tab-plan"));

  change("query", "-- first\nEXPLAIN " + bundle.selection);
  click("explain");
  await tick();
  assert.equal(calls.at(-1).payload.query, "-- first\nEXPLAIN " + bundle.selection);
  change("query", bundle.invalid);
  click("run");
  await tick();
  assert.match(byId("query-error").textContent, /Lexical error · Line 1, column 8/);
  assert.equal(byId("phase-lexical").dataset.state, "failed");
  assert.equal(byId("phase-syntax").dataset.state, "unavailable");
  assert.match(byId("output-tokens").innerHTML, /1 token/);
  assert.match(byId("code-display").innerHTML, /diagnostic-range">@/);
  assert.equal(byId("query").getAttribute("aria-invalid"), "true");
  click("explain");
  await tick();
  assert.match(byId("query-error").textContent, /Line 1, column 8/);
  assert.equal(byId("copy-results").disabled, true);
  rejectFetch = true;
  click("run");
  await tick();
  assert.match(byId("query-error").textContent, /Could not load/);
  rejectFetch = false;
  let release;
  delayNext = new Promise(resolve => { release = resolve; });
  click("run");
  change("query", bundle.selection);
  click("run");
  await tick();
  release();
  await tick();
  assert.match(byId("result").innerHTML, /Laptop/);
  assert.equal(byId("query-error").hidden, true);

  click("dataset-source");
  assert.equal(byId("csv").hidden, false);
  change("csv", bundle.edited);
  await tick();
  assert.equal(byId("dataset-name").textContent, "sample_products.csv (edited)");
  click("dataset-preview");
  assert.match(byId("preview").innerHTML, /FLOAT.*3\.5.*NULL/);
  change("csv", "id,id\n1,2");
  await tick();
  assert.match(byId("dataset-error").textContent, /Duplicate CSV header/);
  click("reset-dataset");
  await tick();
  assert.equal(byId("csv").value, bundle.sample);

  click("choose-csv");
  assert.equal(byId("csv-file").clicks, 1);
  byId("csv-file").fire("change", { target: { files: [file("wrong.txt", "")] } });
  assert.match(byId("dataset-error").textContent, /\.csv extension/);
  byId("csv-file").fire("change", { target: {
    files: [{ name: "not-utf8.csv", async arrayBuffer() { return new Uint8Array([255]).buffer; } }]
  } });
  await tick();
  assert.match(byId("dataset-error").textContent, /UTF-8 CSV/);
  byId("csv-file").fire("change", { target: { files: [file("bad.csv", "")] } });
  await tick();
  assert.match(byId("dataset-stats").textContent, /No data/);
  byId("csv-file").fire("change", { target: { files: [file("uploaded.csv", bundle.upload)] } });
  await tick();
  assert.equal(byId("dataset-name").textContent, "uploaded.csv");
  assert.match(byId("dataset-stats").textContent, /27 rows/);
  assert.equal(byId("preview-size").value, "5");
  assert.match(byId("preview").innerHTML, /9007199254740993/);

  const dataset = byId("dataset-panel");
  const dropFile = file("dropped.csv", bundle.upload);
  const transfer = { types: ["Files"], files: [dropFile] };
  dataset.fire("dragenter", { dataTransfer: transfer });
  assert.equal(dataset.classList.has("is-dragging"), true);
  assert.equal(dataset.fire("dragover", { dataTransfer: transfer }).defaultPrevented, true);
  dataset.fire("dragleave");
  assert.equal(dataset.classList.has("is-dragging"), false);
  dataset.fire("drop", { dataTransfer: { files: [dropFile, dropFile] } });
  assert.match(byId("dataset-error").textContent, /one CSV file/);
  dataset.fire("drop", { dataTransfer: transfer });
  await tick();
  assert.equal(byId("dataset-name").textContent, "dropped.csv");

  change("query", bundle.wildcard);
  tab("results");
  click("run");
  await tick();
  assert.match(byId("result-count").textContent, /27 rows/);
  assert.match(byId("result").innerHTML, /9007199254740993/);
  assert.doesNotMatch(byId("result").innerHTML, /Item 27/);
  click("next-page");
  assert.equal(byId("page-range").textContent, "26–27 of 27");
  assert.match(byId("result").innerHTML, /Item 27/);
  click("previous-page");
  assert.equal(byId("page-range").textContent, "1–25 of 27");
  click("export-results");
  const exported = await downloads.at(-1).blob.text();
  assert.match(exported, /9007199254740993,"Comma, Name"/);
  assert.match(exported, /27,Item 27/);
  change("query", bundle.noRows);
  assert.match(byId("result-count").textContent, /Previous run/);
  click("run");
  await tick();
  assert.match(byId("result").innerHTML, /without matching rows/);
  assert.match(byId("result-count").textContent, /0 rows/);

  await verifyVisualizations();
}

async function verifyVisualizations() {
  click("reset-dataset");
  change("query", bundle.nested);
  click("run");
  await tick();
  for (const stage of ["input", "lexical", "syntax", "semantic", "optimization", "execution", "results"]) {
    assert.equal(byId("phase-" + stage).dataset.state, "complete");
  }
  click("guided-toggle");
  assert.equal(byId("guided-panel").hidden, false);
  assert.equal(byId("guided-previous").disabled, true);
  assert.equal(byId("phase-input").getAttribute("aria-current"), "step");
  assert.equal(byId("input-artifact").textContent, bundle.nested);
  click("guided-next");
  assert.match(byId("guided-title").textContent, /2 \/ 7.*Lexical/);
  assert.match(byId("output-tokens").innerHTML, /kind-keyword.*Lexeme|Lexeme.*kind-keyword/);
  delegated("output-tokens", "[data-token-index]", { tokenIndex: "0" });
  assert.match(byId("output-tokens").innerHTML, /token-excerpt.*source-range">SELECT/);
  assert.match(byId("code-display").innerHTML, /source-range">SELECT/);
  click("guided-previous");
  assert.equal(byId("phase-input").getAttribute("aria-current"), "step");
  click("phase-results");
  assert.equal(byId("guided-next").disabled, true);
  click("guided-toggle");
  assert.equal(byId("guided-panel").hidden, true);

  click("phase-syntax");
  assert.match(byId("ast-surface").innerHTML, /<svg.*<path/);
  assert.match(byId("ast-surface").innerHTML, /ast-statement.*ast-operator.*ast-identifier/);
  assert.match(byId("ast-surface").innerHTML, /ast-changed/);
  click("ast-zoom-in");
  assert.match(byId("ast-summary").textContent, /125% zoom/);
  click("ast-zoom-out");
  assert.match(byId("ast-summary").textContent, /100% zoom/);
  click("ast-branch");
  assert.match(byId("ast-summary").textContent, /^1 of /);
  assert.equal(byId("ast-branch").textContent, "Expand branch");
  click("ast-branch");
  delegated("ast-surface", "[data-node-index]", { nodeIndex: "1" });
  assert.match(byId("ast-inspector").textContent, /SelectItem.*columns\.0/);
  click("ast-reset");
  assert.match(byId("ast-inspector").textContent, /SelectStmt/);
  const viewport = byId("ast-viewport");
  const left = viewport.scrollLeft;
  viewport.fire("pointerdown", { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
  viewport.fire("pointermove", { pointerId: 1, clientX: 70, clientY: 60 });
  viewport.fire("lostpointercapture");
  assert.equal(viewport.scrollLeft, left + 30);
  click("json-format");
  assert.equal(byId("ast").hidden, false);
  assert.match(byId("ast").textContent, /"BinaryOp"/);
  click("tree-format");
  assert.equal(byId("ast-visual").hidden, false);

  click("phase-semantic");
  assert.match(byId("output-symbols").innerHTML, /Resolved identifiers.*Resolved column/);
  const symbolOrder = Object.keys(JSON.parse(fixtures.find(item => item.payload.query === bundle.nested).response).symbol_table);
  delegated("output-symbols", "[data-symbol-index]", { symbolIndex: String(symbolOrder.indexOf("price")) });
  assert.match(byId("output-symbols").innerHTML, /References to price/);
  delegated("output-symbols", "[data-symbol-clear]");
  assert.match(byId("output-symbols").innerHTML, /Resolved identifiers/);

  click("phase-optimization");
  assert.match(byId("output-optimizations").innerHTML, /Constant folding.*Before.*\(2 \* 50\).*After.*100/);
  delegated("output-optimizations", "[data-rewrite-index]", { rewriteIndex: "0" });
  assert.equal(byId("phase-syntax").getAttribute("aria-current"), "step");
  assert.equal(byId("optimized-ast").getAttribute("aria-pressed"), "true");
  click("original-ast");
  assert.match(byId("ast-surface").innerHTML, /ast-changed/);
  click("phase-execution");
  assert.match(byId("output-plan").innerHTML, /Scan.*Rows in.*7.*Filter.*Sort.*Limit.*Project/);

  change("query", bundle.syntaxError);
  click("run");
  await tick();
  assert.equal(byId("phase-syntax").dataset.state, "failed");
  assert.equal(byId("phase-lexical").dataset.state, "complete");
  assert.match(byId("phase-diagnostic").textContent, /Syntax error/);
  click("phase-lexical");
  assert.match(byId("output-tokens").innerHTML, /WHERE/);

  change("query", bundle.semanticError);
  click("run");
  await tick();
  assert.equal(byId("phase-syntax").dataset.state, "complete");
  assert.equal(byId("phase-semantic").dataset.state, "failed");
  assert.match(byId("phase-diagnostic").textContent, /Did you mean price/);
  assert.match(byId("output-symbols").innerHTML, /Resolved identifiers.*name/);
  click("phase-syntax");
  assert.match(byId("ast-surface").innerHTML, /PRISE/);
  assert.equal(byId("optimized-ast").disabled, true);

  change("query", bundle.largeAst);
  click("run");
  await tick();
  click("phase-syntax");
  const large = JSON.parse(fixtures.find(item => item.payload.query === bundle.largeAst).response);
  const model = sandbox.window.MiniSQLTree;
  const index = model.indexTree(large.ast);
  assert.ok(index.size > 250);
  const { nodes, width } = model.layoutTree(index, new Set());
  assert.equal(nodes.length, index.size);
  assert.ok(width > 10000);
  for (const depth of new Set(nodes.map(node => node.depth))) {
    const row = nodes.filter(node => node.depth === depth).sort((a, b) => a.x - b.x);
    for (let i = 1; i < row.length; i++) assert.ok(row[i].x - row[i - 1].x >= 148);
  }
  assert.equal(byId("ast-expand").disabled, false);
  click("ast-expand");
  assert.match(byId("ast-summary").textContent, new RegExp("^" + index.size + " of " + index.size));
  click("phase-lexical");
  assert.match(byId("output-tokens").innerHTML, /1–80 of/);
  delegated("output-tokens", "[data-token-page]", { tokenPage: "1" });
  assert.match(byId("output-tokens").innerHTML, /81–160 of/);
  delegated("output-tokens", "[data-token-page]", { tokenPage: "-1" });
  assert.match(byId("output-tokens").innerHTML, /1–80 of/);
}

verify().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
