# MiniSQL

A phase-visualizing compiler and executor for a SQL subset over CSV data.

## Architecture

```
SQL Query -> Lexer -> Tokens -> Parser (LL(1)) -> AST -> Semantic Analyzer -> Optimizer -> Executor -> Result
```

## Setup & Run

```bash
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

## Run Tests

```bash
pytest
```

The frontend syntax and interaction tests use Node.js when available and are
skipped otherwise.

## Workbench

Run SQL with **Run Query** or **Ctrl+Enter** (**Cmd+Enter** on macOS). **Explain**
runs the query and opens its execution plan. The other compiler tabs show the
tokens, parsed and optimized ASTs, symbol table, optimization log, and results.
The results table preserves SQL row order, and copying or exporting includes all
result rows even when the table is paginated.

The compiler pipeline distinguishes completed phases, the phase that failed,
and phases that were not reached. **Guided mode** walks through the recorded
artifacts. Select a token to highlight the SQL it came from. The AST panel
switches between parsed and optimized trees or raw JSON and marks optimization
changes. Use the zoom buttons, drag or scroll the canvas, and expand or collapse
branches to inspect larger trees. The optimization panel links individual
rewrites back to the tree. Execution cards show operator row counts recorded
during the run.

Upload or drop a UTF-8 CSV file, edit **CSV source**, or choose **Load sample**.
The preview shows up to six typed rows and gives counts for the entire dataset.
The browser sends the CSV only to this application's Flask API. Browser storage
contains the theme, panel width, dataset view, and selected output tab.

## Column names and API responses

CSV headers must be unique under case-insensitive column lookup. Output labels
must also be unique, including aliases that differ only in case. Use distinct
`AS` aliases when selecting a column or expression more than once. Unaliased
labels are set before optimization so folding does not rename result columns.

`POST /api/run` expects an `application/json` object with non-empty string
fields `query` and `csv`. Query responses use the compiler report format.
The `error` field is `null` on success (200). Otherwise, it includes `phase`,
`message`, `line`, `col`, and `suggestions`. Invalid request bodies return
400, non-JSON media types return 415, SQL or CSV diagnostics return 422, and
unexpected errors return 500. Reports encode non-finite numbers as JSON
`null`. This affects serialization only and leaves expression evaluation
unchanged.

`POST /api/dataset` accepts a JSON object with a non-empty `csv` string. It uses
the compiler's CSV validation and type inference to return `columns`,
`symbol_table`, `row_count`, and up to six preview `rows` without executing SQL.

## SQL grammar

```ebnf
query       = [ "EXPLAIN" ], select, [ ";" ], EOF ;
select      = "SELECT", select-list, "FROM", IDENT,
              [ where ], [ order ], [ limit ] ;
select-list = "*" | select-item, { ",", select-item } ;
select-item = expression, [ "AS", IDENT ] ;
where       = "WHERE", expression ;
order       = "ORDER", "BY", order-item, { ",", order-item } ;
order-item  = expression, [ "ASC" | "DESC" ] ;
limit       = "LIMIT", INTEGER ;

expression  = and-expr, { "OR", and-expr } ;
and-expr    = not-expr, { "AND", not-expr } ;
not-expr    = "NOT", not-expr | comparison ;
comparison  = sum, [ ("=" | "!=" | "<>" | "<" | "<=" | ">" | ">="), sum ] ;
sum         = product, { ("+" | "-"), product } ;
product     = unary, { ("*" | "/" | "%"), unary } ;
unary       = ("+" | "-"), unary | primary ;
primary     = "(", expression, ")" | IDENT | INTEGER | DECIMAL | STRING |
              "TRUE" | "FALSE" | "NULL" ;
```

The recursive-descent parser uses one token of lookahead. An expression cannot
start with `*`, so one token distinguishes the two select-list alternatives.
`WHERE`, `ORDER`, and `LIMIT` distinguish optional clauses. Each repeated
expression group consumes its operator before parsing the next operand.
Binary arithmetic and Boolean chains associate left. Prefix operators nest to
the right, and a comparison contains at most one comparison operator.

Keywords are case-insensitive. Identifiers start with a letter or underscore
and continue with letters, numbers, or underscores. Numbers use decimal digits
and an optional decimal point, such as `.5` or `2.`. Scientific notation is
available in CSV type inference only. A sign in SQL is a unary operator, so
`LIMIT` accepts an unsigned integer literal. Single and double quotes delimit
strings. Double the matching quote to include it in the value. `--` starts a
comment through the end of the line. SQL positions count lines and columns from
one, with LF, CRLF, and CR each ending one line.

## Query behavior

- **Dataset binding.** Every request supplies one CSV dataset. The identifier
  after `FROM` names that dataset in the query and plan. It never opens a file
  or selects another dataset.
- **Names.** Columns bind to CSV headers case-insensitively, including Unicode
  case equivalents. Projection aliases label results. `WHERE` and `ORDER BY`
  resolve names against input headers, and a number in `ORDER BY` is a constant
  expression. Headers that are reserved words or contain spaces can appear in
  `SELECT *`. Quoted identifiers are unsupported.
- **Types and NULL.** Arithmetic accepts numeric or NULL operands.
  Comparisons allow matching types, mixed numeric types, or NULL. Arithmetic
  and comparisons with a NULL operand yield NULL. Division uses true division,
  remainder follows Python's sign convention, and division or remainder by
  zero yields NULL. `AND`, `OR`, and `NOT` use three-valued logic. A left
  `FALSE` short-circuits `AND`, and a left `TRUE` short-circuits `OR`.
  Semantic analysis still validates both operands. `WHERE` keeps only TRUE.
- **Execution.** The plan shows scan, optional filter, optional stable sort,
  optional limit, and projection in execution order. Sort keys use the same
  grammar as other expressions. Ties preserve the order established by later
  sort keys, then CSV order. NULL and NaN sort last in either direction, while
  infinities sort numerically. `LIMIT 0` yields no projected rows after filtering
  and sorting. `EXPLAIN` returns the plan and runs the query.
- **Optimization.** The parsed AST stays separate from name binding and
  rewrites. Constant folding uses the runtime evaluator, and Boolean rewrites
  preserve left-to-right evaluation and runtime errors. The Python entry point
  `compile_and_run(query, csv_text, optimize=False)` runs the bound tree directly
  for comparison.

## CSV format and inference

- Supply comma-delimited text with a header row. An initial UTF-8 BOM is
  accepted. Double quotes support commas, escaped quotes, and multiline cells.
  Completely blank lines outside quoted cells are ignored. Every data record
  must have the header's field count. Use an explicit empty field for a missing
  value. Invalid quote syntax and short or long records report their starting
  CSV line.
- Header names have surrounding whitespace removed and must be nonempty and
  unique under the same case-insensitive comparison used for column lookup.
  Text cells retain their original whitespace. For type inference and
  conversion, surrounding whitespace is ignored. Blank, whitespace-only,
  and case-insensitive `NULL` cells become NULL, including quoted cells.
- Inference uses the whole column. Non-null integer cells infer INT, numeric
  mixes infer FLOAT, exclusively `true`/`false` cells infer BOOL, and other mixes
  infer STRING. Integer-like values with leading zeros, such as `001`, are
  treated as text to preserve identifiers. Header-only and all-null columns
  infer NULL. The symbol table reports `nullable` when a NULL cell was observed.
