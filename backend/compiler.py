import csv
import io
from .lexer import tokenize
from .parser import Parser
from .semantic import infer_schema, validate_headers, SemanticAnalyzer
from .optimizer import Optimizer
from .executor import execute, projection_labels
from .errors import MiniSQLError

def new_report(query=None):
    return {
        "query": query,
        "explain": False,
        "tokens": [],
        "ast": None,
        "symbol_table": {},
        "optimizations": [],
        "optimized_ast": None,
        "plan": [],
        "columns": [],
        "rows": [],
        "error": None,
    }


def compile_and_run(query, csv_text):
    report = new_report(query)
    try:
        reader = csv.DictReader(io.StringIO(csv_text.strip()))
        headers = reader.fieldnames or []
        validate_headers(headers)
        raw_rows = list(reader)

        tokens = tokenize(query)
        report["tokens"] = [t.to_dict() for t in tokens]

        parser = Parser(tokens)
        ast = parser.parse()
        report["explain"] = ast.explain
        report["ast"] = ast.to_dict()

        symbol_table = infer_schema(headers, raw_rows)
        report["symbol_table"] = symbol_table

        analyzer = SemanticAnalyzer(symbol_table)
        analyzer.analyze(ast)
        output_labels = projection_labels(ast, headers)

        optimizer = Optimizer()
        opt_ast, opt_log = optimizer.optimize(ast)
        report["optimizations"] = opt_log
        report["optimized_ast"] = opt_ast.to_dict()

        plan, out_cols, out_rows = execute(opt_ast, headers, raw_rows, symbol_table, output_labels)
        report["plan"] = plan
        report["columns"] = out_cols
        report["rows"] = out_rows
    except MiniSQLError as err:
        report["error"] = err.to_dict()
    except Exception:
        report["error"] = MiniSQLError("Runtime", "An unexpected error occurred.").to_dict()

    return report
