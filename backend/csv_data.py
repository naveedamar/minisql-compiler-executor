import csv
import io
import re

from .errors import MiniSQLError


# csv.reader(strict=True) accepts quote characters inside an unquoted field.
# Check those records against the same comma/doubled-quote dialect explicitly.
_FIELD = r'(?:"(?:[^"]|"")*"|[^",\r\n]*)'
_RECORD = re.compile(rf"{_FIELD}(?:,{_FIELD})*(?:\r\n|\r|\n)?")
MAX_CSV_CHARS = 1024 * 1024
MAX_CSV_ROWS = 10_000
MAX_CSV_COLUMNS = 128


def read_csv(csv_text):
    if len(csv_text) > MAX_CSV_CHARS:
        raise MiniSQLError("Input", f"CSV exceeds {MAX_CSV_CHARS:,} characters")
    text = csv_text.removeprefix("\ufeff")
    stream = io.StringIO(text, newline="")
    reader = csv.reader(stream, strict=True)
    headers = None
    rows = []
    while True:
        start_line = reader.line_num + 1
        start = stream.tell()
        try:
            fields = next(reader)
        except StopIteration:
            break
        except csv.Error as err:
            raise MiniSQLError("Input", f"Malformed CSV record: {err}", start_line, 1) from err

        if not fields:
            continue

        if len(fields) > MAX_CSV_COLUMNS:
            raise MiniSQLError("Input", f"CSV exceeds {MAX_CSV_COLUMNS} columns", start_line, 1)
        record = text[start:stream.tell()]
        if '"' in record and not _RECORD.fullmatch(record):
            raise MiniSQLError("Input", "Unexpected quote in an unquoted CSV field", start_line, 1)

        if headers is None:
            headers = [field.strip() for field in fields]
            validate_headers(headers, start_line)
        else:
            if len(rows) >= MAX_CSV_ROWS:
                raise MiniSQLError("Input", f"CSV exceeds {MAX_CSV_ROWS:,} data rows", start_line, 1)
            if len(fields) != len(headers):
                raise MiniSQLError(
                    "Input",
                    f"CSV record has {len(fields)} fields; expected {len(headers)}",
                    start_line,
                    1,
                )
            rows.append(dict(zip(headers, fields)))

    if headers is None:
        raise MiniSQLError("Input", "CSV file has no header row")
    return headers, rows


def validate_headers(headers, line):
    seen = {}
    for header in headers:
        if not header:
            raise MiniSQLError("Input", "CSV headers must not be empty", line, 1)
        key = header.casefold()
        if key in seen:
            previous = seen[key]
            if previous == header:
                message = f"Duplicate CSV header {header!r}. Rename one of the columns."
            else:
                message = f"Ambiguous CSV headers {previous!r} and {header!r}. Column names are case-insensitive."
            raise MiniSQLError("Input", message, line, 1)
        seen[key] = header
