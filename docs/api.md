# MiniSQL HTTP API

All requests are same-origin in the workbench. JSON body fields must be
nonempty strings. Source positions are one-based and may be `null`.

| Method and path | Behavior |
| --- | --- |
| `GET /` | Serves the workbench with the bundled sample dataset |
| `GET /favicon.ico` | Serves the MiniSQL icon |
| `POST /api/run` | Compiles and executes a query |
| `POST /api/dataset` | Validates a CSV and returns schema and preview |
| `OPTIONS /api/run` | Returns an empty compiler report and `Allow: POST, OPTIONS` |
| `OPTIONS /api/dataset` | Returns `{"error": null}` and `Allow: POST, OPTIONS` |

## Run a query

Send a JSON object with `query` and `csv` and set
`Content-Type: application/json`.

```json
{"query":"SELECT id, qty * 2 AS doubled FROM data","csv":"id,qty\n1,4\n2,6\n"}
```

A successful response has `error: null` and includes the following fields.

| Fields | Meaning |
| --- | --- |
| `query`, `explain` | Submitted SQL and whether the parser saw `EXPLAIN` |
| `tokens`, `ast`, `bound_ast`, `optimized_ast` | Lexer and compiler artifacts |
| `symbol_table`, `bindings`, `wildcard_columns` | Inferred types, resolved names, and wildcard expansions |
| `optimizations`, `optimization_steps` | Human-readable rewrite log and structured rewrite paths |
| `plan`, `operators` | Plan labels and operator traces with status and input/output counts |
| `columns`, `rows` | Ordered result labels and row objects keyed by label |
| `phases` | `input`, `lexical`, `syntax`, `semantic`, `optimization`, `execution`, and `results`, each marked `complete`, `failed`, or `unavailable` |

Artifacts from completed stages and partial artifacts from the failed stage
are retained in compiler errors. Non-finite floats serialize as JSON `null`.

## Preview a dataset

Send a JSON object containing `csv`. A successful response includes
`columns`, `symbol_table`, `rows`, `row_count`, and `error: null`. The preview
includes up to six typed rows. Counts and type inference use the entire dataset.
A CSV validation error from this route contains only the diagnostic under
`error`.

## Errors

| Status | Meaning |
| --- | --- |
| 400 | Malformed JSON, missing or invalid fields, or invalid Unicode text |
| 404 / 405 | Unknown API path or unsupported method |
| 413 | Body exceeds the application or upstream request limit |
| 415 | Request media type is not JSON |
| 422 | CSV, lexical, syntax, semantic, or execution-limit diagnostic |
| 500 | Runtime failure, including out-of-range arithmetic, or unexpected server error |

API diagnostics have `phase`, `message`, `line`, `col`, and `suggestions`.
Flask HTTP errors under `/api` use the compiler report envelope and preserve
headers such as `Allow`. Unexpected exceptions produce a generic response and
are logged server-side.

## Request and resource limits

- Default JSON body cap is 2 MiB. [Runtime configuration](architecture.md#production-readiness)
- CSV caps are 1,048,576 characters, 10,000 data rows, and 128 columns. The
  browser upload control caps files at 1 MiB. The standard Python CSV field
  size limit also applies.
- SQL is capped at 16,384 characters and 2,048 tokens, excluding end-of-input.
  Expression trees are limited to 64 levels, and excessive parser recursion
  yields a syntax diagnostic.
- Results are capped at 100,000 cells and a conservative 4 MiB estimated JSON
  budget for result rows. Use `LIMIT` or select fewer columns when reaching
  either result cap.
