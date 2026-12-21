import json
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

import app as web
from backend.compiler import compile_and_run


CSV = "id,stock\n1,5\n"
QUERY = "SELECT id FROM products"


@pytest.mark.parametrize(
    ("query", "csv_text", "phase", "message"),
    [
        ("SELECT * FROM t", "id,id\n1,2", "Input", "Duplicate CSV header 'id'"),
        ("SELECT id FROM t", "id,ID\n1,2", "Input", "Ambiguous CSV headers 'id' and 'ID'"),
        ("SELECT id AS x, stock AS x FROM t", CSV, "Semantic", "Duplicate output label 'x'"),
        ("SELECT id AS x, stock AS X FROM t", CSV, "Semantic", "Duplicate output label 'x' and 'X'"),
        ("SELECT id, ID FROM t", CSV, "Semantic", "Duplicate output label 'id'"),
    ],
)
def test_column_collisions_report_diagnostic(query, csv_text, phase, message):
    report = compile_and_run(query, csv_text)
    assert report["error"]["phase"] == phase
    assert message in report["error"]["message"]
    assert report["rows"] == []


def test_folding_preserves_distinct_output_labels():
    report = compile_and_run("SELECT 1+1, 3-1 FROM t", CSV)
    assert report["error"] is None
    assert report["columns"] == ["(1 + 1)", "(3 - 1)"]
    assert report["rows"] == [{"(1 + 1)": 2, "(3 - 1)": 2}]


def test_distinct_aliases_preserve_values_and_case_insensitive_lookup():
    report = compile_and_run("SELECT ID AS a, stock AS b FROM t", CSV)
    assert report["error"] is None
    assert report["columns"] == ["a", "b"]
    assert report["rows"] == [{"a": 1, "b": 5}]


@pytest.mark.parametrize(("literal", "value"), [("'it''s'", "it's"), ('"a""b"', 'a"b')])
def test_escaped_string_keeps_raw_lexeme(literal, value):
    report = compile_and_run(f"SELECT {literal} AS word FROM t", CSV)
    assert report["error"] is None
    assert report["tokens"][1]["lexeme"] == literal
    assert report["tokens"][1]["value"] == value
    assert report["rows"] == [{"word": value}]


def test_unsupported_numeric_glyph_is_a_positioned_lexical_error():
    report = compile_and_run("SELECT ² FROM t", CSV)
    assert report["error"] == {
        "phase": "Lexical",
        "message": "Illegal character '²'",
        "line": 1,
        "col": 8,
        "suggestions": [],
    }


def test_unicode_decimal_digits_still_work():
    report = compile_and_run("SELECT ١٢.٥ AS n FROM t", CSV)
    assert report["error"] is None
    assert report["rows"] == [{"n": 12.5}]


def strict_json(response):
    assert response.is_json

    def reject_constant(value):
        pytest.fail(f"Response contains a non-JSON number: {value}")

    return json.loads(response.get_data(), parse_constant=reject_constant)


def check_error(response, status, phase):
    assert response.status_code == status
    report = strict_json(response)
    assert set(report) == set(web.new_report())
    assert set(report["error"]) == {"phase", "message", "line", "col", "suggestions"}
    assert report["error"]["phase"] == phase
    assert report["error"]["message"]
    return report


@pytest.mark.parametrize(
    "body",
    [
        "null", "[]", '["item"]', "{}", '{"query": 1, "csv": "id"}',
        '{"query": "SELECT id FROM t", "csv": false}', '{"query": "", "csv": "id"}',
        '{"query": "SELECT id FROM t", "csv": "  "}', "{",
        '{"query": "SELECT id FROM t", "csv": "id", "other": NaN}',
    ],
)
def test_invalid_json_and_request_fields(body):
    response = web.app.test_client().post("/api/run", data=body, content_type="application/json")
    check_error(response, 400, "Request")


def test_non_json_content_type_is_rejected():
    response = web.app.test_client().post("/api/run", data="{}", content_type="text/plain")
    check_error(response, 415, "Request")


def test_api_method_and_routing_responses_are_json():
    client = web.app.test_client()
    response = client.get("/api/run")
    check_error(response, 405, "Request")
    assert "POST" in response.headers["Allow"]
    check_error(client.get("/api/missing"), 404, "Request")
    check_error(client.post("/api//run"), 404, "Request")
    options = client.options("/api/run")
    assert options.status_code == 200
    assert strict_json(options)["error"] is None
    assert "POST" in options.headers["Allow"]


@pytest.mark.parametrize(("query", "csv_text", "phase"), [
    ("SELECT FROM t", CSV, "Syntax"),
    ("SELECT id FROM t", "id,id\n1,2", "Input"),
    ("SELECT price FROM t", CSV, "Semantic"),
    ("SELECT ² FROM t", CSV, "Lexical"),
])
def test_compiler_diagnostics_are_json_with_422_status(query, csv_text, phase):
    response = web.app.test_client().post("/api/run", json={"query": query, "csv": csv_text})
    check_error(response, 422, phase)


def test_successful_api_query_preserves_report():
    response = web.app.test_client().post("/api/run", json={"query": QUERY, "csv": CSV})
    assert response.status_code == 200
    report = strict_json(response)
    assert report["error"] is None
    assert report["rows"] == [{"id": 1}]


def test_non_finite_numbers_in_rows_and_compiler_artifacts_are_json_null():
    oversized_float = "9" * 310 + ".0"
    response = web.app.test_client().post(
        "/api/run",
        json={"query": f"SELECT n, {oversized_float} AS literal FROM t",
              "csv": "id,n\n1,NaN\n2,Infinity\n3,-Infinity\n4,4.5"},
    )
    assert response.status_code == 200
    report = strict_json(response)
    assert report["error"] is None
    assert report["rows"] == [
        {"n": None, "literal": None},
        {"n": None, "literal": None},
        {"n": None, "literal": None},
        {"n": 4.5, "literal": None},
    ]
    assert next(t for t in report["tokens"] if t["type"] == "NUMBER")["value"] is None
    assert report["ast"]["columns"][1]["expr"]["value"] is None
    assert report["optimized_ast"]["columns"][1]["expr"]["value"] is None


@pytest.mark.parametrize("failure_site", ["backend.compiler.execute", "app.compile_and_run"])
def test_unexpected_compiler_and_flask_errors_are_generic_json(failure_site, monkeypatch):
    def broken(*args):
        raise RuntimeError("internal-detail-marker")

    monkeypatch.setattr(failure_site, broken)
    monkeypatch.setitem(web.app.config, "PROPAGATE_EXCEPTIONS", False)
    response = web.app.test_client().post("/api/run", json={"query": QUERY, "csv": CSV})
    check_error(response, 500, "Runtime")
    assert b"internal-detail-marker" not in response.get_data()


def test_javascript_delivered_by_flask_parses():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to validate JavaScript syntax")

    class ScriptSources(HTMLParser):
        def __init__(self):
            super().__init__()
            self.sources = []

        def handle_starttag(self, tag, attrs):
            if tag == "script":
                source = dict(attrs).get("src")
                assert source, "The query runner should be served as a static script."
                self.sources.append(source)

    client = web.app.test_client()
    page = client.get("/")
    assert page.status_code == 200
    parser = ScriptSources()
    parser.feed(page.get_data(as_text=True))
    assert parser.sources
    for source in parser.sources:
        script = client.get(source)
        assert script.status_code == 200
        result = subprocess.run([node, "--check", "-"], input=script.data, capture_output=True)
        assert result.returncode == 0, result.stderr.decode()
