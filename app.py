from math import isfinite
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import BadRequest, HTTPException, InternalServerError, UnsupportedMediaType

from backend.compiler import compile_and_run, new_report
from backend.csv_data import read_csv
from backend.errors import MiniSQLError
from backend.semantic import cast_value, infer_schema


def json_safe(value):
    """Represent non-finite floats as null throughout a compiler report."""
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    return value


def reject_json_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


class StrictJSONProvider(DefaultJSONProvider):
    def dumps(self, obj, **kwargs):
        kwargs["allow_nan"] = False
        return super().dumps(json_safe(obj), **kwargs)

    def loads(self, s, **kwargs):
        kwargs["parse_constant"] = reject_json_constant
        return super().loads(s, **kwargs)


class MiniSQLApp(Flask):
    json_provider_class = StrictJSONProvider


app = MiniSQLApp(__name__)
SAMPLE_CSV = Path(__file__).parent / "sample_products.csv"
PREVIEW_ROWS = 6


@app.route("/")
def index():
    csv_text = SAMPLE_CSV.read_text(encoding="utf-8") if SAMPLE_CSV.exists() else ""
    return render_template("index.html", sample_csv=csv_text)


def read_json_fields(*fields):
    if not request.is_json:
        raise UnsupportedMediaType("Content-Type must be application/json.")
    try:
        payload = request.get_json()
    except (BadRequest, RecursionError) as err:
        raise BadRequest("Request body must contain valid JSON.") from err
    if not isinstance(payload, dict):
        raise BadRequest("Request body must be a JSON object.")
    for field in fields:
        if not isinstance(payload.get(field), str) or not payload[field].strip():
            raise BadRequest(f"'{field}' must be a non-empty string.")
    return payload


def api_options(payload):
    response = jsonify(payload)
    response.headers["Allow"] = "POST, OPTIONS"
    return response


@app.route("/api/run", methods=["POST", "OPTIONS"], merge_slashes=False)
def api_run():
    if request.method == "OPTIONS":
        return api_options(new_report())

    payload = read_json_fields("query", "csv")
    report = compile_and_run(payload["query"], payload["csv"])
    if report["error"] is None:
        return jsonify(report)
    status = 500 if report["error"]["phase"] == "Runtime" else 422
    return jsonify(report), status


@app.route("/api/dataset", methods=["POST", "OPTIONS"], merge_slashes=False)
def api_dataset():
    if request.method == "OPTIONS":
        return api_options({"error": None})

    payload = read_json_fields("csv")
    try:
        columns, raw_rows = read_csv(payload["csv"])
        schema = infer_schema(columns, raw_rows)
        rows = [
            {name: cast_value(row[name], schema[name]["type"]) for name in columns}
            for row in raw_rows[:PREVIEW_ROWS]
        ]
    except MiniSQLError as error:
        return jsonify(error=error.to_dict()), 422
    return jsonify(columns=columns, symbol_table=schema, rows=rows, row_count=len(raw_rows), error=None)


@app.errorhandler(HTTPException)
def handle_http_error(error):
    if request.path != "/api" and not request.path.startswith("/api/"):
        return error

    report = new_report()
    if isinstance(error, InternalServerError):
        diagnostic = MiniSQLError("Runtime", "An unexpected error occurred.")
    else:
        diagnostic = MiniSQLError("Request", error.description)
    report["error"] = diagnostic.to_dict()
    response = error.get_response()
    response.set_data(app.json.dumps(report))
    response.mimetype = "application/json"
    return response


if __name__ == "__main__":
    app.run(debug=False)
