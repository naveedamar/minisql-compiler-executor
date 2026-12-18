from pathlib import Path
from backend.compiler import compile_and_run

CSV_TEXT = Path(__file__).parent.parent.joinpath("sample_products.csv").read_text(encoding="utf-8")

def test_select_where_fold_order_limit():
    res = compile_and_run(
        "SELECT name, price FROM products WHERE price > 2 * 50 AND NOT (stock = 0) ORDER BY price DESC LIMIT 2;",
        CSV_TEXT,
    )
    assert res["error"] is None
    assert [r["name"] for r in res["rows"]] == ["Laptop", "Desk Chair"]
    assert any("100" in log for log in res["optimizations"])

def test_lexical_error():
    res = compile_and_run("SELECT name FROM products WHERE price @ 10;", CSV_TEXT)
    assert res["error"]["phase"] == "Lexical"
    assert res["error"]["col"] == 39

def test_syntax_error():
    res = compile_and_run("SELECT name products;", CSV_TEXT)
    assert res["error"]["phase"] == "Syntax"

def test_semantic_unknown_column_suggestion():
    res = compile_and_run("SELECT prise FROM products;", CSV_TEXT)
    assert res["error"]["phase"] == "Semantic"
    assert "price" in res["error"]["suggestions"]

def test_semantic_type_mismatch():
    res = compile_and_run("SELECT name FROM products WHERE price > 'abc';", CSV_TEXT)
    assert res["error"]["phase"] == "Semantic"

def test_simplify_false_condition():
    res = compile_and_run("SELECT name FROM products WHERE FALSE AND price > 10;", CSV_TEXT)
    assert res["error"] is None
    assert res["rows"] == []
    assert any("FALSE" in log for log in res["optimizations"])

def test_explain_flag():
    res = compile_and_run("EXPLAIN SELECT * FROM products LIMIT 3;", CSV_TEXT)
    assert res["error"] is None
    assert res["explain"] is True
    assert len(res["rows"]) == 3

def test_alias_and_arithmetic_projection():
    res = compile_and_run("SELECT price * 2 AS doubled FROM products LIMIT 1;", CSV_TEXT)
    assert res["error"] is None
    assert res["columns"] == ["doubled"]
    assert res["rows"][0]["doubled"] == 2400

def test_division_by_zero_returns_null():
    res = compile_and_run("SELECT price / 0 AS result FROM products LIMIT 1;", CSV_TEXT)
    assert res["error"] is None
    assert res["rows"][0]["result"] is None
