(() => {
  "use strict";

  const { escapeHtml, sourceOffset } = window.MiniSQLEditor;
  const phases = [
    ["input", null, "SQL Input", "The compiler receives the submitted SQL and validates the supplied CSV dataset."],
    ["lexical", "tab-tokens", "Lexical Analysis", "The lexer scans the SQL into tokens. Select a lexeme to locate its source text."],
    ["syntax", "tab-ast", "Syntax Analysis", "The parser turns tokens into a tree that records grouping, precedence, and clause structure."],
    ["semantic", "tab-symbols", "Semantic Analysis", "The analyzer binds identifiers to CSV columns and checks expression types. Select a column to inspect its references."],
    ["optimization", "tab-optimizations", "Optimization", "The optimizer rewrites the bound tree. Each recorded step shows the expression immediately before and after the rewrite."],
    ["execution", "tab-plan", "Execution", "The executor runs the plan in order. Row counts come from the input and output of each operator."],
    ["results", "tab-results", "Results", "Projection produces the final ordered rows and column names."]
  ];

  const operatorPurpose = {
    Scan: "Read the dataset and convert cells to their inferred types.",
    Filter: "Keep rows whose predicate evaluates to TRUE.",
    Sort: "Order rows by the configured sort keys.",
    Limit: "Keep only the requested number of rows.",
    Project: "Evaluate the selected expressions and emit the output columns."
  };

  const rules = {
    constant_fold: ["Constant folding", "Evaluate a literal-only expression once using the runtime evaluator."],
    boolean_identity: ["Boolean identity", "Remove a Boolean operand that leaves the other operand’s value unchanged."],
    boolean_short_circuit: ["Boolean short-circuit", "Keep the determining left operand. Evaluation would skip the right operand."]
  };

  function empty(text) {
    return '<p class="empty">' + escapeHtml(text) + '</p>';
  }

  function tokenKind(type) {
    if (type === "IDENT") return ["identifier", "Identifier"];
    if (type === "NUMBER") return ["number", "Number"];
    if (type === "STRING") return ["string", "String"];
    if (type === "EOF") return ["boundary", "End of input"];
    if (["TRUE", "FALSE", "NULL"].includes(type)) return ["literal", "Literal"];
    if ("(),;".includes(type)) return ["boundary", "Punctuation"];
    if (/[A-Z]/.test(type)) return ["keyword", "Keyword"];
    return ["operator", "Operator"];
  }

  function sourceExcerpt(source, token) {
    if (typeof source !== "string" || !token) return "";
    const start = sourceOffset(source, token.line, token.col);
    if (start === null) return "";
    const end = start + token.lexeme.length;
    const from = start ? source.lastIndexOf("\n", start - 1) + 1 : 0;
    const nextLine = source.indexOf("\n", end);
    const to = nextLine < 0 ? source.length : nextLine;
    return '<pre class="token-excerpt" aria-label="Selected token in submitted SQL" tabindex="0">' +
      escapeHtml(source.slice(from, start)) + '<span class="source-range">' +
      escapeHtml(source.slice(start, end) || " ") + '</span>' + escapeHtml(source.slice(end, to)) + '</pre>';
  }

  function tokensView(tokens, selected, start = 0, source = null) {
    if (!tokens.length) return empty("No tokens were emitted.");
    const actual = tokens.filter(token => token.type !== "EOF").length;
    const token = tokens[selected];
    const detail = !token ? "" : token.type === "EOF"
      ? "Selected end-of-input marker." : "Selected " + tokenKind(token.type)[1].toLowerCase() +
        " at line " + token.line + ", column " + token.col + ".";
    const visible = tokens.slice(start, start + 80);
    return '<div class="viz-toolbar"><span>' + actual + (actual === 1 ? " token" : " tokens") +
      '</span><span class="muted" id="token-detail" role="status">' + escapeHtml(detail) + '</span></div>' +
      sourceExcerpt(source, token) +
      '<div class="viz-table"><table><thead><tr><th scope="col">Type</th><th scope="col">Lexeme</th>' +
      '<th scope="col">Value</th><th scope="col">Line</th><th scope="col">Column</th></tr></thead><tbody>' +
      visible.map((token, index) => {
        const [kind, label] = tokenKind(token.type);
        const lexeme = token.type === "EOF" ? "End of input" : JSON.stringify(token.lexeme);
        const value = token.type === "NUMBER" && typeof token.value === "string" ? token.value : JSON.stringify(token.value);
        const pressed = start + index === selected;
        return '<tr' + (pressed ? ' class="viz-selected"' : '') + '><td><span class="token-type kind-' + kind +
          '">' + label + '</span><span class="token-code">' + escapeHtml(token.type) +
          '</span></td><td><button class="viz-link" type="button" data-token-index="' + (start + index) +
          '" aria-pressed="' + pressed + '">' + escapeHtml(lexeme) + '</button></td><td class="mono">' + escapeHtml(value) +
          '</td><td>' + token.line + '</td><td>' + token.col + '</td></tr>';
      }).join("") + '</tbody></table></div>' +
      (tokens.length > 80 ? '<div class="pagination"><span>' + (start + 1) + '–' + (start + visible.length) +
        ' of ' + tokens.length + ' entries</span><div class="action-group"><button type="button" class="button" data-token-page="-1"' +
        (start === 0 ? ' disabled' : '') + '>Previous tokens</button><button type="button" class="button" data-token-page="1"' +
        (start + visible.length >= tokens.length ? ' disabled' : '') + '>Next tokens</button></div></div>' : '');
  }

  function symbolsView(report, selected) {
    const symbols = Object.values(report?.symbol_table ?? {});
    if (!symbols.length) return empty("No symbol table is available.");
    const bindings = report.bindings ?? [];
    const wildcard = report.wildcard_columns ?? [];
    const references = new Map(symbols.map(symbol => [symbol.name, 0]));
    bindings.forEach(item => references.set(item.column, (references.get(item.column) ?? 0) + 1));
    return '<div class="viz-table"><table><thead><tr><th scope="col">Column</th><th scope="col">Type</th>' +
      '<th scope="col">Nullable</th><th scope="col">References</th></tr></thead><tbody>' +
      symbols.map((symbol, index) => {
        const pressed = symbol.name === selected;
        const refs = references.get(symbol.name) + (wildcard.includes(symbol.name) ? " + *" : "");
        return '<tr' + (pressed ? ' class="viz-selected"' : '') + '><th scope="row"><button class="viz-link" type="button" data-symbol-index="' +
          index + '" aria-pressed="' + pressed + '">' + escapeHtml(symbol.name) + '</button></th><td class="mono">' + escapeHtml(symbol.type) +
          '</td><td>' + (symbol.nullable ? "Yes" : "No") + '</td><td>' + refs + '</td></tr>';
      }).join("") + '</tbody></table></div>' +
      '<div class="viz-toolbar"><strong>' + (selected ? 'References to ' + escapeHtml(selected) : 'Resolved identifiers') + '</strong>' +
      (selected ? '<button type="button" class="button" data-symbol-clear>Show all</button>' : '') + '</div>' +
      bindingTable(bindings.filter(item => !selected || item.column === selected), wildcard, selected);
  }

  function bindingTable(bindings, wildcard, selected) {
    const columns = selected ? wildcard.filter(name => name === selected) : wildcard;
    const wildcardNote = columns.length ? '<p class="viz-note"><code>*</code> selects ' +
      escapeHtml(columns.join(", ")) + '.</p>' : "";
    if (!bindings.length) return wildcardNote || empty("No explicit identifiers were resolved.");
    return wildcardNote + '<div class="viz-table"><table><thead><tr><th scope="col">Identifier</th>' +
      '<th scope="col">Resolved column</th><th scope="col">Line</th><th scope="col">Column</th></tr></thead><tbody>' +
      bindings.map(item => '<tr><td class="mono">' + escapeHtml(item.identifier) + '</td><td class="mono">' +
        escapeHtml(item.column) + '</td><td>' + item.line + '</td><td>' + item.col + '</td></tr>').join("") +
      '</tbody></table></div>';
  }

  function optimizationView(report) {
    const steps = report?.optimization_steps ?? [];
    if (!steps.length) return empty(report?.phases?.optimization === "complete" ?
      "No optimizations applied." : "No optimization steps are available.");
    return '<ol class="rewrite-list">' + steps.map((step, index) => {
      const [label, description] = rules[step.rule] ?? [step.rule, ""];
      return '<li><div class="rewrite-heading"><div><strong>' + escapeHtml(label) + '</strong><p>' +
        escapeHtml(description) + '</p></div><button type="button" class="button" data-rewrite-index="' +
        index + '">Locate in AST</button></div><div class="rewrite-pair"><div><span>Before</span><code>' +
        escapeHtml(step.before) + '</code></div><div><span>After</span><code>' + escapeHtml(step.after) +
        '</code></div></div></li>';
    }).join("") + '</ol>';
  }

  function planView(operators) {
    if (!operators.length) return empty("No execution plan is available.");
    return '<ol class="operator-flow" aria-label="Execution order">' + operators.map((step, index) => {
      const state = step.status === "complete" ? "Completed" : step.status === "failed" ? "Failed" : "Not reached";
      return '<li data-state="' + step.status + '"><div class="operator-heading"><strong>' + (index + 1) + '. ' +
        escapeHtml(step.operator) + '</strong><small>' + state + '</small></div><code>' +
        escapeHtml(step.configuration) + '</code><p>' + escapeHtml(operatorPurpose[step.operator] ?? "") +
        '</p>' + (step.input_rows === null ? '' : '<dl><dt>Rows in</dt><dd>' + step.input_rows +
        '</dd>' + (step.output_rows === null ? '' : '<dt>Rows out</dt><dd>' + step.output_rows + '</dd>') +
        '</dl>') + '</li>';
    }).join("") + '</ol>';
  }

  window.MiniSQLViz = { phases, tokensView, symbolsView, optimizationView, planView };
})();
