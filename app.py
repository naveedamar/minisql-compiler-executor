from pathlib import Path
from flask import Flask, request, jsonify, render_template_string
from backend.compiler import compile_and_run

app = Flask(__name__)
SAMPLE_CSV = Path(__file__).parent / "sample_products.csv"

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>MiniSQL — Phase-Visualizing Compiler</title>
<style>
  :root {
    --bg: #0f172a;
    --panel: #1e293b;
    --border: #334155;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --ok: #34d399;
    --err: #f87171;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); }
  header { padding: 16px 24px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }
  header h1 { margin: 0; font-size: 1.25rem; color: var(--accent); }
  header span { color: var(--muted); font-size: 0.9rem; }
  main { padding: 20px 24px; max-width: 1400px; margin: 0 auto; }
  .controls { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
  .card h2 { margin: 0 0 10px 0; font-size: 0.95rem; color: var(--accent); text-transform: uppercase; letter-spacing: 0.04em; }
  textarea { width: 100%; background: #0b1120; color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 10px; font-family: monospace; font-size: 0.9rem; resize: vertical; }
  .actions { display: flex; gap: 10px; margin-top: 10px; align-items: center; }
  button { background: var(--accent); color: #0b1120; border: none; padding: 8px 16px; border-radius: 6px; font-weight: 600; cursor: pointer; }
  button:hover { opacity: 0.9; }
  .error-box { background: rgba(248,113,113,0.12); border: 1px solid var(--err); color: var(--err); padding: 12px; border-radius: 8px; margin-bottom: 16px; display: none; font-family: monospace; }
  .grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 16px; }
  pre { margin: 0; background: #0b1120; padding: 10px; border-radius: 6px; overflow: auto; max-height: 260px; font-size: 0.82rem; color: #cbd5e1; }
  table { width: 100%; border-collapse: collapse; font-size: 0.85rem; }
  th, td { border: 1px solid var(--border); padding: 6px 8px; text-align: left; }
  th { background: #0b1120; color: var(--accent); }
  .full { grid-column: 1 / -1; }
  .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; background: #0b1120; border: 1px solid var(--border); font-family: monospace; font-size: 0.78rem; margin: 2px; }
  @media (max-width: 900px) { .controls, .grid { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<header>
  <h1>MiniSQL</h1>
  <span>Phase-Visualizing Compiler &amp; Executor for CSV Data</span>
</header>
<main>
  <div class="controls">
    <div class="card">
      <h2>SQL Query</h2>
      <textarea id="query" rows="5">SELECT name, price, category FROM products WHERE price > 2 * 50 AND NOT (stock = 0) ORDER BY price DESC LIMIT 5;</textarea>
      <div class="actions">
        <button onclick="runQuery()">Run Query</button>
        <button onclick="loadSample('EXPLAIN SELECT name, price FROM products WHERE price > 2 * 50 OR FALSE;')">EXPLAIN Sample</button>
      </div>
    </div>
    <div class="card">
      <h2>CSV Data</h2>
      <textarea id="csv" rows="5">{{ sample_csv }}</textarea>
      <div class="actions">
        <input type="file" id="csvFile" accept=".csv" onchange="uploadCsv(event)">
      </div>
    </div>
  </div>

  <div id="error" class="error-box"></div>

  <div class="grid">
    <div class="card full">
      <h2>Execution Result</h2>
      <div id="result"></div>
    </div>
    <div class="card">
      <h2>1. Tokens (Lexer)</h2>
      <div id="tokens"></div>
    </div>
    <div class="card">
      <h2>2. Abstract Syntax Tree (Parser)</h2>
      <pre id="ast"></pre>
    </div>
    <div class="card">
      <h2>3. Symbol Table (Semantic)</h2>
      <div id="symbols"></div>
    </div>
    <div class="card">
      <h2>4. Optimizations &amp; Execution Plan</h2>
      <pre id="plan"></pre>
    </div>
  </div>
</main>
<script>
function loadSample(q) {
  document.getElementById('query').value = q;
  runQuery();
}
function uploadCsv(e) {
  const file = e.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => { document.getElementById('csv').value = reader.result; };
  reader.readAsText(file);
}
function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}
async function runQuery() {
  const query = document.getElementById('query').value;
  const csv = document.getElementById('csv').value;
  const res = await fetch('/api/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, csv })
  });
  const data = await res.json();
  const errBox = document.getElementById('error');
  if (data.error) {
    errBox.style.display = 'block';
    const pos = data.error.line ? ` (line ${data.error.line}, col ${data.error.col})` : '';
    const sug = data.error.suggestions && data.error.suggestions.length ? ` Did you mean: ${data.error.suggestions.join(', ')}?` : '';
    errBox.textContent = `[${data.error.phase} Error]${pos}: ${data.error.message}${sug}`;
  } else {
    errBox.style.display = 'none';
  }
  document.getElementById('tokens').innerHTML = data.tokens.map(t => `<span class="pill">${escapeHtml(t.type)}: ${escapeHtml(JSON.stringify(t.value))}</span>`).join('');
  document.getElementById('ast').textContent = data.ast ? JSON.stringify(data.ast, null, 2) : '';
  const symEntries = Object.values(data.symbol_table || {});
  document.getElementById('symbols').innerHTML = symEntries.length
    ? `<table><tr><th>Column</th><th>Inferred Type</th></tr>${symEntries.map(s => `<tr><td>${escapeHtml(s.name)}</td><td>${escapeHtml(s.type)}</td></tr>`).join('')}</table>`
    : '';
  const planLines = [];
  if (data.optimizations && data.optimizations.length) {
    planLines.push('Optimizations:');
    data.optimizations.forEach(o => planLines.push('  - ' + o));
  } else {
    planLines.push('Optimizations: (none)');
  }
  if (data.plan && data.plan.length) {
    planLines.push('\nExecution Plan:');
    data.plan.forEach((p, idx) => planLines.push(`  ${idx + 1}. ${p}`));
  }
  document.getElementById('plan').textContent = planLines.join('\n');
  const cols = data.columns || [];
  const rows = data.rows || [];
  document.getElementById('result').innerHTML = cols.length
    ? `<table><tr>${cols.map(c => `<th>${escapeHtml(c)}</th>`).join('')}</tr>${rows.map(r => `<tr>${cols.map(c => `<td>${escapeHtml(r[c] === null ? 'NULL' : r[c])}</td>`).join('')}</tr>`).join('')}</table>`
    : '<span style="color:#94a3b8">No rows</span>';
}
runQuery();
</script>
</body>
</html>
"""

@app.route("/")
def index():
    csv_text = SAMPLE_CSV.read_text(encoding="utf-8") if SAMPLE_CSV.exists() else ""
    return render_template_string(HTML, sample_csv=csv_text)

@app.route("/api/run", methods=["POST"])
def api_run():
    payload = request.get_json(force=True) or {}
    query = payload.get("query", "")
    csv_text = payload.get("csv", "")
    return jsonify(compile_and_run(query, csv_text))

if __name__ == "__main__":
    app.run(debug=False)
