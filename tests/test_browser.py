import os
from pathlib import Path
from threading import Thread

import pytest
from werkzeug.serving import make_server

from app import app

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect


@pytest.fixture(scope="module")
def live_url():
    server = make_server("127.0.0.1", 0, app)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture(scope="module")
def browser():
    executable = os.environ.get("MINISQL_CHROMIUM_EXECUTABLE")
    with playwright.sync_playwright() as driver:
        instance = driver.chromium.launch(executable_path=executable)
        yield instance
        instance.close()


@pytest.fixture
def page(browser, live_url):
    context = browser.new_context(viewport={"width": 1440, "height": 1040}, device_scale_factor=1)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda entry: errors.append(entry.text) if entry.type == "error" and
            "Content Security Policy" in entry.text else None)
    page.goto(live_url)
    expect(page.locator("#status-dot")).to_have_attribute("data-state", "success")
    expect(page.locator("#dataset-stats")).to_contain_text("7 rows")
    yield page
    context.close()
    assert not errors, errors


def screenshot(target, filename):
    folder = os.environ.get("MINISQL_SCREENSHOT_DIR")
    if folder:
        path = Path(folder)
        path.mkdir(parents=True, exist_ok=True)
        target.screenshot(path=path / filename, animations="disabled")


def test_desktop_workbench_and_compiler_visualizations(page):
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(page.locator("#workspace-divider")).to_be_visible()
    expect(page.locator("#result")).to_contain_text("Laptop")
    screenshot(page, "workbench-dark.png")

    page.locator("#workspace-divider").press("ArrowRight")
    expect(page.locator("#workspace-divider")).to_have_attribute("aria-valuenow", "61")
    page.locator("#docs-open").click()
    expect(page.locator("#docs")).to_be_visible()
    page.locator("#docs-close").click()
    expect(page.locator("#docs-open")).to_be_focused()

    page.locator("#query").fill("SELECT name, price * (2 + 3) AS total FROM products ORDER BY price DESC LIMIT 3")
    page.locator("#query").press("Control+Enter")
    expect(page.locator("#result-count")).to_have_text("3 rows")
    page.locator("#guided-toggle").click()
    expect(page.locator("#input-artifact")).to_contain_text("AS total")
    page.locator("#guided-next").click()
    page.locator("[data-token-index]").first.click()
    expect(page.locator("#code-display .source-range")).to_have_text("SELECT")
    page.locator("#tab-optimizations").click()
    page.locator("[data-rewrite-index]").first.click()
    expect(page.locator("#optimized-ast")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#ast-surface .ast-changed").first).to_be_visible()
    page.locator("#ast-zoom-in").click()
    expect(page.locator("#ast-summary")).to_contain_text("125%")
    page.locator("#ast-reset").click()
    page.locator("#ast-branch").click()
    expect(page.locator("#ast-surface [data-node-index]")).to_have_count(1)
    page.locator("#ast-expand").click()
    expect(page.locator("#ast-surface [data-node-index]").nth(1)).to_be_visible()
    page.locator("#json-format").click()
    expect(page.locator("#ast")).to_contain_text('"SelectStmt"')
    page.locator("#tree-format").click()

    page.locator("#guided-toggle").click()
    page.locator("#theme").click()
    expect(page.locator("html")).to_have_css("color-scheme", "light")
    page.locator("#ast-zoom-out").click()
    page.locator("#ast-surface .ast-changed").first.click()
    screenshot(page.locator("#compiler"), "compiler-light.png")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    expect(page.locator("#tab-ast")).to_have_attribute("aria-selected", "true")
    page.locator("#explain").click()
    expect(page.locator("#tab-plan")).to_have_attribute("aria-selected", "true")
    expect(page.locator("#output-plan")).to_contain_text("Project")


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_example_selection_follows_the_sql_draft_and_keeps_results_distinct(page, theme):
    if theme == "light":
        page.locator("#theme").click()
    expect(page.locator("html")).to_have_css("color-scheme", theme)
    examples = page.locator("#examples")
    selection = examples.locator("option:checked")
    query = page.locator("#query")
    result_count = page.locator("#result-count")
    expect(selection).to_have_text("Filter and sort")
    expect(result_count).to_have_text("2 rows")

    examples.select_option("projection")
    expect(selection).to_have_text("Computed columns")
    expect(query).to_be_focused()
    example = query.input_value()
    assert "inventory_value" in example
    expect(result_count).to_have_text("2 rows · Previous run")
    expect(page.locator("#result thead")).not_to_contain_text("inventory_value")

    page.locator("#run").click()
    expect(result_count).to_have_text("5 rows")
    expect(page.locator("#result thead")).to_contain_text("inventory_value")
    expect(selection).to_have_text("Computed columns")

    edited = example.replace("LIMIT 5", "LIMIT 3")
    assert edited != example
    query.fill(edited)
    expect(selection).to_have_text("Custom query")
    expect(result_count).to_have_text("5 rows · Previous run")
    page.locator("#explain").click()
    expect(page.locator("#tab-plan")).to_have_attribute("aria-selected", "true")
    expect(page.locator("#output-mode")).to_have_text("EXPLAIN")
    expect(page.locator("#output-plan")).to_contain_text("Project")
    expect(query).to_have_value(edited)
    expect(selection).to_have_text("Custom query")
    page.locator("#tab-results").click()
    expect(result_count).to_have_text("3 rows")

    query.fill(example)
    expect(selection).to_have_text("Computed columns")
    expect(result_count).to_have_text("3 rows · Previous run")
    query.fill(" \t\n")
    expect(selection).to_have_text("Examples")
    examples.select_option("boolean")
    expect(selection).to_have_text("Boolean expressions")
    assert "in_stock" in query.input_value()
    page.locator("#clear-query").click()
    expect(query).to_have_value("")
    expect(selection).to_have_text("Examples")
    expect(result_count).to_have_text("3 rows · Previous run")


@pytest.mark.parametrize("width", [320, 375, 390, 768])
def test_responsive_layout(page, width):
    page.set_viewport_size({"width": width, "height": 850})
    expect(page.locator("#workspace-divider")).to_be_hidden()
    editor = page.locator("#editor-panel").bounding_box()
    dataset = page.locator("#dataset-panel").bounding_box()
    assert dataset["y"] >= editor["y"] + editor["height"]
    assert page.evaluate("document.documentElement.scrollWidth") == width
    page.locator("#theme").click()
    expect(page.locator("html")).to_have_css("color-scheme", "light")
    page.locator("#preview-size").select_option("25")
    expect(page.locator("#preview tbody tr")).to_have_count(7)
    page.locator("#phase-execution").click()
    expect(page.locator("#output-plan")).to_contain_text("Scan")
    assert page.evaluate("document.documentElement.scrollWidth") == width


def test_preview_sizes_use_cached_rows_and_sql_runs_against_the_full_csv(page):
    size = page.locator("#preview-size")
    rows = page.locator("#preview tbody tr")
    expect(size).to_have_value("5")
    expect(rows).to_have_count(5)
    requests = []

    def record_preview(request):
        if request.url.endswith("/api/dataset"):
            requests.append(request.post_data_json["preview_rows"])

    page.on("request", record_preview)
    size.select_option("10")
    expect(rows).to_have_count(7)
    assert requests == []

    file_input = page.locator("#csv-file")
    csv = "id\n" + "".join(f"{i}\n" for i in range(1, 31))
    file_input.set_input_files({"name": "large.csv", "mimeType": "text/csv", "buffer": csv.encode()})
    expect(page.locator("#dataset-stats")).to_contain_text("30 rows")
    expect(size).to_have_value("10")

    for selected in (5, 10, 15, 20, 25):
        size.select_option(str(selected))
        expect(rows).to_have_count(selected)
        expect(rows.last.locator("td")).to_have_text(str(selected))
    assert requests == [25]

    page.locator("#query").fill("SELECT id FROM data ORDER BY id DESC")
    page.locator("#run").click()
    expect(page.locator("#result-count")).to_have_text("30 rows")
    expect(page.locator("#result tbody td").first).to_have_text("30")
    size.select_option("15")
    expect(page.locator("#result-count")).to_have_text("30 rows")
    assert requests == [25]

    file_input.set_input_files({
        "name": "small.csv", "mimeType": "text/csv", "buffer": b"id\n8\n9\n10\n",
    })
    expect(rows).to_have_count(3)
    expect(size).to_have_value("15")
    page.locator("#dataset-source").click()
    expect(size).to_be_hidden()
    page.locator("#csv").fill("id\n42\n51")
    expect(page.locator("#dataset-stats")).to_contain_text("2 rows")
    page.locator("#dataset-preview").click()
    expect(size).to_have_value("15")
    expect(rows).to_have_count(2)
    assert requests == [25, 25, 25]
    page.locator("#reset-dataset").click()
    expect(rows).to_have_count(7)
    expect(size).to_have_value("15")
    assert requests == [25, 25, 25, 25]


def test_preview_keeps_small_cached_sizes_available_if_the_maximum_response_is_too_large(page, monkeypatch):
    monkeypatch.setattr("app.MAX_RESPONSE_BYTES", 1_600)
    requests = []

    def record_preview(request):
        if request.url.endswith("/api/dataset"):
            requests.append(request.post_data_json["preview_rows"])

    page.on("request", record_preview)
    csv = "label_" + "a" * 90 + "\n" + "example\n" * 30
    page.locator("#csv-file").set_input_files({
        "name": "wide-preview.csv", "mimeType": "text/csv", "buffer": csv.encode(),
    })
    rows = page.locator("#preview tbody tr")
    size = page.locator("#preview-size")
    expect(rows).to_have_count(5)
    assert requests == [25, 5]
    size.select_option("25")
    expect(page.locator("#dataset-error")).to_contain_text("Response error")
    expect(rows).to_have_count(0)
    size.select_option("5")
    expect(page.locator("#dataset-error")).to_be_hidden()
    expect(rows).to_have_count(5)
    assert requests == [25, 5, 25]


def test_uploaded_markup_is_text_in_the_editor_and_compiler_outputs(page):
    header = "<mini-header>"
    cell = "<mini-cell>"
    literal = "<mini-literal>"
    page.locator("#csv-file").set_input_files({
        "name": "literal-markup.csv", "mimeType": "text/csv",
        "buffer": (f"id,{header}\n" + "".join(f"{i},{cell}\n" for i in range(30))).encode(),
    })
    expect(page.locator("#preview thead")).to_contain_text(header)
    expect(page.locator("#preview tbody")).to_contain_text(cell)
    page.locator("#query").fill("SELECT * FROM data ORDER BY id")
    page.locator("#run").click()
    expect(page.locator("#result-count")).to_have_text("30 rows")
    expect(page.locator("#result td").first).to_have_text("0")
    page.locator("#next-page").click()
    expect(page.locator("#result td").first).to_have_text("25")
    expect(page.locator("#result tbody")).to_contain_text(cell)
    with page.expect_download() as download:
        page.locator("#export-results").click()
    assert download.value.path().read_text().splitlines()[-1] == f"29,{cell}"
    page.locator("#tab-symbols").click()
    expect(page.locator("#output-symbols")).to_contain_text(header)

    page.locator("#query").fill(
        f"SELECT '{literal}' AS label FROM data WHERE '{literal}' = '{literal}' ORDER BY '{literal}' LIMIT 1"
    )
    expect(page.locator("#code-display")).to_contain_text(literal)
    page.locator("#run").click()
    expect(page.locator("#result")).to_contain_text(literal)
    page.locator("#tab-tokens").click()
    expect(page.locator("#output-tokens")).to_contain_text(literal)
    page.locator("#tab-ast").click()
    expect(page.locator("#ast-surface")).to_contain_text(literal)
    page.locator("#json-format").click()
    expect(page.locator("#ast")).to_contain_text(literal)
    page.locator("#tab-optimizations").click()
    expect(page.locator("#output-optimizations")).to_contain_text(literal)
    page.locator("#tab-plan").click()
    expect(page.locator("#output-plan")).to_contain_text(literal)
    page.locator("#query").fill("SELECT missing FROM data")
    page.locator("#run").click()
    expect(page.locator("#query-error")).to_contain_text("Semantic error")
    expect(page.locator("#phase-semantic")).to_have_attribute("data-state", "failed")
    assert page.locator("mini-header, mini-cell, mini-literal").count() == 0


def make_csv_upload(size):
    prefix = b"id,text\n1,ready\n"
    row = b"2," + b"a" * 32_000 + b"\n"
    count, remainder = divmod(size - len(prefix) - 3, len(row))
    return prefix + row * count + b"3," + b"a" * remainder + b"\n"


@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_browser_upload_uses_inclusive_file_byte_limit(page, delta):
    limit = int(page.locator("body").get_attribute("data-upload-bytes"))
    csv = make_csv_upload(limit + delta)
    assert len(csv) == limit + delta
    page.locator("#csv-file").set_input_files({
        "name": "boundary.csv", "mimeType": "text/csv", "buffer": csv,
    })
    if delta > 0:
        expect(page.locator("#dataset-error")).to_contain_text("1,048,576 bytes")
        expect(page.locator("#dataset-name")).to_have_text("sample_products.csv")
    else:
        expect(page.locator("#dataset-name")).to_have_text("boundary.csv")
        expect(page.locator("#preview")).to_contain_text("ready")
    expect(page.locator("#dataset-limits")).to_have_text("CSV only · Max 1 MiB · 10,000 rows · 128 columns")


def test_drop_and_pasted_csv_enforce_the_same_limits(page):
    docs = page.locator("#docs")
    page.locator("#docs-open").click()
    expect(docs).to_contain_text("1,048,576 characters")
    expect(docs).to_contain_text("2 MiB by default")
    page.locator("#docs-close").click()

    def drop_file(filename, content):
        transfer = page.evaluate_handle(
            "([name, text]) => { const data = new DataTransfer(); "
            "data.items.add(new File([text], name, {type: 'text/csv'})); return data; }",
            [filename, content],
        )
        page.locator("#dataset-panel").dispatch_event("drop", {"dataTransfer": transfer})

    limit = int(page.locator("body").get_attribute("data-upload-bytes"))
    drop_file("ignored.csv", "a" * (limit + 1))
    expect(page.locator("#dataset-error")).to_contain_text("1,048,576 bytes")
    drop_file("replacement.csv", "id\n99")
    expect(page.locator("#preview")).to_contain_text("99")

    page.locator("#dataset-source").click()
    source = page.locator("#csv")
    expect(source).to_be_visible()

    def paste_csv(text):
        source.evaluate(
            "(element, text) => { element.value = text; "
            "element.dispatchEvent(new InputEvent('input', {inputType: 'insertFromPaste', bubbles: true})); }",
            text,
        )

    paste_csv("id\n" + "1\n" * 10_001)
    expect(page.locator("#dataset-error")).to_contain_text("10,000 data rows")
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.evaluate("text => navigator.clipboard.writeText(text)", ",".join(f"c{i}" for i in range(129)))
    source.press("ControlOrMeta+a")
    source.press("ControlOrMeta+v")
    expect(page.locator("#dataset-error")).to_contain_text("128 columns")
    paste_csv("id\n" + "a" * limit)
    expect(page.locator("#dataset-error")).to_contain_text("1,048,576 characters")
    paste_csv("id\n" + "🌱" * (limit // 2 + 1))
    expect(page.locator("#dataset-error")).to_contain_text("2,097,152 bytes")


def test_browser_works_without_storage_and_reloads_the_sample(page):
    page.add_init_script("Object.defineProperty(window, 'localStorage', {get() { throw new Error('disabled'); }});")
    page.reload()
    expect(page.locator("#status-dot")).to_have_attribute("data-state", "success")
    page.locator("#theme").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    page.locator("#csv-file").set_input_files({
        "name": "temporary.csv", "mimeType": "text/csv", "buffer": b"id\n99\n",
    })
    expect(page.locator("#preview")).to_contain_text("99")
    page.reload()
    expect(page.locator("#dataset-stats")).to_contain_text("7 rows")
    expect(page.locator("#dataset-name")).to_have_text("sample_products.csv")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
