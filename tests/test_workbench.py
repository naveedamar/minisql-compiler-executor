import json
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

from app import app


class WorkbenchMarkup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elements = {}
        self.scripts = []
        self.body = {}
        self.textarea = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "body":
            self.body = attributes
        if tag == "script":
            self.scripts.append(attributes["src"])
        if "id" in attributes:
            self.elements[attributes["id"]] = {"tag": tag, "attributes": attributes, "value": ""}
        if tag == "textarea":
            self.textarea = attributes["id"]

    def handle_data(self, data):
        if self.textarea:
            self.elements[self.textarea]["value"] += data

    def handle_endtag(self, tag):
        if tag == "textarea":
            self.textarea = None


def test_dataset_preview_uses_full_schema_and_count_with_a_bounded_preview():
    rows = "\n".join(f"{i}, {i * 10}" for i in range(1, 9))
    csv = "\ufeffid,amount\n" + rows + "\n9,8.5\n10,NULL\n"
    response = app.test_client().post("/api/dataset", json={"csv": csv})
    assert response.status_code == 200
    preview = response.get_json()
    assert preview["columns"] == ["id", "amount"]
    assert preview["row_count"] == 10
    assert preview["symbol_table"]["amount"] == {"name": "amount", "type": "FLOAT", "nullable": True}
    assert preview["rows"] == [{"id": i, "amount": float(i * 10)} for i in range(1, 7)]
    assert preview["error"] is None
    options = app.test_client().options("/api/dataset")
    assert options.get_json() == {"error": None}
    assert "POST" in options.headers["Allow"]


@pytest.mark.parametrize(
    ("csv", "phase", "status"),
    [
        ("", "Request", 400),
        ("id,id\n1,2", "Input", 422),
        ("id,ID\n1,2", "Input", 422),
        ('id,name\n1,"broken', "Input", 422),
        ("id,name\n1", "Input", 422),
    ],
)
def test_dataset_preview_returns_structured_validation_errors(csv, phase, status):
    response = app.test_client().post("/api/dataset", json={"csv": csv})
    assert response.status_code == status
    assert response.get_json()["error"]["phase"] == phase


def test_workbench_interactions_with_flask_responses():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for the workbench interaction test")

    client = app.test_client()
    page = WorkbenchMarkup()
    page.feed(client.get("/").get_data(as_text=True))
    sample = page.elements["csv"]["value"]
    initial = page.elements["query"]["value"]
    upload = 'id,name\n9007199254740993,"Comma, Name"\n' + "\n".join(f"{i},Item {i}" for i in range(2, 28))
    edited = "id,score\n1,3.5\n2,\n"
    selection = "SELECT name AS product, NULL AS missing FROM products ORDER BY id LIMIT 2;"
    invalid = "SELECT @ FROM products"
    wildcard = "SELECT * FROM supplied"
    no_rows = "SELECT * FROM supplied WHERE FALSE"
    fixtures = []

    def record(path, **payload):
        response = client.post(path, json=payload)
        fixtures.append({
            "path": path, "payload": payload, "status": response.status_code,
            "response": response.get_data(as_text=True),
        })

    for csv in (sample, upload, edited, "id,id\n1,2", "id,name\n"):
        record("/api/dataset", csv=csv)
    for source, data in (
        (initial, sample), (selection, sample), ("EXPLAIN\n" + selection, sample),
        (invalid, sample), ("EXPLAIN\n" + invalid, sample), (wildcard, upload),
        (no_rows, upload), ("-- first\nEXPLAIN " + selection, sample),
    ):
        record("/api/run", query=source, csv=data)

    scripts = [client.get(path).get_data(as_text=True) for path in page.scripts]
    bundle = {
        "elements": page.elements, "body": page.body, "initial": initial,
        "sample": sample, "upload": upload, "edited": edited, "selection": selection,
        "invalid": invalid, "wildcard": wildcard, "noRows": no_rows,
        "fixtures": fixtures, "scripts": scripts,
    }
    test_file = Path(__file__).with_name("workbench_check.cjs")
    result = subprocess.run([node, str(test_file)], input=json.dumps(bundle), text=True, capture_output=True, timeout=8)
    assert result.returncode == 0, result.stderr + result.stdout
