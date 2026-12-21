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

The frontend syntax test uses Node.js when available and is skipped otherwise.

## Column names and API responses

CSV headers must be unique under case-insensitive column lookup. Output labels
must also be unique, including aliases that differ only in case. Use distinct
`AS` aliases when selecting a column or expression more than once. Unaliased
labels are set before optimization so folding does not rename result columns.

`POST /api/run` expects an `application/json` object with non-empty string
fields `query` and `csv`. All API responses use the compiler report format.
The `error` field is `null` on success (200). Otherwise, it includes `phase`,
`message`, `line`, `col`, and `suggestions`. Invalid request bodies return
400, non-JSON media types return 415, SQL or CSV diagnostics return 422, and
unexpected errors return 500. Reports encode non-finite numbers as JSON
`null`. This affects serialization only and leaves expression evaluation
unchanged.

## Grammar (LL(1)) & FIRST/FOLLOW Summary

```
Query       -> EXPLAIN? SelectStmt ';'? EOF
SelectStmt  -> SELECT SelectList FROM IDENT WhereClause? OrderClause? LimitClause?
SelectList  -> '*' | SelectItem (',' SelectItem)*
SelectItem  -> OrExpr (AS IDENT)?
OrderClause -> ORDER BY OrderItem (',' OrderItem)*
OrderItem   -> ArithExpr (ASC | DESC)?
LimitClause -> LIMIT NUMBER
OrExpr      -> AndExpr (OR AndExpr)*
AndExpr     -> NotExpr (AND NotExpr)*
NotExpr     -> NOT NotExpr | Comparison
Comparison  -> ArithExpr (CompOp ArithExpr)?
ArithExpr   -> Term (('+' | '-') Term)*
Term        -> Factor (('*' | '/' | '%') Factor)*
Factor      -> ('+' | '-') Factor | '(' OrExpr ')' | IDENT | NUMBER | STRING | TRUE | FALSE | NULL
```
