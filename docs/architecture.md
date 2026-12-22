# Compiler architecture

MiniSQL accepts a SQL statement and the text of one CSV dataset. Flask serves the
workbench and exposes a stateless JSON API. The browser keeps presentation
preferences in local storage and sends query and CSV text to the same origin.

| Stage | Implementation | Output |
| --- | --- | --- |
| Input | `backend/csv_data.py` | Headers and validated CSV records |
| Lexical | `backend/lexer.py` | Tokens with original lexemes and source positions |
| Syntax | `backend/parser.py`, `backend/ast_nodes.py` | Parsed AST from a predictive recursive-descent parser |
| Semantic | `backend/semantic.py` | Inferred schema, bindings, and bound AST |
| Optimization | `backend/optimizer.py`, `backend/expressions.py` | Optimized AST and ordered rewrite trace |
| Execution | `backend/executor.py` | Operator trace, labels, and projected rows |
| Presentation | `app.py`, `templates/`, `public/` | JSON report and browser visualizations |

`backend/compiler.py` orchestrates the stages. It keeps separate snapshots of
the parsed, bound, and optimized trees. The semantic pass validates both sides
of Boolean expressions and assigns stable output labels before rewriting.
The optimizer folds constants with the runtime evaluator and preserves
three-valued logic and left-to-right evaluation. Run
`compile_and_run(query, csv_text, optimize=False)` to compare the bound
tree with the normal optimized path.

The executor scans and converts typed rows, filters, sorts stably, applies the
limit, and projects values. Scan and projection always appear in the plan.
The filter, sort, and limit appear when present in the statement. The trace
records actual input and output counts. A failed stage retains artifacts
recorded earlier so the workbench can show where execution stopped.

The browser paginates tokens and results and collapses parts of large ASTs by
default. AST JSON and tree markup are rendered when their respective views are
shown. HTML-generating renderers escape displayed values, while text-only
surfaces use `textContent`.

## Production readiness

Vercel’s Flask preset detects the module-level `app` in `app.py` and
installs `requirements.txt` on the native Python runtime. The project uses
the platform defaults, so it has no `vercel.json`. CSS and JavaScript live
in `public/static/` and the favicon lives in `public/`, which Vercel serves
through its CDN. Local Flask serves the same files at the same URLs.
`templates/index.html` and `sample_products.csv` are used by the Python
function to render the initial workbench. [Vercel Flask guide](https://vercel.com/docs/frameworks/backend/flask)

Flask starts with debug disabled. `MINISQL_MAX_REQUEST_BYTES` optionally
lowers the 2 MiB request cap before startup. MiniSQL holds submitted data
and compiler state in request memory and uses no server sessions, database,
or persistent upload storage. API responses are marked `no-store`.
`/health` returns a small liveness response without running the compiler.

The executor bounds result cells and estimates result-row JSON size before
appending rows. The HTTP layer then counts the bytes of escaped JSON as the
entire report is encoded. If the response would exceed 4 MiB, the server
returns a structured 422 diagnostic without sending a partial report.
This keeps buffered responses below Vercel’s 4.5 MB platform limit.
[API limits](api.md#request-and-resource-limits), [Vercel Function limits](https://vercel.com/docs/functions/limitations)
