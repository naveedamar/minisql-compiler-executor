import json
from pathlib import Path

import pytest

import app as minisql
from backend.csv_data import MAX_CSV_CHARS, MAX_CSV_COLUMNS, MAX_CSV_ROWS
from backend.executor import MAX_RESULT_BYTES, json_size_bound


def post_json(client, path, **payload):
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return client.post(path, data=body, content_type="application/json")


def test_health_and_public_assets_available_through_local_entrypoint():
    client = minisql.app.test_client()
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json == {"status": "ok"}
    assert health.headers["Cache-Control"] == "no-store"
    assert "script-src 'self'" in health.headers["Content-Security-Policy"]
    assert "Set-Cookie" not in health.headers

    page = client.get("/")
    assert "CSV only · Max 1 MiB · 10,000 rows · 128 columns" in page.text
    assert "1,048,576 characters" in page.text
    assert "2,097,152 bytes" in page.text
    assert minisql.SAMPLE_TEXT.splitlines()[1] in page.text
    public = Path(minisql.app.root_path) / "public"
    for asset in (public / "static").iterdir():
        response = client.get(f"/static/{asset.name}")
        assert response.status_code == 200
        assert response.data == asset.read_bytes()
        assert f"/static/{asset.name}" in page.text
    assert client.get("/favicon.ico").data == (public / "favicon.ico").read_bytes()


@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_application_request_limit_counts_complete_body_bytes(delta):
    prefix = '{"csv":"id\\n1","padding":"é'.encode()
    suffix = b'"}'
    payload = prefix + b"x" * (minisql.MAX_REQUEST_BYTES - len(prefix) - len(suffix) + delta) + suffix
    response = minisql.app.test_client().post("/api/dataset", data=payload, content_type="application/json")
    assert response.status_code == (413 if delta > 0 else 200)
    if delta > 0:
        assert response.json["error"]["phase"] == "Request"


@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_csv_text_character_boundary_includes_astral_characters(delta):
    prefix = "id,value\n1,🌱\n"
    size = MAX_CSV_CHARS + delta
    row = "a" * 32_000 + ",b\n"
    count, remainder = divmod(size - len(prefix), len(row))
    csv = prefix + row * count + "a" * (remainder - 3) + ",b\n"
    assert len(csv) == size
    client = minisql.app.test_client()
    for path, extras in (("/api/dataset", {}), ("/api/run", {"query": "SELECT * FROM data"})):
        response = post_json(client, path, csv=csv, **extras)
        assert response.status_code == (422 if delta > 0 else 200)
        if delta > 0:
            assert "characters" in response.json["error"]["message"]


def test_direct_json_text_can_exceed_file_bytes_within_character_and_body_limits():
    csv = "cell\n" + ("🌱" * 65_536 + "\n") * 5
    assert len(csv) < MAX_CSV_CHARS < len(csv.encode())
    response = post_json(minisql.app.test_client(), "/api/run", csv=csv, query="SELECT * FROM data LIMIT 0")
    assert response.status_code == 200
    response = post_json(minisql.app.test_client(), "/api/dataset", csv=csv)
    assert response.status_code == 200
    assert response.json["row_count"] == 5


@pytest.mark.parametrize("rows, columns", [(MAX_CSV_ROWS, 1), (1, MAX_CSV_COLUMNS)])
def test_direct_api_accepts_inclusive_row_and_column_limits(rows, columns):
    csv = ",".join(f"c{i}" for i in range(columns)) + "\n" + (",".join(["1"] * columns) + "\n") * rows
    client = minisql.app.test_client()
    preview = post_json(client, "/api/dataset", csv=csv)
    run = post_json(client, "/api/run", csv=csv, query="SELECT * FROM data LIMIT 1")
    assert preview.status_code == run.status_code == 200
    assert preview.json["row_count"] == rows
    assert len(run.json["columns"]) == columns


@pytest.mark.parametrize("path", ["/api/dataset", "/api/run"])
def test_complete_serialized_response_boundary_counts_unicode_and_json_escapes(path, monkeypatch):
    csv = 'name,value\n"🌱 quotes "" and \\",hello\n'
    extras = {"query": "SELECT * FROM data"} if path.endswith("run") else {}
    client = minisql.app.test_client()
    ordinary = post_json(client, path, csv=csv, **extras)
    assert ordinary.status_code == 200
    assert b"\\ud83c\\udf31" in ordinary.data
    assert b'\\"' in ordinary.data and b"\\\\" in ordinary.data
    assert ordinary.headers["Cache-Control"] == "no-store"

    monkeypatch.setattr(minisql, "MAX_RESPONSE_BYTES", len(ordinary.data))
    exact = post_json(client, path, csv=csv, **extras)
    assert exact.status_code == 200
    assert exact.data == ordinary.data

    monkeypatch.setattr(minisql, "MAX_RESPONSE_BYTES", len(ordinary.data) - 1)
    oversized = post_json(client, path, csv=csv, **extras)
    assert oversized.status_code == 422
    assert oversized.json["error"]["phase"] == "Response"
    assert oversized.json.get("rows", []) == []


def test_large_reports_reject_artifact_amplification_even_without_result_rows():
    # Encoded CSV fits under 2 MiB. Repeated JSON-escaped headers exceed 4 MiB.
    csv = ",".join("🌱" * 60_000 + str(i) for i in range(4)) + "\n1,2,3,4\n"
    client = minisql.app.test_client()
    for path, extras in (("/api/dataset", {}), ("/api/run", {"query": "SELECT * FROM data LIMIT 0"})):
        response = post_json(client, path, csv=csv, **extras)
        assert response.status_code == 422
        assert response.json["error"]["phase"] == "Response"
        assert response.json.get("rows", []) == []
        assert response.json.get("ast") is None
        assert len(response.data) < 1024
        assert "🌱" not in response.text


def test_result_amplification_accepts_complete_response_or_fails_with_limiting_advice():
    client = minisql.app.test_client()
    csv = "id\n" + "1\n" * MAX_CSV_ROWS
    query = "SELECT '" + "x" * 480 + "' AS value FROM data"
    good = post_json(client, "/api/run", query=query + " LIMIT 8", csv=csv)
    assert good.status_code == 200
    assert len(good.json["rows"]) == 8
    assert all(state == "complete" for state in good.json["phases"].values())
    assert len(good.data) <= minisql.MAX_RESPONSE_BYTES

    too_large = post_json(client, "/api/run", query=query, csv=csv)
    assert too_large.status_code == 422
    assert too_large.json["rows"] == []
    assert "LIMIT" in too_large.json["error"]["message"]


def test_rows_within_projection_budget_can_exceed_complete_report_budget():
    literal = "x" * 480
    row_size = json_size_bound("value") + json_size_bound(literal) + 5
    rows = (MAX_RESULT_BYTES - 2) // row_size
    csv = "id\n" + "1\n" * rows
    query = f"SELECT '{literal}' AS value FROM data -- " + " comment" * 1_500
    client = minisql.app.test_client()
    response = post_json(client, "/api/run", query=query, csv=csv)
    assert response.status_code == 422
    assert response.json["error"]["phase"] == "Response"
    assert response.json["rows"] == []
    assert "simplify the query" in response.json["error"]["message"]


def test_each_request_uses_its_own_csv_without_a_session():
    client = minisql.app.test_client()
    for csv, value in (("id\n1", 1), ("id\n92", 92)):
        response = post_json(client, "/api/run", query="SELECT * FROM data", csv=csv)
        assert response.json["rows"] == [{"id": value}]
        assert "Set-Cookie" not in response.headers
    assert "92" not in client.get("/").text.split('id="csv"')[1].split("</textarea>")[0]
