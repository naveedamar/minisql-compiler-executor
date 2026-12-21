from copy import deepcopy

from .csv_data import read_csv
from .lexer import iter_tokens
from .parser import Parser
from .semantic import infer_schema, SemanticAnalyzer
from .optimizer import Optimizer
from .executor import execute, projection_labels
from .errors import MiniSQLError

PHASES = ("input", "lexical", "syntax", "semantic", "optimization", "execution", "results")


def new_report(query=None):
    return {
        "query": query,
        "explain": False,
        "tokens": [],
        "ast": None,
        "bound_ast": None,
        "symbol_table": {},
        "bindings": [],
        "wildcard_columns": [],
        "optimizations": [],
        "optimization_steps": [],
        "optimized_ast": None,
        "plan": [],
        "operators": [],
        "columns": [],
        "rows": [],
        "error": None,
        "phases": dict.fromkeys(PHASES, "unavailable"),
    }


def compile_and_run(query, csv_text, *, optimize=True):
    report = new_report(query)
    phases = report["phases"]
    phase = "input"
    try:
        headers, raw_rows = read_csv(csv_text)
        phases[phase] = "complete"

        phase = "lexical"
        tokens = []
        for token in iter_tokens(query):
            tokens.append(token)
            report["tokens"].append(token.to_dict())
        phases[phase] = "complete"

        phase = "syntax"
        parser = Parser(tokens)
        parsed_ast = parser.parse()
        report["explain"] = parsed_ast.explain
        report["ast"] = parsed_ast.to_dict()
        phases[phase] = "complete"

        phase = "semantic"
        symbol_table = infer_schema(headers, raw_rows)
        report["symbol_table"] = symbol_table

        analyzer = SemanticAnalyzer(symbol_table)
        report["bindings"] = analyzer.bindings
        report["wildcard_columns"] = analyzer.wildcard_columns
        ast = deepcopy(parsed_ast)
        analyzer.analyze(ast)
        output_labels = projection_labels(ast, headers)
        report["bound_ast"] = ast.to_dict()
        phases[phase] = "complete"

        phase = "optimization"
        if optimize and raw_rows:
            optimizer = Optimizer()
            try:
                ast, _ = optimizer.optimize(ast)
            finally:
                report["optimizations"] = optimizer.log
                report["optimization_steps"] = optimizer.steps
        report["optimized_ast"] = ast.to_dict()
        phases[phase] = "complete"

        phase = "execution"
        _, out_cols, out_rows = execute(ast, headers, raw_rows, symbol_table, output_labels, report["operators"])
        phases[phase] = "complete"
        report["columns"] = out_cols
        report["rows"] = out_rows
        phases["results"] = "complete"
    except MiniSQLError as err:
        report["error"] = err.to_dict()
    except Exception:
        report["error"] = MiniSQLError("Runtime", "An unexpected error occurred.").to_dict()

    if report["error"]:
        phases[phase] = "failed"
    report["plan"] = [step["label"] for step in report["operators"]]
    return report
