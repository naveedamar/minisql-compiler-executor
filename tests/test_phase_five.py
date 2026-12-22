import logging
import runpy

import pytest

from app import app
from backend.compiler import MAX_EXPRESSION_DEPTH, MAX_QUERY_CHARS, MAX_QUERY_TOKENS, compile_and_run
from backend.csv_data import MAX_CSV_CHARS, MAX_CSV_COLUMNS, MAX_CSV_ROWS

DATA = "id,price,active\n1,20,TRUE\n2,,FALSE\n3,30,\n4,20,TRUE\n"


@pytest.mark.parametrize("path", ["/api/run", "/api/dataset"])
def test_json_body_limit_and_invalid_unicode(path, monkeypatch):
    monkeypatch.setitem(app.config, "MAX_CONTENT_LENGTH", 128)
    client = app.test_client()
    common = {"query": "SELECT * FROM data"} if path.endswith("run") else {}
    oversized = client.post(path, json={**common, "csv": "id\n" + "1\n" * 80})
    assert oversized.status_code == 413
    assert oversized.json["error"]["phase"] == "Request"
    assert oversized.json["rows"] == []
    invalid = client.post(path, json={**common, "csv": "id\n\ud800"})
    assert invalid.status_code == 400
    assert "valid Unicode" in invalid.json["error"]["message"]


def test_page_metadata_icon_and_security_headers():
    client = app.test_client()
    page = client.get("/")
    assert app.debug is False
    assert 'name="description"' in page.text
    assert 'href="/favicon.ico"' in page.text
    icon = client.get("/favicon.ico")
    assert icon.status_code == 200
    assert icon.mimetype == "image/vnd.microsoft.icon"
    assert icon.data.startswith(b"\x00\x00\x01\x00")
    for response in (page, icon, client.get("/api/missing")):
        policy = response.headers["Content-Security-Policy"]
        assert "script-src 'self';" in policy
        assert "frame-ancestors 'none'" in policy
        assert response.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("limit", ["0", "-1", "invalid", "2097153"])
def test_invalid_request_limit_fails_at_startup(limit, monkeypatch):
    monkeypatch.setenv("MINISQL_MAX_REQUEST_BYTES", limit)
    with pytest.raises(ValueError):
        runpy.run_module("app")


def test_request_limit_from_environment_with_debug_off(monkeypatch):
    monkeypatch.setenv("MINISQL_MAX_REQUEST_BYTES", "1024")
    monkeypatch.setenv("FLASK_DEBUG", "1")
    configured_app = runpy.run_module("app")["app"]
    assert configured_app.debug is False
    assert configured_app.config["MAX_CONTENT_LENGTH"] == 1024


@pytest.mark.parametrize(
    ("csv", "message", "line"),
    [
        ("id\n" + " " * MAX_CSV_CHARS, "characters", None),
        ("id\n" + "1\n" * (MAX_CSV_ROWS + 1), "data rows", MAX_CSV_ROWS + 2),
        (",".join(f"c{i}" for i in range(MAX_CSV_COLUMNS + 1)), "columns", 1),
        ('id,note\r\n1,"line 1\r\nline 2"\r\n2,"open', "Malformed CSV", 4),
    ],
)
def test_csv_diagnostics_agree_between_endpoints(csv, message, line):
    client = app.test_client()
    preview = client.post("/api/dataset", json={"csv": csv})
    run = client.post("/api/run", json={"query": "SELECT * FROM data", "csv": csv})
    assert preview.status_code == run.status_code == 422
    assert run.json["error"] == preview.json["error"]
    assert message in run.json["error"]["message"]
    assert run.json["error"]["line"] == line
    assert run.json["phases"]["input"] == "failed"


@pytest.mark.parametrize(
    ("query", "phase", "message"),
    [
        ("--" + "a" * MAX_QUERY_CHARS, "lexical", "characters"),
        ("SELECT " + "1," * MAX_QUERY_TOKENS + "1 FROM data", "lexical", "tokens"),
        ("SELECT " + "1+" * MAX_EXPRESSION_DEPTH + "1 FROM data", "syntax", "nested too deeply"),
        ("SELECT " + "(" * 500 + "1" + ")" * 500 + " FROM data", "syntax", "nested too deeply"),
    ],
)
def test_sql_limits_stop_at_the_appropriate_phase(query, phase, message):
    response = app.test_client().post("/api/run", json={"query": query, "csv": DATA})
    assert response.status_code == 422
    assert response.json["phases"][phase] == "failed"
    assert message in response.json["error"]["message"]
    assert response.json["phases"]["execution"] == "unavailable"


@pytest.mark.parametrize(
    ("select", "csv", "message"),
    [
        ("*", ",".join(f"c{i}" for i in range(101)) + "\n" + ("1," * 100 + "1\n") * 1_000, "cells"),
        ("'" + "é" * 400 + "' AS text", "id\n" + "1\n" * 1_000, "too large"),
    ],
)
def test_result_limits_preserve_plan_and_allow_smaller_queries(select, csv, message):
    client = app.test_client()
    query = f"SELECT {select} FROM data"
    response = client.post("/api/run", json={"query": query, "csv": csv})
    assert response.status_code == 422
    report = response.json
    assert message in report["error"]["message"]
    assert report["rows"] == []
    assert report["phases"]["optimization"] == "complete"
    assert report["operators"][-1]["status"] == "failed"
    response = client.post("/api/run", json={"query": query + " LIMIT 1", "csv": csv})
    assert response.status_code == 200
    assert len(response.json["rows"]) == 1


@pytest.mark.parametrize(
    ("clauses", "expected"),
    [
        ("WHERE (active AND TRUE) OR FALSE ORDER BY price DESC, id DESC", [4, 1]),
        ("WHERE TRUE OR (price / 0 > 1) ORDER BY price, id", [1, 4, 3, 2]),
        ("WHERE NULL OR NOT FALSE ORDER BY id * (2 + 3) DESC LIMIT 2", [4, 3]),
        ("WHERE NULL AND active", []),
        ("ORDER BY price % 0, id DESC LIMIT 0", []),
    ],
)
def test_optimization_preserves_results_and_execution_counts(clauses, expected):
    query = f"EXPLAIN SELECT id, (1 + 2) * 3 AS n, price / 0 AS missing FROM data {clauses}"
    optimized = compile_and_run(query, DATA)
    baseline = compile_and_run(query, DATA, optimize=False)
    for key in ("explain", "columns", "rows", "error", "phases", "bindings", "bound_ast"):
        assert optimized[key] == baseline[key]
    assert optimized["error"] is None
    assert [row["id"] for row in optimized["rows"]] == expected
    for a, b in zip(optimized["operators"], baseline["operators"], strict=True):
        for key in ("operator", "input_rows", "output_rows", "status"):
            assert a[key] == b[key]


def test_out_of_range_integer_reports_runtime_position_with_or_without_optimization():
    factor = "9" * 2200
    query = f"SELECT {factor} * {factor} AS n FROM data"
    optimized = compile_and_run(query, DATA)
    baseline = compile_and_run(query, DATA, optimize=False)
    assert optimized["error"] == baseline["error"]
    assert optimized["error"]["phase"] == "Runtime"
    assert optimized["error"]["col"] == query.index("*") + 1
    assert optimized["operators"][-1]["status"] == "failed"
    response = app.test_client().post("/api/run", json={"query": query, "csv": DATA})
    assert response.status_code == 500
    assert response.json["error"] == optimized["error"]


def test_unexpected_optimizer_error_keeps_previous_artifacts(monkeypatch, caplog):
    def fail(*args):
        raise ValueError("internal detail")

    monkeypatch.setattr("backend.compiler.Optimizer.optimize", fail)
    with caplog.at_level(logging.ERROR, logger="backend.compiler"):
        report = compile_and_run("SELECT price FROM data", DATA)
    assert report["phases"]["optimization"] == "failed"
    assert report["phases"]["execution"] == "unavailable"
    assert report["bound_ast"]["columns"][0]["expr"]["name"] == "price"
    assert report["error"]["message"] == "An unexpected error occurred."
    assert "internal detail" in caplog.text
