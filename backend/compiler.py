from copy import deepcopy

from .csv_data import read_csv
from .lexer import tokenize
from .parser import Parser
from .semantic import infer_schema, SemanticAnalyzer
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


def compile_and_run(query, csv_text, *, optimize=True):
    report = new_report(query)
    try:
        headers, raw_rows = read_csv(csv_text)

        tokens = tokenize(query)
        report["tokens"] = [t.to_dict() for t in tokens]

        parser = Parser(tokens)
        parsed_ast = parser.parse()
        report["explain"] = parsed_ast.explain
        report["ast"] = parsed_ast.to_dict()

        symbol_table = infer_schema(headers, raw_rows)
        report["symbol_table"] = symbol_table

        analyzer = SemanticAnalyzer(symbol_table)
        ast = deepcopy(parsed_ast)
        analyzer.analyze(ast)
        output_labels = projection_labels(ast, headers)

        if optimize and raw_rows:
            ast, report["optimizations"] = Optimizer().optimize(ast)
        report["optimized_ast"] = ast.to_dict()

        plan, out_cols, out_rows = execute(ast, headers, raw_rows, symbol_table, output_labels)
        report["plan"] = plan
        report["columns"] = out_cols
        report["rows"] = out_rows
    except MiniSQLError as err:
        report["error"] = err.to_dict()
    except Exception:
        report["error"] = MiniSQLError("Runtime", "An unexpected error occurred.").to_dict()

    return report
