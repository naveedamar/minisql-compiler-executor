# SQL grammar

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
  preserve left-to-right evaluation and runtime errors. See [compiler architecture](architecture.md) for the Python entry point.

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

See [API limits](api.md#request-and-resource-limits) for size and complexity constraints.
