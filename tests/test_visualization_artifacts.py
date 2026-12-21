import pytest

from app import app
from backend.compiler import PHASES, compile_and_run


CSV = "id,Power,name\n1,2,A\n2,9,B\n3,4,C\n4,7,D\n"


def test_execution_trace_records_actual_operator_order_and_counts():
    query = "SELECT name, Power + 1 AS score FROM data WHERE Power > 2 ORDER BY score_missing LIMIT 2"
    error = compile_and_run(query, CSV)
    assert error["phases"]["semantic"] == "failed"

    query = query.replace("score_missing", "Power DESC")
    report = compile_and_run(query, CSV)
    assert report["error"] is None
    assert report["phases"] == dict.fromkeys(PHASES, "complete")
    assert report["rows"] == [{"name": "B", "score": 10}, {"name": "D", "score": 8}]
    assert [step["label"] for step in report["operators"]] == report["plan"]
    assert [(step["operator"], step["input_rows"], step["output_rows"]) for step in report["operators"]] == [
        ("Scan", 4, 4), ("Filter", 4, 3), ("Sort", 3, 3), ("Limit", 3, 2), ("Project", 2, 2)
    ]
    assert all(step["status"] == "complete" for step in report["operators"])


@pytest.mark.parametrize(
    ("query", "csv_text", "failed_phase", "completed"),
    [
        ("SELECT id FROM data", "id,id\n1,2", "input", ()),
        ("SELECT id, @ FROM data", CSV, "lexical", ("input",)),
        ("SELECT id FROM data WHERE", CSV, "syntax", ("input", "lexical")),
        ("SELECT id, POWR FROM data", CSV, "semantic", ("input", "lexical", "syntax")),
    ],
)
def test_failed_run_preserves_completed_phase_artifacts(query, csv_text, failed_phase, completed):
    report = compile_and_run(query, csv_text)
    assert report["query"] == query
    assert report["phases"] == {
        phase: "failed" if phase == failed_phase else "complete" if phase in completed else "unavailable"
        for phase in PHASES
    }
    assert not report["operators"] and not report["rows"]
    if failed_phase == "lexical":
        assert [token["lexeme"] for token in report["tokens"]] == ["SELECT", "id", ","]
    if failed_phase == "syntax":
        assert report["tokens"][-1]["type"] == "EOF" and report["ast"] is None
    if failed_phase == "semantic":
        assert report["ast"]["columns"][1]["expr"]["name"] == "POWR"
        assert report["bound_ast"] is None
        assert report["bindings"] == [{"identifier": "id", "column": "id", "line": 1, "col": 8}]
        assert report["error"]["suggestions"] == ["Power"]
        assert report["symbol_table"]["Power"]["type"] == "INT"


def test_runtime_failure_retains_completed_operators_and_missing_counts():
    huge = "9" * 310
    report = compile_and_run(f"SELECT name FROM t WHERE id > 1 ORDER BY {huge} / 1 LIMIT 1", CSV)
    assert report["error"]["phase"] == "Runtime"
    assert report["phases"]["execution"] == "failed"
    assert report["phases"]["results"] == "unavailable"
    assert report["optimized_ast"] is not None
    assert report["plan"][-1] == "Project(name)"
    assert [
        (step["operator"], step["status"], step["input_rows"], step["output_rows"])
        for step in report["operators"]
    ] == [
        ("Scan", "complete", 4, 4),
        ("Filter", "complete", 4, 3),
        ("Sort", "failed", 3, None),
        ("Limit", "unavailable", None, None),
        ("Project", "unavailable", None, None),
    ]


def test_recorded_bindings_and_wildcard_come_from_analysis():
    report = compile_and_run("SELECT power FROM t WHERE POWER > 2 ORDER BY Power", CSV)
    assert [(item["identifier"], item["column"]) for item in report["bindings"]] == [
        ("power", "Power"), ("POWER", "Power"), ("Power", "Power")
    ]
    assert report["ast"]["columns"][0]["expr"]["name"] == "power"
    assert report["bound_ast"]["columns"][0]["expr"]["name"] == "Power"
    assert report["optimization_steps"] == []

    wildcard = compile_and_run("SELECT * FROM t WHERE id = 2", CSV)
    assert wildcard["wildcard_columns"] == ["id", "Power", "name"]
    assert [item["column"] for item in wildcard["bindings"]] == ["id"]


def test_optimization_steps_record_order_paths_and_actual_expressions():
    query = "SELECT 1 + 2 AS value FROM t WHERE TRUE AND (power > 2 * 3 OR FALSE)"
    report = compile_and_run(query, CSV)
    steps = report["optimization_steps"]
    assert [step["rule"] for step in steps] == [
        "constant_fold", "boolean_identity", "boolean_identity", "constant_fold"
    ]
    assert [step["path"] for step in steps] == [
        ["where", "right", "left", "right"], ["where", "right"], ["where"], ["columns", 0, "expr"]
    ]
    assert [(step["before"], step["after"]) for step in steps] == [
        ("(2 * 3)", "6"), ("((Power > 6) OR False)", "(Power > 6)"),
        ("(True AND (Power > 6))", "(Power > 6)"), ("(1 + 2)", "3")
    ]
    assert report["ast"]["where"]["op"] == "AND"
    assert report["optimized_ast"]["where"]["op"] == ">"
    assert report["rows"] == compile_and_run(query, CSV, optimize=False)["rows"]

    skipped = compile_and_run("SELECT id FROM t WHERE FALSE AND 1 / 0 > 0", CSV)
    assert skipped["optimization_steps"] == [{
        "rule": "boolean_short_circuit", "before": "(False AND ((1 / 0) > 0))",
        "after": "False", "path": ["where"],
    }]


def test_failed_api_response_contains_usable_lexical_and_syntax_artifacts():
    response = app.test_client().post(
        "/api/run", json={"query": "SELECT POWR FROM data", "csv": CSV}
    )
    assert response.status_code == 422
    report = response.get_json()
    assert report["phases"]["semantic"] == "failed"
    assert report["phases"]["syntax"] == "complete"
    assert report["ast"]["columns"][0]["expr"]["name"] == "POWR"
