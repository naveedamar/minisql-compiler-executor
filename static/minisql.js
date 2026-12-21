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
  try {
    const res = await fetch('/api/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, csv })
    });
    renderReport(await res.json());
  } catch {
    renderReport({ error: { phase: 'Request', message: 'Could not load the compiler response.' } });
  }
}
function renderReport(data) {
  const errBox = document.getElementById('error');
  if (data.error) {
    errBox.style.display = 'block';
    const pos = data.error.line ? ` (line ${data.error.line}, col ${data.error.col})` : '';
    const sug = data.error.suggestions && data.error.suggestions.length ? ` Did you mean: ${data.error.suggestions.join(', ')}?` : '';
    errBox.textContent = `[${data.error.phase} Error]${pos}: ${data.error.message}${sug}`;
  } else {
    errBox.style.display = 'none';
  }
  document.getElementById('tokens').innerHTML = (data.tokens || []).map(t => `<span class="pill">${escapeHtml(t.type)}: ${escapeHtml(JSON.stringify(t.value))}</span>`).join('');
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
