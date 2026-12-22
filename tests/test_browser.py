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


@pytest.mark.parametrize("width", [320, 768])
def test_responsive_layout(page, width):
    page.set_viewport_size({"width": width, "height": 850})
    expect(page.locator("#workspace-divider")).to_be_hidden()
    editor = page.locator("#editor-panel").bounding_box()
    dataset = page.locator("#dataset-panel").bounding_box()
    assert dataset["y"] >= editor["y"] + editor["height"]
    assert page.evaluate("document.documentElement.scrollWidth") == width
    page.locator("#theme").click()
    expect(page.locator("html")).to_have_css("color-scheme", "light")
    page.locator("#phase-execution").click()
    expect(page.locator("#output-plan")).to_contain_text("Scan")
    assert page.evaluate("document.documentElement.scrollWidth") == width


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
