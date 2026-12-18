import csv
import io
from .lexer import tokenize
from .parser import Parser
from .semantic import infer_schema, SemanticAnalyzer
from .optimizer import Optimizer
from .executor import execute
from .errors import MiniSQLError

def compile_and_run(query, csv_text):
    report = {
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

    try:
        reader = csv.DictReader(io.StringIO(csv_text.strip()))
        headers = reader.fieldnames or []
        raw_rows = list(reader)
        if not headers:
            raise MiniSQLError("Input", "CSV file has no header row")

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

        optimizer = Optimizer()
        opt_ast, opt_log = optimizer.optimize(ast)
        report["optimizations"] = opt_log
        report["optimized_ast"] = opt_ast.to_dict()

        plan, out_cols, out_rows = execute(opt_ast, headers, raw_rows, symbol_table)
        report["plan"] = plan
        report["columns"] = out_cols
        report["rows"] = out_rows
    except MiniSQLError as err:
        report["error"] = err.to_dict()
    except Exception as err:
        report["error"] = {"phase": "Runtime", "message": str(err), "line": None, "col": None, "suggestions": []}

    return report
