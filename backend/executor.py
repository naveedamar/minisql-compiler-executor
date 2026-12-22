from math import isnan

from .ast_nodes import Literal, Star
from .errors import MiniSQLError
from .expressions import eval_expr, expr_label
from .semantic import cast_value

MAX_RESULT_CELLS = 100_000
MAX_RESULT_BYTES = 4 * 1024 * 1024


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


def describe_plan(stmt, output_labels):
    steps = [("Scan", f"table={stmt.table}")]
    if stmt.where is not None:
        steps.append(("Filter", expr_label(stmt.where)))
    if stmt.order_by:
        order = ", ".join(f"{expr_label(item.expr)} {item.direction}" for item in stmt.order_by)
        steps.append(("Sort", order))
    if stmt.limit is not None:
        steps.append(("Limit", str(stmt.limit)))
    projection = "*" if isinstance(stmt.columns[0].expr, Star) else ", ".join(output_labels)
    steps.append(("Project", projection))
    return [
        {"operator": operator, "configuration": configuration, "label": f"{operator}({configuration})",
         "status": "unavailable", "input_rows": None, "output_rows": None}
        for operator, configuration in steps
    ]


def build_plan(stmt, output_labels):
    return [step["label"] for step in describe_plan(stmt, output_labels)]


def record_operator(step, rows, operation, *args):
    step["input_rows"] = len(rows)
    try:
        output = operation(rows, *args)
    except Exception:
        step["status"] = "failed"
        raise
    step["output_rows"] = len(output)
    step["status"] = "complete"
    return output


def execute(stmt, headers, raw_rows, symbol_table, output_labels=None, operators=None):
    if output_labels is None:
        output_labels = projection_labels(stmt, headers)

    steps = describe_plan(stmt, output_labels)
    if operators is not None:
        operators.extend(steps)
    pending = iter(steps)
    rows = record_operator(next(pending), raw_rows, scan_rows, headers, symbol_table)
    if stmt.where is not None:
        rows = record_operator(next(pending), rows, filter_rows, stmt.where)
    if stmt.order_by:
        rows = record_operator(next(pending), rows, sort_rows, stmt.order_by)
    if stmt.limit is not None:
        rows = record_operator(next(pending), rows, limit_rows, stmt.limit)
    rows = record_operator(next(pending), rows, project_rows, stmt.columns, headers, output_labels)
    return [step["label"] for step in steps], output_labels, rows


def scan_rows(raw_rows, headers, symbol_table):
    return [
        {column: cast_value(raw.get(column), symbol_table[column]["type"]) for column in headers}
        for raw in raw_rows
    ]


def filter_rows(rows, expr):
    if isinstance(expr, Literal):
        return rows if expr.value is True else []
    return [row for row in rows if eval_expr(expr, row) is True]


def sort_rows(rows, order_by):
    for item in reversed(order_by):
        non_null = []
        null_rows = []
        for row in rows:
            value = eval_expr(item.expr, row)
            if value is None or (isinstance(value, float) and isnan(value)):
                null_rows.append(row)
            else:
                non_null.append((value, row))
        non_null.sort(key=lambda entry: entry[0], reverse=item.direction == "DESC")
        rows = [row for _, row in non_null] + null_rows
    return rows


def limit_rows(rows, limit):
    return rows[:limit]


def project_rows(rows, columns, headers, output_labels):
    if len(rows) * len(output_labels) > MAX_RESULT_CELLS:
        raise MiniSQLError("Execution", f"Results exceed {MAX_RESULT_CELLS:,} cells. Use LIMIT or select fewer columns.")

    # Bound the serialized size, including repeated keys and copied literal values.
    label_bytes = sum(json_size_bound(label) + 2 for label in output_labels)
    remaining = MAX_RESULT_BYTES - 2
    out_rows = []
    for row in rows:
        values = []
        for item in columns:
            if isinstance(item.expr, Star):
                values.extend(row[header] for header in headers)
            else:
                values.append(eval_expr(item.expr, row))
        remaining -= label_bytes + sum(map(json_size_bound, values)) + 3
        if remaining < 0:
            raise MiniSQLError("Execution", "Results are too large. Use LIMIT or select fewer columns.")
        out_rows.append(dict(zip(output_labels, values)))
    return out_rows


def json_size_bound(value):
    if isinstance(value, str):
        # ASCII without JSON escapes is common for both column names and cell values.
        if value.isascii() and value.isprintable() and '"' not in value and "\\" not in value:
            return len(value) + 2
        return 12 * len(value) + 2
    if type(value) is int:
        return (value.bit_length() * 30103) // 100000 + 2
    return 32 if isinstance(value, float) else 5
