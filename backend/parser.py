from .errors import MiniSQLError
from .ast_nodes import (
    SelectStmt, SelectItem, OrderByItem,
    BinaryOp, UnaryOp, Identifier, Literal, Star,
)

class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    @property
    def current(self):
        return self.tokens[self.pos]

    def peek(self, offset=1):
        idx = self.pos + offset
        if idx < len(self.tokens):
            return self.tokens[idx]
        return self.tokens[-1]

    def match(self, *types):
        if self.current.type in types:
            tok = self.current
            self.pos += 1
            return tok
        return None

    def expect(self, token_type, message=None):
        if self.current.type == token_type:
            tok = self.current
            self.pos += 1
            return tok
        msg = message or f"Expected '{token_type}', got '{self.current.lexeme or self.current.type}'"
        raise MiniSQLError("Syntax", msg, self.current.line, self.current.col)

    def parse(self):
        explain = False
        if self.match("EXPLAIN"):
            explain = True

        stmt = self.parse_select_stmt()
        stmt.explain = explain

        self.match(";")
        if self.current.type != "EOF":
            raise MiniSQLError(
                "Syntax",
                f"Unexpected token '{self.current.lexeme or self.current.type}'",
                self.current.line,
                self.current.col,
            )
        return stmt

    def parse_select_stmt(self):
        sel_tok = self.expect("SELECT", "Query must start with SELECT")
        columns = self.parse_select_list()
        self.expect("FROM", "Expected FROM clause")
        table_tok = self.expect("IDENT", "Expected table name after FROM")

        where_expr = None
        if self.match("WHERE"):
            where_expr = self.parse_or_expr()

        order_by = []
        if self.match("ORDER"):
            self.expect("BY", "Expected BY after ORDER")
            order_by = self.parse_order_list()

        limit = None
        if self.match("LIMIT"):
            lim_tok = self.expect("NUMBER", "Expected non-negative integer after LIMIT")
            if not isinstance(lim_tok.value, int) or lim_tok.value < 0:
                raise MiniSQLError("Syntax", "LIMIT must be a non-negative integer", lim_tok.line, lim_tok.col)
            limit = lim_tok.value

        return SelectStmt(
            columns=columns,
            table=table_tok.value,
            where=where_expr,
            order_by=order_by,
            limit=limit,
            line=sel_tok.line,
            col=sel_tok.col,
        )

    def parse_select_list(self):
        if self.match("*"):
            return [SelectItem(Star(self.tokens[self.pos - 1].line, self.tokens[self.pos - 1].col))]

        items = [self.parse_select_item()]
        while self.match(","):
            items.append(self.parse_select_item())
        return items

    def parse_select_item(self):
        expr = self.parse_or_expr()
        alias = None
        if self.match("AS"):
            alias_tok = self.expect("IDENT", "Expected alias name after AS")
            alias = alias_tok.value
        return SelectItem(expr=expr, alias=alias)

    def parse_order_list(self):
        items = [self.parse_order_item()]
        while self.match(","):
            items.append(self.parse_order_item())
        return items

    def parse_order_item(self):
        expr = self.parse_arith_expr()
        direction = "ASC"
        if self.match("ASC"):
            direction = "ASC"
        elif self.match("DESC"):
            direction = "DESC"
        return OrderByItem(expr=expr, direction=direction)

    def parse_or_expr(self):
        node = self.parse_and_expr()
        while self.current.type == "OR":
            tok = self.match("OR")
            right = self.parse_and_expr()
            node = BinaryOp("OR", node, right, tok.line, tok.col)
        return node

    def parse_and_expr(self):
        node = self.parse_not_expr()
        while self.current.type == "AND":
            tok = self.match("AND")
            right = self.parse_not_expr()
            node = BinaryOp("AND", node, right, tok.line, tok.col)
        return node

    def parse_not_expr(self):
        if self.current.type == "NOT":
            tok = self.match("NOT")
            operand = self.parse_not_expr()
            return UnaryOp("NOT", operand, tok.line, tok.col)
        return self.parse_comparison()

    def parse_comparison(self):
        left = self.parse_arith_expr()
        if self.current.type in ("=", "!=", "<>", "<", "<=", ">", ">="):
            tok = self.match("=", "!=", "<>", "<", "<=", ">", ">=")
            op = "!=" if tok.type == "<>" else tok.type
            right = self.parse_arith_expr()
            return BinaryOp(op, left, right, tok.line, tok.col)
        return left

    def parse_arith_expr(self):
        node = self.parse_term()
        while self.current.type in ("+", "-"):
            tok = self.match("+", "-")
            right = self.parse_term()
            node = BinaryOp(tok.type, node, right, tok.line, tok.col)
        return node

    def parse_term(self):
        node = self.parse_factor()
        while self.current.type in ("*", "/", "%"):
            tok = self.match("*", "/", "%")
            right = self.parse_factor()
            node = BinaryOp(tok.type, node, right, tok.line, tok.col)
        return node

    def parse_factor(self):
        if self.current.type in ("+", "-"):
            tok = self.match("+", "-")
            operand = self.parse_factor()
            return UnaryOp(tok.type, operand, tok.line, tok.col)

        if self.match("("):
            expr = self.parse_or_expr()
            self.expect(")", "Expected closing parenthesis ')'")
            return expr

        if self.current.type == "IDENT":
            tok = self.match("IDENT")
            return Identifier(tok.value, tok.line, tok.col)

        if self.current.type == "NUMBER":
            tok = self.match("NUMBER")
            dtype = "FLOAT" if isinstance(tok.value, float) else "INT"
            return Literal(tok.value, dtype, tok.line, tok.col)

        if self.current.type == "STRING":
            tok = self.match("STRING")
            return Literal(tok.value, "STRING", tok.line, tok.col)

        if self.current.type == "TRUE":
            tok = self.match("TRUE")
            return Literal(True, "BOOL", tok.line, tok.col)

        if self.current.type == "FALSE":
            tok = self.match("FALSE")
            return Literal(False, "BOOL", tok.line, tok.col)

        if self.current.type == "NULL":
            tok = self.match("NULL")
            return Literal(None, "NULL", tok.line, tok.col)

        raise MiniSQLError(
            "Syntax",
            f"Unexpected token '{self.current.lexeme or self.current.type}' in expression",
            self.current.line,
            self.current.col,
        )
