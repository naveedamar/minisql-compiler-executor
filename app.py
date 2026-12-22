from json import JSONEncoder
from math import isfinite
from os import environ
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import BadRequest, HTTPException, InternalServerError, UnsupportedMediaType

from backend.compiler import compile_and_run, new_report
from backend.csv_data import MAX_CSV_CHARS, MAX_CSV_COLUMNS, MAX_CSV_ROWS, read_csv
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


MIB = 1024 * 1024
MAX_UPLOAD_BYTES = MIB
MAX_REQUEST_BYTES = 2 * MIB
MAX_RESPONSE_BYTES = 4 * MIB

app = MiniSQLApp(__name__, static_folder="public/static", static_url_path="/static")
app.config.update(DEBUG=False, MAX_CONTENT_LENGTH=MAX_REQUEST_BYTES)
if "MINISQL_MAX_REQUEST_BYTES" in environ:
    request_bytes = int(environ["MINISQL_MAX_REQUEST_BYTES"])
    if not 0 < request_bytes <= MAX_REQUEST_BYTES:
        raise ValueError(f"MINISQL_MAX_REQUEST_BYTES must be between 1 and {MAX_REQUEST_BYTES}")
    app.config["MAX_CONTENT_LENGTH"] = request_bytes

SAMPLE_CSV = Path(__file__).parent / "sample_products.csv"
SAMPLE_TEXT = SAMPLE_CSV.read_text(encoding="utf-8") if SAMPLE_CSV.exists() else ""
PREVIEW_SIZES = (5, 10, 15, 20, 25)


@app.route("/")
def index():
    return render_template(
        "index.html", sample_csv=SAMPLE_TEXT, upload_bytes=MAX_UPLOAD_BYTES,
        upload_mib=MAX_UPLOAD_BYTES // MIB, csv_chars=f"{MAX_CSV_CHARS:,}",
        csv_rows=f"{MAX_CSV_ROWS:,}", csv_columns=MAX_CSV_COLUMNS,
        preview_sizes=PREVIEW_SIZES,
        request_bytes=app.config["MAX_CONTENT_LENGTH"], request_mib=MAX_REQUEST_BYTES // MIB,
    )


@app.get("/favicon.ico")
def favicon():
    return send_from_directory(Path(app.root_path) / "public", "favicon.ico", mimetype="image/vnd.microsoft.icon")


@app.get("/health")
def health():
    return jsonify(status="ok")


def is_api_request():
    return request.path == "/api" or request.path.startswith("/api/")


@app.after_request
def security_headers(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self'; font-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if is_api_request() or request.path == "/health":
        response.headers["Cache-Control"] = "no-store"
    return response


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
        try:
            payload[field].encode("utf-8")
        except UnicodeEncodeError as error:
            raise BadRequest(f"'{field}' must contain valid Unicode text.") from error
    return payload


def api_options(payload):
    response = api_json(payload)
    response.headers["Allow"] = "POST, OPTIONS"
    return response


def api_json(payload, status=200):
    # ASCII-escaped JSON makes every character one wire byte, including escape sequences.
    encoder = JSONEncoder(ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))
    body = bytearray()
    for chunk in encoder.iterencode(json_safe(payload)):
        if len(body) + len(chunk) + 1 > MAX_RESPONSE_BYTES:
            advice = (
                "Use LIMIT, select fewer columns, or simplify the query."
                if request.endpoint == "api_run" else "Choose fewer preview rows, or use shorter values or fewer columns."
            )
            error = MiniSQLError("Response", f"The JSON response exceeds {MAX_RESPONSE_BYTES:,} bytes. {advice}")
            diagnostic = new_report() if request.endpoint == "api_run" else {}
            diagnostic["error"] = error.to_dict()
            response = jsonify(diagnostic)
            response.status_code = 422
            return response
        body.extend(chunk.encode("ascii"))
    body.append(10)
    return app.response_class(bytes(body), status=status, mimetype="application/json")


@app.route("/api/run", methods=["POST", "OPTIONS"], merge_slashes=False)
def api_run():
    if request.method == "OPTIONS":
        return api_options(new_report())

    payload = read_json_fields("query", "csv")
    report = compile_and_run(payload["query"], payload["csv"])
    if report["error"] is None:
        return api_json(report)
    status = 500 if report["error"]["phase"] == "Runtime" else 422
    return api_json(report, status)


@app.route("/api/dataset", methods=["POST", "OPTIONS"], merge_slashes=False)
def api_dataset():
    if request.method == "OPTIONS":
        return api_options({"error": None})

    payload = read_json_fields("csv")
    preview_rows = payload.get("preview_rows", PREVIEW_SIZES[0])
    if type(preview_rows) is not int or preview_rows not in PREVIEW_SIZES:
        choices = ", ".join(map(str, PREVIEW_SIZES))
        raise BadRequest(f"'preview_rows' must be one of {choices}.")

    try:
        columns, raw_rows = read_csv(payload["csv"])
        schema = infer_schema(columns, raw_rows)
        rows = [
            {name: cast_value(row[name], schema[name]["type"]) for name in columns}
            for row in raw_rows[:preview_rows]
        ]
    except MiniSQLError as error:
        return api_json({"error": error.to_dict()}, 422)
    return api_json({
        "columns": columns, "symbol_table": schema, "rows": rows, "row_count": len(raw_rows), "error": None,
    })


@app.errorhandler(HTTPException)
def handle_http_error(error):
    if not is_api_request():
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
