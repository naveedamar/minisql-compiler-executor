(() => {
  "use strict";

  const { Editor, escapeHtml } = window.MiniSQLEditor;
  const { AstTree, comparisonPaths } = window.MiniSQLTree;
  const { phases, tokensView, symbolsView, optimizationView, planView } = window.MiniSQLViz;
  const byId = id => document.getElementById(id);
  const number = new Intl.NumberFormat();
  const sampleName = "sample_products.csv";
  const resultPageSize = 25;
  const maxCsvFileBytes = Number(document.body.dataset.uploadBytes);
  const maxRequestBytes = Number(document.body.dataset.requestBytes);
  const preferenceKey = "minisql-workbench-v1";
  const query = byId("query");
  const exampleSelect = byId("examples");
  const csv = byId("csv");
  const previewSize = byId("preview-size");
  const maxPreviewRows = Number(previewSize.getAttribute("data-max-rows"));
  const sampleCsv = csv.value;
  const editor = new Editor(query, byId("code-display"), byId("gutter"), byId("cursor-position"));
  const tree = new AstTree(byId);
  const result = byId("result");
  const datasetPanel = byId("dataset-panel");
  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  const examples = {
    filter: query.defaultValue,
    projection: "SELECT name, price, price * stock AS inventory_value\nFROM products\nORDER BY price * stock DESC\nLIMIT 5;",
    boolean: "SELECT name, price >= 100 AS premium, NOT (stock = 0) AS in_stock\nFROM products\nORDER BY price DESC;",
    wildcard: "SELECT *\nFROM products\nLIMIT 10;"
  };

  function syncExampleSelection() {
    const source = query.value;
    const example = Object.entries(examples).find(([, sql]) => sql === source);
    exampleSelect.value = example?.[0] ?? (source.trim() ? "custom" : "");
  }

  function readPreferences() {
    try {
      return JSON.parse(localStorage.getItem(preferenceKey)) || {};
    } catch {
      return {};
    }
  }

  const preferences = readPreferences();
  let theme = preferences.theme === "light" ? "light" : "dark";
  let split = Number.isFinite(preferences.split) ? Math.max(35, Math.min(72, preferences.split)) : 59;
  let activeTab = tabs.some(tab => tab.id === preferences.tab) ? preferences.tab : "tab-results";
  let datasetView = preferences.datasetView === "source" ? "source" : "preview";
  let astView = "parsed";
  let astFormat = "tree";
  let astReport;
  let astChanges;
  let renderedAst;
  let guided = false;
  let selectedToken = null;
  let tokenStart = 0;
  let selectedSymbol = null;
  let submittedSource = null;
  let prefixLines = 0;
  let datasetName = sampleName;
  let datasetEdited = false;
  let uploadVersion = 0;
  let previewTimer;
  let previewRequest;
  let datasetPreview = null;
  let previewSizeLimited = false;
  let runRequest;
  let report = null;
  let resultPage = 0;
  let stale = false;

  function savePreferences() {
    try {
      localStorage.setItem(preferenceKey, JSON.stringify({ theme, split, tab: activeTab, datasetView }));
    } catch {
      // The workbench also runs with browser storage disabled.
    }
  }

  function applyTheme() {
    document.documentElement.dataset.theme = theme;
    const light = theme === "light";
    byId("theme-text").textContent = light ? "Dark mode" : "Light mode";
    byId("theme-icon").textContent = light ? "◐" : "☼";
  }

  function applySplit() {
    const workspace = byId("workspace");
    workspace.style.setProperty("--editor-share", split + "fr");
    workspace.style.setProperty("--dataset-share", (100 - split) + "fr");
    const divider = byId("workspace-divider");
    divider.setAttribute("aria-valuenow", String(split));
    divider.setAttribute("aria-valuetext", split + "% editor width");
  }

  function status(state, message, stats = "") {
    byId("status-dot").dataset.state = state;
    byId("status").textContent = message;
    byId("run-stats").textContent = stats;
  }

  function count(value, singular, plural = singular + "s") {
    return number.format(value) + " " + (value === 1 ? singular : plural);
  }

  function describeError(error) {
    if (!error) return "";
    const position = error.line ? " · Line " + error.line + (error.col ? ", column " + error.col : "") : "";
    const suggestions = error.suggestions?.length ? " Did you mean " + error.suggestions.join(", ") + "?" : "";
    return error.phase + " error" + position + " — " + error.message + suggestions;
  }

  function message(id, text) {
    const element = byId(id);
    element.textContent = text;
    element.hidden = !text;
  }

  function empty(text) {
    return '<p class="empty">' + escapeHtml(text) + '</p>';
  }

  function presentCell(value) {
    if (value === null) return '<td class="null">NULL</td>';
    const attrs = typeof value === "number" ? ' class="cell-number"' : "";
    return "<td" + attrs + ">" + escapeHtml(value ?? "") + "</td>";
  }

  function dataTable(columns, rows, options = {}) {
    const schema = options.schema;
    const headings = columns.map(name => '<th scope="col">' + escapeHtml(name) +
      (schema ? '<span class="cell-type">' + escapeHtml(schema[name]?.type ?? "") + '</span>' : "") + '</th>');
    const start = options.start ?? 0;
    return '<table><thead><tr><th scope="col" class="row-number" aria-label="Row">#</th>' + headings.join("") +
      '</tr></thead><tbody>' + rows.map((row, index) =>
        '<tr><th scope="row" class="row-number">' + number.format(start + index + 1) + "</th>" +
        columns.map(name => presentCell(row[name])).join("") + "</tr>"
      ).join("") + "</tbody></table>";
  }

  async function requestJSON(url, payload, signal) {
    const body = JSON.stringify(payload);
    if (body.length * 3 > maxRequestBytes && new TextEncoder().encode(body).length > maxRequestBytes) {
      return { error: { phase: "Request", message: "The JSON request exceeds " +
        number.format(maxRequestBytes) + " bytes. Use a smaller dataset or query." } };
    }
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      signal
    });
    // Match whole JSON strings as well as numbers so digit sequences inside strings stay untouched.
    const json = (await response.text()).replace(
      /"(?:\\.|[^"\\])*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/gs,
      token => /^-?\d+$/.test(token) && !Number.isSafeInteger(Number(token)) ? JSON.stringify(token) : token
    );
    const data = JSON.parse(json);
    if (!response.ok && !data?.error) throw new Error("Unexpected API response");
    return data;
  }

  function setDatasetView(view) {
    datasetView = view;
    byId("dataset-preview").setAttribute("aria-pressed", String(view === "preview"));
    byId("dataset-source").setAttribute("aria-pressed", String(view === "source"));
    byId("preview").hidden = view !== "preview";
    csv.hidden = view !== "source";
    previewSize.hidden = view !== "preview";
    savePreferences();
  }

  function updateDatasetName() {
    const name = byId("dataset-name");
    name.textContent = datasetName + (datasetEdited ? " (edited)" : "");
    name.title = name.textContent;
  }

  function renderPreview() {
    const { columns, rows, row_count, symbol_table } = datasetPreview;
    byId("dataset-stats").textContent = count(row_count, "row") + " · " + count(columns.length, "column");
    byId("preview").innerHTML = dataTable(columns, rows.slice(0, Number(previewSize.value)), { schema: symbol_table }) +
      (rows.length ? "" : empty("This dataset contains headers and no data rows."));
  }

  function cancelPreviewRequest() {
    previewRequest?.abort();
    previewRequest = null;
  }

  async function updatePreview(source, requestedRows = maxPreviewRows) {
    cancelPreviewRequest();
    const task = new AbortController();
    previewRequest = task;
    const load = rows => requestJSON(document.body.dataset.datasetUrl, { csv: source, preview_rows: rows }, task.signal);
    try {
      let preview = await load(requestedRows);
      if (previewRequest !== task) return;
      if (preview.error?.phase === "Response") {
        previewSizeLimited = true;
        const selectedRows = Number(previewSize.value);
        if (selectedRows < requestedRows) {
          preview = await load(selectedRows);
          if (previewRequest !== task) return;
        }
      }
      if (preview.error) {
        message("dataset-error", describeError(preview.error));
        byId("dataset-stats").textContent = previewSizeLimited ? "Preview unavailable" : "Invalid dataset";
        byId("preview").innerHTML = empty(previewSizeLimited ?
          "Choose fewer preview rows or use a smaller CSV." : "Check the CSV source and try again.");
        return;
      }
      datasetPreview = preview;
      renderPreview();
    } catch {
      if (previewRequest !== task || task.signal.aborted) return;
      byId("dataset-stats").textContent = "Preview unavailable";
      byId("preview").innerHTML = empty("Could not load the dataset preview.");
      message("dataset-error", "Check your connection or try reopening the dataset.");
    } finally {
      if (previewRequest === task) previewRequest = null;
    }
  }

  function schedulePreview(delay = 0) {
    clearTimeout(previewTimer);
    cancelPreviewRequest();
    datasetPreview = null;
    previewSizeLimited = false;
    message("dataset-error", "");
    const source = csv.value;
    if (!source.trim()) {
      byId("dataset-stats").textContent = "No data";
      byId("preview").innerHTML = empty("Upload a CSV, load the sample, or edit the CSV source.");
      return;
    }
    byId("dataset-stats").textContent = "Reading dataset…";
    byId("preview").innerHTML = empty("Reading dataset…");
    if (delay) previewTimer = setTimeout(() => updatePreview(source), delay);
    else updatePreview(source);
  }

  function replaceDataset(value, name) {
    csv.value = value;
    datasetName = name;
    datasetEdited = false;
    updateDatasetName();
    setDatasetView("preview");
    invalidateRun();
    schedulePreview();
  }

  async function upload(file) {
    if (!file) return;
    const version = ++uploadVersion;
    if (!/\.csv$/i.test(file.name)) {
      message("dataset-error", "Choose a file with a .csv extension.");
      return;
    }
    if (file.size > maxCsvFileBytes) {
      message("dataset-error", "Choose a CSV file no larger than " + number.format(maxCsvFileBytes) + " bytes.");
      return;
    }
    try {
      const bytes = await file.arrayBuffer();
      const value = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes);
      if (version === uploadVersion) replaceDataset(value, file.name);
    } catch {
      if (version === uploadVersion) message("dataset-error", "Could not read this file as UTF-8 CSV.");
    }
  }

  function renderAst() {
    const ast = astView === "optimized" ? report?.optimized_ast : report?.ast;
    const newRun = astReport !== report;
    if (newRun) {
      astReport = report;
      astChanges = comparisonPaths(report?.bound_ast, report?.optimized_ast, report?.optimization_steps);
    }
    byId("ast").hidden = astFormat !== "json";
    byId("ast-visual").hidden = astFormat !== "tree";
    byId("tree-format").setAttribute("aria-pressed", String(astFormat === "tree"));
    byId("json-format").setAttribute("aria-pressed", String(astFormat === "json"));
    byId("original-ast").setAttribute("aria-pressed", String(astView === "parsed"));
    byId("optimized-ast").setAttribute("aria-pressed", String(astView === "optimized"));
    byId("optimized-ast").disabled = !report?.optimized_ast;
    if (astFormat === "json" && renderedAst !== (ast ?? null)) {
      byId("ast").textContent = ast ? JSON.stringify(ast, null, 2) : "No AST available for this run.";
      renderedAst = ast ?? null;
    } else if (astFormat === "tree") {
      tree.set(ast, astChanges, tree.changed !== astChanges);
    }
  }

  function renderPhase() {
    if (activeTab === null) {
      byId("input-label").textContent = report?.query ? "Submitted SQL" : "Current SQL draft";
      byId("input-artifact").textContent = report?.query ?? query.value;
    } else if (activeTab === "tab-tokens") {
      byId("output-tokens").innerHTML = tokensView(report?.tokens ?? [], selectedToken, tokenStart, report?.query);
    } else if (activeTab === "tab-ast") {
      renderAst();
    } else if (activeTab === "tab-symbols") {
      byId("output-symbols").innerHTML = symbolsView(report, selectedSymbol);
    } else if (activeTab === "tab-optimizations") {
      byId("output-optimizations").innerHTML = optimizationView(report);
    } else if (activeTab === "tab-plan") {
      byId("output-plan").innerHTML = planView(report?.operators ?? []);
    }
  }

  function renderPipeline() {
    const index = phases.findIndex(([, tab]) => tab === activeTab);
    const [selected, , title, description] = phases[index];
    for (const [phase] of phases) {
      const button = byId("phase-" + phase);
      const state = report?.phases?.[phase] ?? "unavailable";
      button.dataset.state = state;
      if (phase === selected) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
      byId("state-" + phase).textContent = { complete: "Completed", failed: "Failed", unavailable: "Unavailable" }[state];
    }
    message("phase-diagnostic", report?.phases?.[selected] === "failed" ? byId("query-error").textContent ||
      describeError(report.error) : "");
    byId("guided-toggle").setAttribute("aria-pressed", String(guided));
    byId("guided-panel").hidden = !guided;
    byId("guided-title").textContent = (index + 1) + " / " + phases.length + " · " + title;
    byId("guided-description").textContent = description;
    byId("guided-previous").disabled = index === 0;
    byId("guided-next").disabled = index === phases.length - 1;
  }

  function setTab(id, focus = false) {
    activeTab = id;
    byId("output-input").hidden = id !== null;
    for (const tab of tabs) {
      const selected = tab.id === id;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected || (id === null && tab.id === "tab-results") ? 0 : -1;
      byId(tab.getAttribute("aria-controls")).hidden = !selected;
      if (selected && focus) tab.focus();
    }
    if (id !== "tab-tokens") editor.highlightSource(null, null);
    renderPhase();
    renderPipeline();
    savePreferences();
  }

  function selectPhase(phase) {
    setTab(phases.find(([id]) => id === phase)[1]);
    const rail = byId("pipeline");
    const viewport = rail.getBoundingClientRect();
    const selected = byId("phase-" + phase).getBoundingClientRect();
    if (selected.left < viewport.left) rail.scrollLeft += selected.left - viewport.left - 8;
    if (selected.right > viewport.right) rail.scrollLeft += selected.right - viewport.right + 8;
  }

  function stepPhase(offset) {
    const index = phases.findIndex(([, tab]) => tab === activeTab);
    const next = phases[index + offset];
    if (next) {
      selectPhase(next[0]);
      if (index + offset === 0 || index + offset === phases.length - 1) byId("phase-" + next[0]).focus();
    }
  }

  function selectToken(index) {
    const token = report?.tokens?.[index];
    if (!token) return;
    selectedToken = index;
    if (query.value === submittedSource && token.line > prefixLines) {
      editor.highlightSource(token.line - prefixLines, token.col, token.lexeme);
    } else {
      editor.highlightSource(null, null);
    }
    renderPhase();
    byId("output-tokens").querySelector?.('[data-token-index="' + index + '"]')?.focus({ preventScroll: true });
  }

  function renderResults() {
    const rows = report?.rows ?? [];
    const columns = report?.columns ?? [];
    const start = resultPage * resultPageSize;
    const end = Math.min(start + resultPageSize, rows.length);
    const failed = Boolean(report?.error);
    const loading = Boolean(runRequest);
    const previousRun = stale ? " · Previous run" : "";
    byId("copy-results").disabled = loading || failed || columns.length === 0;
    byId("export-results").disabled = byId("copy-results").disabled;
    byId("result-count").textContent = loading ? "Running query…" :
      report ? (failed ? "Query failed" : count(rows.length, "row")) + previousRun : "No query run";
    byId("pagination").hidden = failed || rows.length <= resultPageSize;
    byId("previous-page").disabled = resultPage === 0;
    byId("next-page").disabled = end >= rows.length;
    byId("page-range").textContent = rows.length ? number.format(start + 1) + "–" + number.format(end) + " of " + number.format(rows.length) : "";
    if (failed) result.innerHTML = empty(stale ? "The previous query failed. Run the current query to refresh." :
      "Query failed. Review the diagnostic above the editor controls.");
    else if (columns.length) result.innerHTML = dataTable(columns, rows.slice(start, end), { start }) +
      (rows.length ? "" : empty("Query completed without matching rows."));
    else result.innerHTML = empty(loading ? "Waiting for the compiler…" : "Run a query to see results.");
  }

  function running(value) {
    byId("run").disabled = value;
    byId("explain").disabled = value;
    byId("run-label").textContent = value ? "Running…" : "Run Query";
    byId("compiler").setAttribute("aria-busy", String(value));
  }

  function invalidateRun() {
    const interrupted = Boolean(runRequest);
    if (runRequest) runRequest.abort();
    runRequest = null;
    running(false);
    editor.showDiagnostic(null, null);
    query.removeAttribute("aria-invalid");
    message("query-error", "");
    if (activeTab === null && !report?.query) renderPhase();
    if (stale && !interrupted) return;
    stale = Boolean(report);
    renderPipeline();
    byId("output-mode").textContent = stale ? "Previous run" : "";
    status("idle", stale ? "Inputs changed · run to refresh" : interrupted ? "Run canceled" : "Ready");
    renderResults();
  }

  async function run(explain = false) {
    if (runRequest) return;
    const source = query.value;
    const dataset = csv.value;
    if (!source.trim() || !dataset.trim()) {
      report = {
        query: source, phases: { input: "failed" },
        error: { phase: "Input", message: !source.trim() ? "Enter a SQL query." : "Add a CSV dataset before running." }
      };
      resultPage = 0;
      stale = false;
      byId("output-mode").textContent = "";
      message("query-error", describeError(report.error));
      if (!source.trim()) query.setAttribute("aria-invalid", "true");
      selectPhase("input");
      renderResults();
      status("error", "Input required");
      (source.trim() ? byId("choose-csv") : query).focus();
      return;
    }

    const task = new AbortController();
    runRequest = task;
    report = null;
    stale = false;
    resultPage = 0;
    selectedToken = null;
    tokenStart = 0;
    selectedSymbol = null;
    astView = "parsed";
    editor.highlightSource(null, null);
    message("query-error", "");
    query.removeAttribute("aria-invalid");
    editor.showDiagnostic(null, null);
    byId("output-mode").textContent = "";
    status("busy", "Running query…");
    running(true);
    renderResults();
    renderPhase();
    renderPipeline();
    const started = performance.now();
    const firstToken = explain && editor.tokens.find(token => !["plain", "comment"].includes(token.kind));
    const prefix = explain && firstToken?.value.toUpperCase() !== "EXPLAIN" ? "EXPLAIN\n" : "";
    try {
      const response = await requestJSON(document.body.dataset.runUrl, { query: prefix + source, csv: dataset }, task.signal);
      if (runRequest !== task) return;
      report = response;
      submittedSource = source;
      prefixLines = prefix ? 1 : 0;
    } catch {
      if (runRequest !== task || task.signal.aborted) return;
      report = { error: { phase: "Request", message: "Could not load the compiler response. Try again." } };
    }
    runRequest = null;
    running(false);
    const elapsed = number.format(Math.round(performance.now() - started)) + " ms round trip";
    if (report.error) {
      const sqlDiagnostic = ["Lexical", "Syntax", "Semantic", "Runtime"].includes(report.error.phase);
      const error = { ...report.error };
      if (sqlDiagnostic && error.line && prefix) error.line = Math.max(1, error.line - 1);
      if (sqlDiagnostic) {
        query.setAttribute("aria-invalid", "true");
        editor.showDiagnostic(error.line, error.col);
      }
      message("query-error", describeError(error));
      status("error", "Query failed", elapsed);
      const failed = phases.find(([id]) => report.phases?.[id] === "failed");
      if (failed) selectPhase(failed[0]);
    } else {
      byId("output-mode").textContent = report.explain ? "EXPLAIN" : "SELECT";
      const stats = count(report.rows.length, "row") + " · " + count(report.tokens.length, "token") + " · " + elapsed;
      status("success", report.explain ? "Explain complete" : "Query complete", stats);
      if (explain || report.explain) setTab("tab-plan");
    }
    renderResults();
    renderPhase();
    renderPipeline();
  }

  function delimited(columns, rows, separator, lineEnding) {
    function field(value) {
      if (value === null || value === undefined) return separator === "\t" ? "NULL" : "";
      const text = String(value);
      return text.includes(separator) || /["\r\n]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text;
    }
    return [columns, ...rows.map(row => columns.map(name => row[name]))]
      .map(values => values.map(field).join(separator)).join(lineEnding) + lineEnding;
  }

  async function copyText(text, label) {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(text);
    } catch {
      const active = document.activeElement;
      const input = document.createElement("textarea");
      input.value = text;
      input.setAttribute("readonly", "");
      input.className = "clipboard-buffer";
      document.body.append(input);
      input.select();
      let copied = false;
      try {
        copied = Boolean(document.execCommand?.("copy"));
      } catch {
        // Reports the failure below when neither clipboard path is available.
      } finally {
        input.remove();
        active?.focus();
      }
      if (!copied) {
        status("error", "Clipboard unavailable");
        return;
      }
    }
    status("success", label, byId("run-stats").textContent);
  }

  function exportResults() {
    if (byId("export-results").disabled) return;
    const data = delimited(report.columns, report.rows, ",", "\r\n");
    const url = URL.createObjectURL(new Blob([data], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "minisql-results.csv";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status("success", "CSV downloaded", byId("run-stats").textContent);
  }

  function on(id, event, handler) {
    byId(id).addEventListener(event, handler);
  }

  on("theme", "click", () => {
    theme = theme === "dark" ? "light" : "dark";
    applyTheme();
    savePreferences();
  });

  const docs = byId("docs");
  on("docs-open", "click", () => docs.showModal());
  docs.addEventListener("click", event => { if (event.target === docs) docs.close(); });
  docs.addEventListener("close", () => byId("docs-open").focus());

  on("examples", "change", () => {
    const example = examples[exampleSelect.value];
    if (example && example !== query.value) {
      editor.setValue(example);
      query.focus();
    }
  });
  on("query", "input", () => {
    syncExampleSelection();
    invalidateRun();
  });
  on("run", "click", () => run());
  on("explain", "click", () => run(true));
  on("clear-query", "click", () => {
    editor.setValue("");
    query.focus();
  });
  on("copy-query", "click", () => {
    if (query.value) copyText(query.value, "SQL copied");
    else status("idle", "No SQL to copy");
  });
  document.addEventListener("keydown", event => {
    if (!docs.open && event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing) {
      event.preventDefault();
      if (!event.repeat) run();
    }
  });

  on("dataset-preview", "click", () => setDatasetView("preview"));
  on("dataset-source", "click", () => setDatasetView("source"));
  on("preview-size", "change", () => {
    const size = Number(previewSize.value);
    if (datasetPreview && datasetPreview.rows.length >= Math.min(size, datasetPreview.row_count)) {
      if (previewSizeLimited) {
        cancelPreviewRequest();
        message("dataset-error", "");
      }
      renderPreview();
    } else if (previewSizeLimited) {
      message("dataset-error", "");
      byId("preview").innerHTML = empty("Reading dataset…");
      updatePreview(csv.value, size);
    }
  });
  on("choose-csv", "click", () => byId("csv-file").click());
  on("csv-file", "change", event => {
    upload(event.target.files[0]);
    event.target.value = "";
  });
  on("reset-dataset", "click", () => {
    uploadVersion++;
    replaceDataset(sampleCsv, sampleName);
  });
  on("csv", "input", () => {
    uploadVersion++;
    datasetEdited = true;
    updateDatasetName();
    invalidateRun();
    schedulePreview(240);
  });

  let dragDepth = 0;
  datasetPanel.addEventListener("dragenter", event => {
    if (!Array.from(event.dataTransfer?.types ?? []).includes("Files")) return;
    event.preventDefault();
    dragDepth++;
    datasetPanel.classList.add("is-dragging");
  });
  datasetPanel.addEventListener("dragover", event => {
    if (!Array.from(event.dataTransfer?.types ?? []).includes("Files")) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  });
  datasetPanel.addEventListener("dragleave", () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (!dragDepth) datasetPanel.classList.remove("is-dragging");
  });
  datasetPanel.addEventListener("drop", event => {
    const files = event.dataTransfer?.files;
    if (!files?.length) return;
    event.preventDefault();
    dragDepth = 0;
    datasetPanel.classList.remove("is-dragging");
    if (files.length > 1) message("dataset-error", "Drop one CSV file at a time.");
    else upload(files[0]);
  });

  const divider = byId("workspace-divider");
  let resizing = null;
  function setSplit(value) {
    split = Math.round(Math.max(35, Math.min(72, value)));
    applySplit();
  }
  divider.addEventListener("pointerdown", event => {
    if (event.button !== 0) return;
    const workspace = byId("workspace").getBoundingClientRect();
    resizing = { id: event.pointerId, x: event.clientX, split, width: workspace.width - divider.offsetWidth };
    divider.setPointerCapture(event.pointerId);
  });
  divider.addEventListener("pointermove", event => {
    if (resizing?.id === event.pointerId) setSplit(resizing.split + (event.clientX - resizing.x) / resizing.width * 100);
  });
  divider.addEventListener("lostpointercapture", () => {
    resizing = null;
    savePreferences();
  });
  divider.addEventListener("keydown", event => {
    const sizes = { ArrowLeft: split - 2, ArrowRight: split + 2, Home: 35, End: 72 };
    if (!Object.hasOwn(sizes, event.key)) return;
    event.preventDefault();
    setSplit(sizes[event.key]);
    savePreferences();
  });

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => setTab(tab.id));
    tab.addEventListener("keydown", event => {
      const targets = {
        ArrowLeft: (index + tabs.length - 1) % tabs.length,
        ArrowRight: (index + 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1
      };
      if (!Object.hasOwn(targets, event.key)) return;
      event.preventDefault();
      setTab(tabs[targets[event.key]].id, true);
    });
  });

  for (const [phase] of phases) on("phase-" + phase, "click", () => selectPhase(phase));
  on("guided-toggle", "click", () => {
    guided = !guided;
    if (guided) selectPhase("input");
    else renderPipeline();
  });
  on("guided-previous", "click", () => stepPhase(-1));
  on("guided-next", "click", () => stepPhase(1));
  on("output-tokens", "click", event => {
    const token = event.target.closest?.("[data-token-index]");
    if (token) selectToken(Number(token.dataset.tokenIndex));
    const page = event.target.closest?.("[data-token-page]");
    if (page) {
      const offset = Number(page.dataset.tokenPage);
      tokenStart += offset * 80;
      renderPhase();
      const output = byId("output-tokens");
      output.querySelector?.('[data-token-page="' + offset + '"]:not(:disabled)')?.focus({ preventScroll: true });
    }
  });
  on("output-symbols", "click", event => {
    const button = event.target.closest?.("[data-symbol-index]");
    const clear = event.target.closest?.("[data-symbol-clear]");
    if (!button && !clear) return;
    const column = button ? Object.values(report.symbol_table)[Number(button.dataset.symbolIndex)].name : null;
    selectedSymbol = selectedSymbol === column ? null : column;
    renderPhase();
    const output = byId("output-symbols");
    const selector = button ? '[data-symbol-index="' + button.dataset.symbolIndex + '"]' : '[data-symbol-index]';
    output.querySelector?.(selector)?.focus({ preventScroll: true });
  });
  on("output-optimizations", "click", event => {
    const button = event.target.closest?.("[data-rewrite-index]");
    if (!button) return;
    const step = report?.optimization_steps?.[Number(button.dataset.rewriteIndex)];
    if (step) {
      astView = "optimized";
      astFormat = "tree";
      setTab("tab-ast");
      if (!tree.hasPath(step.path)) {
        astView = "parsed";
        renderAst();
      }
      tree.show(step.path);
    }
  });
  on("tree-format", "click", () => { astFormat = "tree"; renderAst(); tree.reveal(); });
  on("json-format", "click", () => { astFormat = "json"; renderAst(); });
  on("original-ast", "click", () => { astView = "parsed"; renderAst(); });
  on("optimized-ast", "click", () => { astView = "optimized"; renderAst(); });
  on("copy-results", "click", () => {
    if (!byId("copy-results").disabled) {
      copyText(delimited(report.columns, report.rows, "\t", "\n"), "Results copied");
    }
  });
  on("export-results", "click", exportResults);
  on("previous-page", "click", () => { resultPage--; renderResults(); });
  on("next-page", "click", () => { resultPage++; renderResults(); });

  applyTheme();
  applySplit();
  setDatasetView(datasetView);
  syncExampleSelection();
  setTab(activeTab);
  schedulePreview();
  run();
})();
