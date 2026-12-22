# MiniSQL

MiniSQL is a teaching compiler and browser workbench for a small, read-only
subset of SQL over CSV data. A single query returns its results and the
intermediate artifacts that explain how the compiler produced them.

**[Live Demo](https://tryminisql.vercel.app/)**

[![MiniSQL CI](https://github.com/naveedamar/minisql-compiler-executor/actions/workflows/ci.yml/badge.svg)](https://github.com/naveedamar/minisql-compiler-executor/actions/workflows/ci.yml)
[![Release v1.1.0](https://img.shields.io/badge/release-v1.1.0-blue)](docs/release-notes-v1.1.0.md)
[![Python 3.12–3.14](https://img.shields.io/badge/Python-3.12%E2%80%933.14-3776AB?logo=python&logoColor=white)](https://devguide.python.org/versions/)
[![Flask 3.x](https://img.shields.io/badge/Flask-3.x-3BABC3?logo=flask&logoColor=white)](https://flask.palletsprojects.com/en/stable/)
[![Deployed on Vercel](https://img.shields.io/badge/Vercel-deployed-000000?logo=vercel&logoColor=white)](https://tryminisql.vercel.app/)

## Features

- Edit SQL with syntax highlighting, bracket matching, and source diagnostics.
  Run with **Ctrl+Enter** or **Cmd+Enter**.
- Load the sample dataset, upload or drop a UTF-8 CSV, or edit the CSV source.
  Preview the first 5 rows by default, or choose 10, 15, 20, or 25. Column
  types and SQL execution use the entire dataset.
- Step through tokens, interactive syntax trees, the symbol table, optimization
  rewrites, and execution operators. **Explain** runs the query and opens the plan.
- Page through results, copy them, or export the complete result as CSV.
- Use either color theme and resize the editor and dataset panels on desktop.

## Compiler architecture

```mermaid
flowchart LR
    SQL["SQL text"] --> Lexer --> Parser
    CSV["CSV records"] --> Schema["CSV validation and type inference"]
    Parser -->|"Parsed AST"| Semantic["Semantic analysis"]
    Schema --> Semantic
    Semantic -->|"Bound AST"| Optimizer
    Optimizer -->|"Optimized AST"| Executor
    Schema -->|"Typed schema and input rows"| Executor
    Executor --> Results["Rows and operator trace"]
```

Python implements the compiler, Flask and Jinja serve the page and JSON API,
and plain JavaScript and CSS implement the workbench. Tests use pytest, Node.js
and Playwright with Chromium. [Compiler architecture](docs/architecture.md)

## Install and run

Clone the repository or download its source, then open a terminal in the
project directory. The examples use Python 3.13. You can also use 3.12 or 3.14.

**Windows (PowerShell)**

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

**Linux and macOS**

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open <http://127.0.0.1:5000> to load the workbench. The built-in sample should
run automatically. The local Flask server starts with debug mode disabled.

## Deploy to Vercel Hobby

The production workbench runs on Vercel Hobby. [Changelog](CHANGELOG.md)

1. Push the source to your GitHub repository and sign in to Vercel in your
   Hobby workspace.
2. Choose **Add New → Project** and import the repository. Set **Root
   Directory** to the repository root and confirm **Flask** as the framework
   preset. Leave build, install, and output overrides at their defaults.
3. Select **Deploy**. Vercel detects `app.py`, installs `requirements.txt`,
   and serves browser assets from `public/`. MiniSQL needs no credentials,
   storage integration, or custom environment variables.
4. Open the URL shown in the successful deployment. Check that `/health`
   returns `{"status":"ok"}`, `/favicon.ico` loads, and the home page runs the
   bundled sample. Upload a small CSV and check the results and AST views.
   Verify that an oversized API request returns a structured error when it
   reaches Flask.

To use Vercel’s CLI locally after installing it, install the Python
requirements and run `vercel dev` from the repository root. For an existing
Vercel project, first link the directory with `vercel link`. Use the local URL
printed by the CLI. [Vercel Flask guide](https://vercel.com/docs/frameworks/backend/flask)

## Supported SQL

`[EXPLAIN] SELECT … FROM dataset [WHERE …] [ORDER BY …] [LIMIT …]` supports
wildcard or expression projections, `AS` aliases, arithmetic, comparisons,
Boolean operators, and NULL literals. The name after `FROM` labels the active
CSV supplied with the request.

```sql
SELECT name, price * stock AS inventory_value
FROM products
WHERE stock > 0
ORDER BY price * stock DESC, name ASC
LIMIT 5;
```

```sql
EXPLAIN SELECT name, NOT (stock = 0) AS in_stock
FROM products
WHERE category = 'Electronics';
```

[SQL grammar, execution semantics, and CSV rules](docs/sql-grammar.md)

## Screenshots

Both images were captured from the running workbench using the bundled dataset.

![Dark theme showing the SQL editor, CSV preview, compiler pipeline, and query results](docs/images/workbench-dark.png)

![Light theme showing the optimized syntax tree and selected expression](docs/images/compiler-light.png)

## Testing

Install Node.js 22 for the JavaScript checks. Activate your virtual environment,
or use its Python executable in the commands below.

```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m coverage run --branch --source=app,backend -m pytest -ra
python -m coverage report -m
```

On Linux use `python -m playwright install --with-deps chromium` if browser
system libraries are missing. [Local checks and screenshot capture](CONTRIBUTING.md)

## Repository structure

| Path | Purpose |
| --- | --- |
| `app.py` | Flask entry point, HTML and JSON routes |
| `backend/` | CSV ingestion, compiler phases, and execution |
| `templates/`, `public/` | Jinja templates, CDN-ready styles and scripts, and favicon |
| `sample_products.csv` | Dataset loaded on startup |
| `tests/` | Compiler, API, JavaScript, and browser tests |
| `docs/` | Architecture, SQL and API reference, and screenshots |
| `.github/workflows/ci.yml` | Test and syntax checks for pushes and pull requests |

## Known limitations

- Each request works with one in-memory CSV. The grammar has no writes, joins,
  aggregates, grouping, subqueries, or quoted identifiers.
- CSV files can be up to 1 MiB. CSV text is limited to 1,048,576 characters,
  10,000 data rows, and 128 columns. The complete JSON request and response
  caps are 2 MiB and 4 MiB respectively. [API limits](docs/api.md#request-and-resource-limits)
- Inferred types apply to whole columns. Non-finite numbers serialize as JSON
  `null`. CSV exports preserve text as entered, including cells that
  spreadsheet software may interpret as formulas.
- The application has no accounts or persistent datasets. Browser storage is
  optional and holds workbench preferences only.
