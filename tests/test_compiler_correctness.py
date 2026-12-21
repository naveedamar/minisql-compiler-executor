from copy import deepcopy

import pytest

from backend import executor
from backend.compiler import compile_and_run
from backend.lexer import tokenize
from backend.optimizer import Optimizer
from backend.parser import Parser


SINGLE_ROW = "id\n1\n"
OVERFLOW_EXPR = "9" * 310 + " / 1"


def test_tokens_preserve_mixed_newline_locations_and_original_spellings():
    query = '''-- first\r\nsElEcT .5, "a""b\rc"\rFROM data -- last\rWHERE x >= -2. AND y <> ٣;'''
    tokens = tokenize(query)
    assert [(t.type, t.lexeme, t.line, t.col) for t in tokens] == [
        ("SELECT", "sElEcT", 2, 1), ("NUMBER", ".5", 2, 8), (",", ",", 2, 10),
        ("STRING", '"a""b\rc"', 2, 12), ("FROM", "FROM", 4, 1),
        ("IDENT", "data", 4, 6), ("WHERE", "WHERE", 5, 1),
        ("IDENT", "x", 5, 7), (">=", ">=", 5, 9), ("-", "-", 5, 12),
        ("NUMBER", "2.", 5, 13), ("AND", "AND", 5, 16), ("IDENT", "y", 5, 20),
        ("<>", "<>", 5, 22), ("NUMBER", "٣", 5, 25), (";", ";", 5, 26),
        ("EOF", "", 5, 27),
    ]
    assert [tokens[i].value for i in (0, 1, 3, 10, 14)] == ["SELECT", 0.5, 'a"b\rc', 2.0, 3]


@pytest.mark.parametrize(
    ("text", "message", "position"),
    [
        ("SELECT 1.2.3", "more than one decimal point", (1, 11)),
        ("SELECT 1e-3", "Scientific notation", (1, 9)),
        ("SELECT 42item", "separator", (1, 10)),
        ("SELECT x ! 1", "to form '!='", (1, 10)),
        ("SELECT\r\n'bad", "Unterminated string", (2, 1)),
    ],
)
def test_lexical_errors_are_specific_and_positioned(text, message, position):
    diagnostic = compile_and_run(text, SINGLE_ROW)["error"]
    assert diagnostic["phase"] == "Lexical"
    assert message in diagnostic["message"]
    assert (diagnostic["line"], diagnostic["col"]) == position


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("2 + 3 * 4 % 5", 4),
        ("(2 + 3) * 4", 20),
        ("12 - 4 - 1", 7),
        ("36 / 6 / 2", 3.0),
        ("-5 % 2", 1),
        ("- + - -2 * 3", -6),
        ("NOT 2 = 3 AND FALSE OR TRUE", True),
        ("TRUE OR FALSE AND FALSE", True),
        ("NOT 2 < 3 AND FALSE", False),
        ("NOT NOT 1 <> 2", True),
    ],
)
def test_precedence_and_associativity(expr, expected):
    for optimize in (True, False):
        result = compile_and_run(f"SELECT {expr} AS value FROM data", SINGLE_ROW, optimize=optimize)
        assert result["error"] is None
        assert result["rows"] == [{"value": expected}]
        assert type(result["rows"][0]["value"]) is type(expected)


@pytest.mark.parametrize(
    "query",
    [
        "SELECT id",
        "SELECT id FROM data LIMIT -1",
        "SELECT id FROM data LIMIT 1.0",
        "SELECT id FROM data WHERE 1 < 2 < 3",
        "SELECT id FROM data; SELECT id FROM data",
        "SELECT *, id FROM data",
        "SELECT id FROM data ORDER BY",
        "SELECT id FROM data LIMIT 1 ORDER BY id",
        "SELECT id FROM data ORDER BY id DESC,",
        "SELECT id FROM data WHERE (id = 1",
        "INSERT INTO data VALUES (1)",
    ],
)
def test_invalid_statements_are_rejected(query):
    diagnostic = compile_and_run(query, SINGLE_ROW)["error"]
    assert diagnostic["phase"] == "Syntax"
    assert diagnostic["line"] == 1
    assert diagnostic["col"] > 0


@pytest.mark.parametrize(
    ("left", "right", "and_value", "or_value"),
    [
        ("TRUE", "TRUE", True, True),
        ("TRUE", "FALSE", False, True),
        ("TRUE", "NULL", None, True),
        ("FALSE", "TRUE", False, True),
        ("FALSE", "FALSE", False, False),
        ("FALSE", "NULL", False, None),
        ("NULL", "TRUE", None, True),
        ("NULL", "FALSE", False, None),
        ("NULL", "NULL", None, None),
    ],
)
def test_three_valued_logic_for_literals_and_columns(left, right, and_value, or_value):
    literal_query = f"SELECT {left} AND {right} AS a, {left} OR {right} AS o FROM data"
    row_query = "SELECT l AND r AS a, l OR r AS o FROM data"
    for optimize in (True, False):
        result = compile_and_run(literal_query, SINGLE_ROW, optimize=optimize)
        assert result["rows"] == [{"a": and_value, "o": or_value}]
        result = compile_and_run(row_query, f"l,r\n{left},{right}\n", optimize=optimize)
        assert result["rows"] == [{"a": and_value, "o": or_value}]


@pytest.mark.parametrize(("literal", "expected"), [("TRUE", False), ("FALSE", True), ("NULL", None)])
def test_not_with_nullable_input(literal, expected):
    result = compile_and_run(f"SELECT NOT {literal} AS v FROM data", SINGLE_ROW)
    assert result["rows"] == [{"v": expected}]


def test_null_propagation_and_where_filters_unknown():
    csv_text = "id,price,never\n1,10,\n2,,NULL\n3,12,\n"
    result = compile_and_run(
        "SELECT id, price + NULL AS a, -never AS b, NULL = price AS c, price % 0 AS d "
        "FROM reported_name WHERE NOT price < 11 OR NULL",
        csv_text,
    )
    assert result["error"] is None
    assert result["rows"] == [{"id": 3, "a": None, "b": None, "c": None, "d": None}]
    assert result["symbol_table"] == {
        "id": {"name": "id", "type": "INT", "nullable": False},
        "price": {"name": "price", "type": "INT", "nullable": True},
        "never": {"name": "never", "type": "NULL", "nullable": True},
    }


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("SELECT id FROM data WHERE 1", "WHERE condition must evaluate to BOOL"),
        ("SELECT id + TRUE FROM data", "requires numeric operands"),
        ("SELECT 'a' + NULL FROM data", "requires numeric operands"),
        ("SELECT NOT id FROM data", "NOT requires BOOL operand"),
        ("SELECT id AND FALSE FROM data", "requires BOOL operands"),
        ("SELECT id > '2' FROM data", "Type mismatch"),
        ("SELECT FALSE AND unknown = 1 FROM data", "Unknown column"),
    ],
)
def test_type_mismatches_are_checked_before_optimization(query, message):
    diagnostic = compile_and_run(query, SINGLE_ROW)["error"]
    assert diagnostic["phase"] == "Semantic"
    assert message in diagnostic["message"]


def test_case_insensitive_resolution_and_suggestions_use_original_spelling():
    result = compile_and_run("SELECT STRASSE FROM any_name", "Straße,Price\nA,1\n")
    assert result["rows"] == [{"Straße": "A"}]
    assert result["ast"]["columns"][0]["expr"]["name"] == "STRASSE"
    assert result["optimized_ast"]["columns"][0]["expr"]["name"] == "Straße"
    diagnostic = compile_and_run("SELECT PRISE FROM data", "Price\n1\n")["error"]
    assert diagnostic["suggestions"] == ["Price"]


@pytest.mark.parametrize(
    ("query", "csv_text", "error_phase", "row_count"),
    [
        ("SELECT 2 * 3, 9 - 3 FROM data", SINGLE_ROW, None, 1),
        ("SELECT -NULL AS n, 1 / 0 AS d, 'a' < 'b' AS v FROM data", SINGLE_ROW, None, 1),
        ("SELECT id FROM data WHERE NULL OR TRUE", SINGLE_ROW, None, 1),
        ("SELECT id FROM data WHERE id > 0 ORDER BY id * (2 + 3) DESC LIMIT 1", SINGLE_ROW, None, 1),
        (f"SELECT {OVERFLOW_EXPR} AS n FROM data WHERE FALSE", SINGLE_ROW, None, 0),
        (f"SELECT {OVERFLOW_EXPR} AS n FROM data WHERE id = 2", SINGLE_ROW, None, 0),
        (f"SELECT {OVERFLOW_EXPR} AS n FROM data LIMIT 0", SINGLE_ROW, None, 0),
        (f"SELECT id FROM data WHERE FALSE ORDER BY {OVERFLOW_EXPR}", SINGLE_ROW, None, 0),
        (f"SELECT id FROM data WHERE FALSE AND {OVERFLOW_EXPR} > 0", SINGLE_ROW, None, 0),
        (f"SELECT id FROM data WHERE TRUE OR {OVERFLOW_EXPR} > 0", SINGLE_ROW, None, 1),
        (f"SELECT id FROM data WHERE {OVERFLOW_EXPR} > 0 AND FALSE", SINGLE_ROW, "Runtime", 0),
        (f"SELECT id FROM data WHERE {OVERFLOW_EXPR} > 0 OR TRUE", SINGLE_ROW, "Runtime", 0),
        (f"SELECT id FROM data WHERE NULL AND {OVERFLOW_EXPR} > 0", SINGLE_ROW, "Runtime", 0),
        (f"SELECT {OVERFLOW_EXPR} AS n FROM data", SINGLE_ROW, "Runtime", 0),
        (f"SELECT id FROM data ORDER BY {OVERFLOW_EXPR} LIMIT 0", SINGLE_ROW, "Runtime", 0),
        (f"SELECT {OVERFLOW_EXPR} AS n FROM data", "id\n", None, 0),
    ],
)
def test_optimized_and_unoptimized_reports_agree(query, csv_text, error_phase, row_count):
    optimized = compile_and_run(query, csv_text)
    baseline = compile_and_run(query, csv_text, optimize=False)
    assert baseline["optimizations"] == []
    for key in ("ast", "symbol_table", "columns", "rows", "error"):
        assert optimized[key] == baseline[key]
    assert len(optimized["rows"]) == row_count
    if error_phase:
        assert optimized["error"]["phase"] == error_phase
        assert optimized["error"]["line"] == 1
        assert optimized["error"]["col"] == query.index("/") + 1
    else:
        assert optimized["error"] is None


def test_optimizer_preserves_ast_and_records_fold_and_short_circuit():
    query = f"SELECT 2 * 3 AS v FROM data WHERE TRUE OR {OVERFLOW_EXPR} > 0"
    ast = Parser(tokenize(query)).parse()
    original = deepcopy(ast)
    optimized, log = Optimizer().optimize(ast)
    assert ast == original
    assert optimized.where.value is True
    assert optimized.columns[0].expr.value == 6
    assert any("(2 * 3) -> 6" in item for item in log)
    assert any("Short-circuited OR with TRUE" in item and item.endswith("-> True") for item in log)
    assert len(log) == 2


@pytest.mark.parametrize(
    ("query", "csv_text"),
    [
        ("SELECT 1 / 0 AS n FROM data WHERE FALSE ORDER BY 1 / 0", SINGLE_ROW),
        ("SELECT 1 / 0 AS n FROM data LIMIT 0", SINGLE_ROW),
        ("SELECT id FROM data WHERE TRUE OR 1 / 0 > 0", SINGLE_ROW),
        ("SELECT 1 / 0 AS n FROM data WHERE 1 / 0 > 0", "id\n"),
    ],
)
def test_optimizer_does_not_evaluate_statically_unreachable_constants(query, csv_text, monkeypatch):
    def unexpected_evaluation(*args):
        pytest.fail("Optimizer evaluated a known unreachable expression")

    monkeypatch.setattr("backend.optimizer.eval_expr", unexpected_evaluation)
    assert compile_and_run(query, csv_text)["error"] is None


def test_order_by_parses_full_expression_and_plan_matches_execution_order():
    csv_text = "id,amount,rank\n1,20,2\n2,10,3\n3,30,1\n4,,3\n5,30,1\n"
    query = "SELECT id AS result FROM label WHERE id > 1 ORDER BY amount > 15 DESC, rank ASC LIMIT 3"
    report = compile_and_run(query, csv_text)
    assert report["rows"] == [{"result": 3}, {"result": 5}, {"result": 2}]
    assert report["plan"] == [
        "Scan(table=label)", "Filter((id > 1))", "Sort((amount > 15) DESC, rank ASC)",
        "Limit(3)", "Project(result)",
    ]
    parenthesized = compile_and_run(query.replace("amount > 15", "(amount > 15)"), csv_text)
    assert parenthesized["rows"] == report["rows"]


def test_each_sort_key_is_evaluated_once_per_filtered_row(monkeypatch):
    evaluated = []
    original = executor.eval_expr

    def track(node, row):
        evaluated.append((node.name if hasattr(node, "name") else None, row["id"]))
        return original(node, row)

    monkeypatch.setattr(executor, "eval_expr", track)
    csv_text = "id,x,y\n1,,3\n2,7,2\n3,7,2\n4,8,1\n"
    query = "SELECT * FROM data WHERE id > 1 ORDER BY x ASC, y DESC LIMIT 2"
    report = compile_and_run(query, csv_text)
    assert report["error"] is None
    assert [row["id"] for row in report["rows"]] == [2, 3]
    assert sorted(item for item in evaluated if item[0]) == [
        ("x", 2), ("x", 3), ("x", 4), ("y", 2), ("y", 3), ("y", 4),
    ]


@pytest.mark.parametrize(("direction", "ids"), [("ASC", [3, 2, 1, 4]), ("DESC", [2, 3, 1, 4])])
def test_null_and_nan_sort_last_and_keep_tie_order(direction, ids):
    csv_text = "id,n\n1,NaN\n2,Infinity\n3,2\n4,\n"
    report = compile_and_run(f"SELECT id FROM data ORDER BY n {direction}", csv_text)
    assert [row["id"] for row in report["rows"]] == ids


def test_limit_zero_filter_and_alias_scope():
    report = compile_and_run("SELECT id AS item FROM data WHERE TRUE LIMIT 0", SINGLE_ROW)
    assert report["columns"] == ["item"]
    assert report["rows"] == []
    assert report["error"] is None
    for query in ("SELECT id AS item FROM data ORDER BY item", "SELECT id AS item FROM data WHERE item = 1"):
        assert compile_and_run(query, SINGLE_ROW)["error"]["message"] == "Unknown column 'item'"
    report = compile_and_run("SELECT id FROM data ORDER BY 1 LIMIT 50", "id\n3\n1\n2\n")
    assert report["rows"] == [{"id": 3}, {"id": 1}, {"id": 2}]


@pytest.mark.parametrize(
    ("csv_text", "message", "line"),
    [
        ("id,name\n1\n", "has 1 fields; expected 2", 2),
        ("id,name\n1,A,extra\n", "has 3 fields; expected 2", 2),
        ('id,name\n1,"unterminated\n2,lost\n', "Malformed CSV record", 2),
        ('id,name\n1,"valid\nmultiline"\n2,A"B\n', "Unexpected quote", 4),
        ('id,name\n1,"value"suffix\n', "Malformed CSV record", 2),
        ("id, id \n1,2\n", "Duplicate CSV header 'id'", 1),
        ("Straße,STRASSE\n1,2\n", "Ambiguous CSV headers", 1),
        ("id, \n1,2\n", "headers must not be empty", 1),
        ("id,name\r\n1,B\r\n2\r\n", "has 1 fields; expected 2", 3),
    ],
)
def test_bad_csv_is_rejected_with_record_position(csv_text, message, line):
    report = compile_and_run("SELECT * FROM data", csv_text)
    assert report["error"]["phase"] == "Input"
    assert message in report["error"]["message"]
    assert (report["error"]["line"], report["error"]["col"]) == (line, 1)
    assert report["rows"] == []


def test_duplicate_aliases_use_same_unicode_comparison_as_headers():
    report = compile_and_run("SELECT id AS Straße, id AS STRASSE FROM data", SINGLE_ROW)
    assert report["error"]["phase"] == "Semantic"
    assert "Duplicate output label" in report["error"]["message"]


def test_csv_preserves_identifier_text_and_multiline_and_infers_types():
    csv_text = '\ufeff code , text ,quantity,price,active\r\n001,"  one, ""two""\r\nthree  ", 4 , 1.5 ,TRUE\r\n0002, tail  , NULL , 2 , false'
    report = compile_and_run("SELECT * FROM data", csv_text)
    assert report["error"] is None
    assert report["columns"] == ["code", "text", "quantity", "price", "active"]
    assert report["rows"] == [
        {"code": "001", "text": '  one, "two"\r\nthree  ', "quantity": 4, "price": 1.5, "active": True},
        {"code": "0002", "text": " tail  ", "quantity": None, "price": 2.0, "active": False},
    ]
    assert {key: value["type"] for key, value in report["symbol_table"].items()} == {
        "code": "STRING", "text": "STRING", "quantity": "INT", "price": "FLOAT", "active": "BOOL",
    }


def test_header_only_input_and_explicit_empty_cells():
    report = compile_and_run("SELECT id FROM data WHERE id > 0", "id\n")
    assert report["rows"] == []
    assert report["error"] is None
    assert report["symbol_table"]["id"]["type"] == "NULL"
    report = compile_and_run("SELECT * FROM data", "id,name\n\n1,\n")
    assert report["rows"] == [{"id": 1, "name": None}]
