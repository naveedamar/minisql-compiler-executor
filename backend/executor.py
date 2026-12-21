from math import isnan

from .ast_nodes import Literal, Star
from .errors import MiniSQLError
from .expressions import eval_expr, expr_label
from .semantic import cast_value


def projection_labels(stmt, headers):
    labels = []
    seen = {}
    for item in stmt.columns:
        names = headers if isinstance(item.expr, Star) else [item.alias or expr_label(item.expr)]
        for name in names:
            key = name.casefold()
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
    if stmt.order_by:
        ob = ", ".join(f"{expr_label(o.expr)} {o.direction}" for o in stmt.order_by)
        steps.append(f"Sort({ob})")
    if stmt.limit is not None:
        steps.append(f"Limit({stmt.limit})")
    steps.append(f"Project({proj})")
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

    if isinstance(stmt.where, Literal):
        filtered = typed_rows if stmt.where.value is True else []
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
                if value is None or (isinstance(value, float) and isnan(value)):
                    null_rows.append(row)
                else:
                    non_null.append((value, row))

            non_null.sort(key=lambda entry: entry[0], reverse=reverse)
            filtered = [row for _, row in non_null] + null_rows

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
