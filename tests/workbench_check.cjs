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
  runUrl: bundle.body["data-run-url"], datasetUrl: bundle.body["data-dataset-url"]
};

const navigator = { clipboard: { async writeText(text) { copied.push(text); } } };
const sandbox = vm.createContext({
  document, navigator, window: {}, Event, Blob, TextDecoder, AbortController, performance,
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
  return { name, async arrayBuffer() { return new TextEncoder().encode(content).buffer; } };
}

function tab(id) {
  click("tab-" + id);
  assert.equal(byId("tab-" + id).getAttribute("aria-selected"), "true");
  assert.equal(byId("output-" + id).hidden, false);
}

async function verify() {
  for (const script of bundle.scripts) vm.runInContext(script, sandbox);
  await tick();
  assert.equal(calls.length, 2);
  assert.equal(document.documentElement.dataset.theme, "dark");
  assert.match(byId("dataset-stats").textContent, /7 rows · 5 columns/);
  assert.match(byId("preview").innerHTML, /INT/);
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
  }
  click("copy-query");
  await tick();
  assert.equal(copied.at(-1), bundle.initial);
  navigator.clipboard = null;
  click("copy-query");
  await tick();
  assert.equal(copied.at(-1), bundle.initial);

  click("clear-query");
  assert.equal(byId("query").value, "");
  click("run");
  assert.match(byId("query-error").textContent, /Enter a SQL query/);
  change("query", "SELECT (");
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
  assert.match(byId("ast").textContent, /SelectStmt/);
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
  assert.equal(byId("preview-limit").textContent, "First 6 rows");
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
}

verify().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
