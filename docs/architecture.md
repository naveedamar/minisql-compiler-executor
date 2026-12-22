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
| Presentation | `app.py`, `templates/`, `static/` | JSON report and browser visualizations |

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

Install `requirements-production.txt` in a virtual environment. Waitress is
a WSGI server available on Windows, Linux, and macOS. Use the following
loopback command for a local production-server check.

```sh
waitress-serve --listen=127.0.0.1:8000 --max-request-body-size=2097152 app:app
```

The WSGI app starts with Flask debug disabled. Set
`MINISQL_MAX_REQUEST_BYTES` in the process environment before startup only
when overriding the default 2 MiB JSON body cap. Supply a positive integer in
bytes and coordinate it with the Waitress and reverse-proxy body limits.
The server or proxy can reject oversized bodies before Flask, in which case
the response may use that server's error format. MiniSQL uses no session
secret or database credentials.

Deployment in Phase 6 includes selecting the host and configuring HTTPS,
upstream request limits, request timeouts, and deployment-specific concurrency
and monitoring. [Flask deployment guide](https://flask.palletsprojects.com/en/stable/deploying/), [Waitress options](https://docs.pylonsproject.org/projects/waitress/en/stable/arguments.html)
