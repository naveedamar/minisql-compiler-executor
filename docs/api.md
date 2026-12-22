# MiniSQL HTTP API

The production API is served from [tryminisql.vercel.app](https://tryminisql.vercel.app/).
The workbench sends requests to the same origin. JSON body fields must be
nonempty strings. Source positions are one-based and may be `null`.

| Method and path | Behavior |
| --- | --- |
| `GET /` | Serves the workbench with the bundled sample dataset |
| `GET /favicon.ico` | Serves the MiniSQL icon |
| `GET /health` | Returns `{"status":"ok"}` for a running Flask instance |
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

Compiler diagnostics retain completed and partial stage artifacts within the
response budget. Non-finite floats serialize as JSON `null`.

## Preview a dataset

Send a JSON object containing `csv` and optionally an integer
`preview_rows` of 5, 10, 15, 20, or 25. The default is 5. Unsupported values
return HTTP 400. A successful response includes `columns`, `symbol_table`,
`rows`, `row_count`, and `error: null`. The typed rows are returned in
CSV order, up to the requested count. Counts and type inference use the
entire dataset. A CSV validation error from this route contains only the
diagnostic under `error`.

## Errors

| Status | Meaning |
| --- | --- |
| 400 | Malformed JSON, missing or invalid fields, or invalid Unicode text |
| 404 / 405 | Unknown API path or unsupported method |
| 413 | Body exceeds the application or upstream request limit |
| 415 | Request media type is not JSON |
| 422 | CSV, lexical, syntax, semantic, execution-limit, or response-size diagnostic |
| 500 | Runtime failure, including out-of-range arithmetic, or unexpected server error |

API diagnostics have `phase`, `message`, `line`, `col`, and `suggestions`.
Flask HTTP errors under `/api` use the compiler report envelope and preserve
headers such as `Allow`. Unexpected exceptions produce a generic response and
are logged server-side.

## Request and resource limits

- The maximum JSON request body is 2 MiB (2,097,152 bytes), including field
  names, SQL, and JSON escaping. `MINISQL_MAX_REQUEST_BYTES` can lower the cap.
- The browser accepts UTF-8 `.csv` files up to 1 MiB (1,048,576 bytes) through
  both the upload control and drag-and-drop. The JSON API accepts CSV text,
  so it has no file metadata or filename to validate.
- All CSV text, including pasted and decoded file contents, is capped at
  1,048,576 Unicode code points, 10,000 data rows excluding the header, and
  128 columns. The Python CSV parser’s field size limit also applies. A
  multibyte text value can exceed 1 MiB when encoded and still fit the CSV
  character and JSON request limits.
- SQL is capped at 16,384 characters and 2,048 tokens, excluding end-of-input.
  Expression trees are limited to 64 levels, and excessive parser recursion
  yields a syntax diagnostic.
- Projection stops at 100,000 cells or a conservative 4 MiB estimated budget
  for result-row JSON. The complete serialized response on either POST route
  has a separate 4 MiB (4,194,304-byte) cap. It includes every artifact,
  result row, escape sequence, and the trailing newline.
- If a complete report cannot fit, the API returns HTTP 422 with a
  `Response` diagnostic and no partial artifacts or results. Use `LIMIT`,
  select fewer columns, or simplify the SQL. For preview responses, try
  fewer preview rows, shorter values, or fewer columns.

Vercel applies its own default 4.5 MB limits to incoming bodies and
non-streamed responses. A platform-level rejection can use Vercel’s error
format. [Vercel Function limits](https://vercel.com/docs/functions/limitations)
