# Contributing to MiniSQL

Set up a virtual environment using the [README](README.md#install-and-run).
Install the development dependencies and the Playwright Chromium build.

```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest -ra
```

Use Node.js 22 for the JavaScript checks. On Linux, use
`python -m playwright install --with-deps chromium` when browser system
libraries are missing. The full suite includes both Node.js and Chromium.
The Node.js tests are skipped when Node.js is missing, and the Chromium
tests are skipped when Playwright is missing.

To match the standalone CI syntax check on Linux or macOS, run the following.

```sh
for file in public/static/*.js tests/*.cjs; do node --check "$file" || exit 1; done
```

In PowerShell, run the following.

```powershell
Get-ChildItem public/static/*.js, tests/*.cjs | ForEach-Object {
  node --check $_.FullName
  if ($LASTEXITCODE -ne 0) { throw "JavaScript syntax check failed" }
}
```

Include regression coverage when changing grammar, semantics, optimizer
rules, API response shapes, or workbench interactions. For optimizer
changes, compare results and diagnostics with `optimize=False`. Keep the
[SQL grammar](docs/sql-grammar.md) and [API reference](docs/api.md) in sync
with the implementation.

The browser suite starts a temporary Flask server on loopback. Set
`MINISQL_SCREENSHOT_DIR=docs/images` in your shell and run
`python -m pytest tests/test_browser.py -k desktop` to recapture the README
screenshots. Set `MINISQL_CHROMIUM_EXECUTABLE` only when testing with an
installed Chromium or Chrome binary in place of the Playwright build.
