import difflib
from .errors import MiniSQLError
from .ast_nodes import BinaryOp, UnaryOp, Identifier, Literal, Star

def infer_value_type(raw):
    if raw is None:
        return "NULL"
    s = str(raw).strip()
    if s == "" or s.upper() == "NULL":
        return "NULL"
    if s.lower() in ("true", "false"):
        return "BOOL"
    digits = s.lstrip("+-")
    if len(digits) > 1 and digits.isdecimal() and int(digits[0]) == 0:
        return "STRING"
    try:
        int(s)
        return "INT"
    except ValueError:
        pass
    try:
        float(s)
        return "FLOAT"
    except ValueError:
        pass
    return "STRING"

def cast_value(raw, dtype):
    if raw is None:
        return None
    text = str(raw)
    s = text.strip()
    if s == "" or s.upper() == "NULL":
        return None
    if dtype == "INT":
        return int(s)
    if dtype == "FLOAT":
        return float(s)
    if dtype == "BOOL":
        return s.lower() == "true"
    return text

def infer_schema(headers, rows):
    symbol_table = {}
    for col in headers:
        seen = set()
        nullable = False
        for row in rows:
            t = infer_value_type(row.get(col))
            if t == "NULL":
                nullable = True
            else:
                seen.add(t)
        if not seen:
            col_type = "NULL"
        elif seen == {"INT"}:
            col_type = "INT"
        elif seen <= {"INT", "FLOAT"}:
            col_type = "FLOAT"
        elif seen == {"BOOL"}:
            col_type = "BOOL"
        else:
            col_type = "STRING"
        symbol_table[col] = {
            "name": col,
            "type": col_type,
            "nullable": nullable,
        }
    return symbol_table

def is_numeric(t):
    return t in ("INT", "FLOAT")

class SemanticAnalyzer:
    def __init__(self, symbol_table):
        self.symbol_table = symbol_table
        self.lookup = {k.casefold(): k for k in symbol_table}
        self.bindings = []
        self.wildcard_columns = []

    def resolve_column(self, name, line, col):
        canonical = self.lookup.get(name.casefold())
        if canonical is None:
            matches = difflib.get_close_matches(name.casefold(), self.lookup, n=3, cutoff=0.5)
            suggestions = [self.lookup[match] for match in matches]
            raise MiniSQLError(
                "Semantic",
                f"Unknown column '{name}'",
                line,
                col,
                suggestions=suggestions,
            )
        return canonical

    def analyze(self, stmt):
        self.bindings.clear()
        self.wildcard_columns.clear()
        for item in stmt.columns:
            if isinstance(item.expr, Star):
                self.wildcard_columns.extend(self.symbol_table)
                continue
            self.check_expr(item.expr)

        if stmt.where is not None:
            where_type = self.check_expr(stmt.where)
            if where_type not in ("BOOL", "NULL"):
                raise MiniSQLError(
                    "Semantic",
                    f"WHERE condition must evaluate to BOOL, got {where_type}",
                    stmt.where.line,
                    stmt.where.col,
                )

        for ob in stmt.order_by:
            self.check_expr(ob.expr)

        return {
            "symbol_table": self.symbol_table,
            "status": "OK",
        }

    def check_expr(self, node):
        if isinstance(node, Identifier):
            canonical = self.resolve_column(node.name, node.line, node.col)
            self.bindings.append({
                "identifier": node.name,
                "column": canonical,
                "line": node.line,
                "col": node.col,
            })
            node.name = canonical
            return self.symbol_table[canonical]["type"]

        if isinstance(node, Literal):
            return node.data_type

        if isinstance(node, UnaryOp):
            t = self.check_expr(node.operand)
            if node.op == "NOT":
                if t not in ("BOOL", "NULL"):
                    raise MiniSQLError("Semantic", f"NOT requires BOOL operand, got {t}", node.line, node.col)
                return "BOOL"
            if node.op in ("+", "-"):
                if t != "NULL" and not is_numeric(t):
                    raise MiniSQLError("Semantic", f"Unary '{node.op}' requires numeric operand, got {t}", node.line, node.col)
                return t

        if isinstance(node, BinaryOp):
            lt = self.check_expr(node.left)
            rt = self.check_expr(node.right)

            if node.op in ("AND", "OR"):
                if lt not in ("BOOL", "NULL") or rt not in ("BOOL", "NULL"):
                    raise MiniSQLError("Semantic", f"Logical operator '{node.op}' requires BOOL operands, got {lt} and {rt}", node.line, node.col)
                return "BOOL"

            if node.op in ("+", "-", "*", "/", "%"):
                if any(t != "NULL" and not is_numeric(t) for t in (lt, rt)):
                    raise MiniSQLError("Semantic", f"Arithmetic operator '{node.op}' requires numeric operands, got {lt} and {rt}", node.line, node.col)
                if "NULL" in (lt, rt):
                    return "NULL"
                if node.op == "/" or "FLOAT" in (lt, rt):
                    return "FLOAT"
                return "INT"

            if node.op in ("=", "!=", "<", "<=", ">", ">="):
                if "NULL" in (lt, rt):
                    return "BOOL"
                if is_numeric(lt) and is_numeric(rt):
                    return "BOOL"
                if lt == rt:
                    return "BOOL"
                raise MiniSQLError("Semantic", f"Type mismatch for '{node.op}': cannot compare {lt} with {rt}", node.line, node.col)

        raise TypeError(f"Unsupported expression: {type(node).__name__}")
