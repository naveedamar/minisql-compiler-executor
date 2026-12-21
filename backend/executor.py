from .ast_nodes import BinaryOp, UnaryOp, Identifier, Literal, Star
from .errors import MiniSQLError
from .semantic import cast_value

def eval_expr(node, row):
    if isinstance(node, Literal):
        return node.value

    if isinstance(node, Identifier):
        return row.get(node.name)

    if isinstance(node, UnaryOp):
        val = eval_expr(node.operand, row)
        if node.op == "NOT":
            return None if val is None else not val
        if node.op == "-":
            return None if val is None else -val
        if node.op == "+":
            return val

    if isinstance(node, BinaryOp):
        lv = eval_expr(node.left, row)
        rv = eval_expr(node.right, row)

        if node.op == "AND":
            if lv is False or rv is False:
                return False
            if lv is None or rv is None:
                return None
            return bool(lv and rv)

        if node.op == "OR":
            if lv is True or rv is True:
                return True
            if lv is None or rv is None:
                return None
            return bool(lv or rv)

        if lv is None or rv is None:
            return None

        if node.op == "+":
            return lv + rv
        if node.op == "-":
            return lv - rv
        if node.op == "*":
            return lv * rv
        if node.op == "/":
            return None if rv == 0 else lv / rv
        if node.op == "%":
            return None if rv == 0 else lv % rv

        if node.op == "=":
            return lv == rv
        if node.op == "!=":
            return lv != rv
        if node.op == "<":
            return lv < rv
        if node.op == "<=":
            return lv <= rv
        if node.op == ">":
            return lv > rv
        if node.op == ">=":
            return lv >= rv

    return None

def expr_label(node):
    if isinstance(node, Identifier):
        return node.name
    if isinstance(node, Literal):
        return repr(node.value)
    if isinstance(node, UnaryOp):
        return f"{node.op} {expr_label(node.operand)}"
    if isinstance(node, BinaryOp):
        return f"({expr_label(node.left)} {node.op} {expr_label(node.right)})"
    return "expr"

def projection_labels(stmt, headers):
    labels = []
    seen = {}
    for item in stmt.columns:
        names = headers if isinstance(item.expr, Star) else [item.alias or expr_label(item.expr)]
        for name in names:
            key = name.lower()
            if key in seen:
                previous = seen[key]
                duplicate = repr(name) if previous == name else f"{previous!r} and {name!r}"
                raise MiniSQLError(
                    "Semantic",
                    f"Duplicate output label {duplicate}. Use distinct AS aliases.",
                    item.expr.line,
                    item.expr.col,
                )
            seen[key] = name
            labels.append(name)
    return labels


def build_plan(stmt, output_labels):
    steps = [f"Scan(table={stmt.table})"]
    if stmt.where is not None:
        steps.append(f"Filter({expr_label(stmt.where)})")
    proj = "*" if isinstance(stmt.columns[0].expr, Star) else ", ".join(output_labels)
    steps.append(f"Project({proj})")
    if stmt.order_by:
        ob = ", ".join(f"{expr_label(o.expr)} {o.direction}" for o in stmt.order_by)
        steps.append(f"Sort({ob})")
    if stmt.limit is not None:
        steps.append(f"Limit({stmt.limit})")
    return steps

def execute(stmt, headers, raw_rows, symbol_table, output_labels=None):
    if output_labels is None:
        output_labels = projection_labels(stmt, headers)

    typed_rows = []
    for raw in raw_rows:
        row = {}
        for col in headers:
            row[col] = cast_value(raw.get(col), symbol_table[col]["type"])
        typed_rows.append(row)

    plan = build_plan(stmt, output_labels)

    if isinstance(stmt.where, Literal) and stmt.where.data_type == "BOOL" and stmt.where.value is False:
        filtered = []
    elif isinstance(stmt.where, Literal) and stmt.where.data_type == "BOOL" and stmt.where.value is True:
        filtered = typed_rows
    elif stmt.where is not None:
        filtered = [r for r in typed_rows if eval_expr(stmt.where, r) is True]
    else:
        filtered = typed_rows

    if stmt.order_by:
        for ob in reversed(stmt.order_by):
            reverse = ob.direction == "DESC"
            non_null = []
            null_rows = []
            for row in filtered:
                value = eval_expr(ob.expr, row)
                if value is None:
                    null_rows.append(row)
                else:
                    non_null.append(row)

            def sort_key(row, expr=ob.expr):
                value = eval_expr(expr, row)
                if isinstance(value, bool):
                    return int(value)
                if isinstance(value, (int, float)):
                    return value
                return str(value)

            non_null.sort(key=sort_key, reverse=reverse)
            filtered = non_null + null_rows

    if stmt.limit is not None:
        filtered = filtered[:stmt.limit]

    out_rows = []
    for r in filtered:
        values = []
        for item in stmt.columns:
            if isinstance(item.expr, Star):
                values.extend(r[h] for h in headers)
            else:
                values.append(eval_expr(item.expr, r))
        out_rows.append(dict(zip(output_labels, values)))

    return plan, output_labels, out_rows
