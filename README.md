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
