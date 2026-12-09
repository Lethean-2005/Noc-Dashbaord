"""Shared large-table scrolling, full-record search and refresh compatibility."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def page():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1000, "height": 700})
        yield page
        browser.close()


def mount(page, count=2000, grouped=False):
    rows = "".join(
        f'<tr data-id="{i}"><td>SITE{i:05d}</td><td>{"long device name " * 10}</td>'
        f'<td><button onclick="window.clicked={i}">Action</button></td></tr>'
        for i in range(count)
    )
    if grouped:
        rows = rows.replace("</tr><tr", "</tr></tbody><tbody><tr", 1)
    page.set_content(
        '<div class="alarm-header"><span class="alarm-row-count">2000 records</span></div>'
        '<p class="table-scope-note">POP impact totals</p>'
        '<div class="alarm-table-wrap drilldown-table-wrap" style="height:350px">'
        '<table class="alarm-table"><thead><tr><th>Site</th><th>Device</th><th>Action</th></tr>'
        f'</thead><tbody>{rows}</tbody></table></div>'
    )
    page.add_style_tag(path=str(ROOT / "app/static/css/components/tables.css"))
    page.add_script_tag(path=str(ROOT / "app/static/js/table-window.js"))
    page.add_script_tag(path=str(ROOT / "app/static/js/table.js"))
    page.evaluate("document.dispatchEvent(new Event('DOMContentLoaded'))")


def test_large_table_search_scroll_actions_and_refresh(page):
    mount(page)
    assert page.locator(".table-window-spacer").count() == 2
    assert page.locator("tbody tr[data-id]").count() < 60
    width = page.locator("table").evaluate("e => e.getBoundingClientRect().width")
    full_height = page.locator(".alarm-table-wrap").evaluate("e => e.scrollHeight")
    page.locator(".alarm-table-wrap").evaluate("e => e.scrollTop=e.scrollHeight")
    page.wait_for_function("document.querySelector('tr[data-id=\"1999\"]') !== null")
    assert abs(page.locator("table").evaluate("e => e.getBoundingClientRect().width") - width) < 1
    assert abs(page.locator(".alarm-table-wrap").evaluate("e => e.scrollHeight") - full_height) < 2
    page.locator("tr[data-id='1999'] button").click()
    assert page.evaluate("window.clicked") == 1999
    page.locator(".alarm-table-wrap").evaluate("e => e.scrollTop=0")
    page.wait_for_function("document.querySelector('tr[data-id=\"0\"]') !== null")
    page.locator(".alarm-search").fill("SITE01998")
    page.wait_for_function("document.querySelector('.alarm-row-count').textContent === '1 record'")
    assert page.locator("tbody tr[data-id]").count() == 1
    assert page.locator("tr[data-id='1998']").is_visible()
    page.locator(".alarm-search").fill("not-present")
    page.wait_for_function("!document.querySelector('.search-empty-row').hidden")
    assert page.locator("tbody tr[data-id]").count() == 0
    page.locator(".alarm-search").fill("")
    page.wait_for_function("document.querySelector('.alarm-row-count').textContent === '2000 records'")
    page.evaluate("window.NocTableSearch(document.querySelector('.alarm-table-wrap'))")
    assert page.locator(".table-window-spacer").count() == 2
    assert page.locator("colgroup").count() == 1
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    assert page.locator("tbody tr[data-id]").count() == 2000
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    page.wait_for_function("document.querySelectorAll('tbody tr[data-id]').length < 60")
    page.set_viewport_size({"width": 500, "height": 700})
    page.locator(".alarm-table-wrap").evaluate("e => {e.scrollTop=e.scrollHeight;e.scrollLeft=e.scrollWidth}")
    page.wait_for_function("document.querySelector('tr[data-id=\"1999\"]') !== null")
    assert page.locator("tbody tr[data-id]").count() < 60
    # The scheduled table refresher replaces tbody before reinitializing search.
    page.evaluate("""() => {
      const body = document.createElement('tbody');
      body.innerHTML = '<tr><td>NEW</td><td>Device</td><td>Action</td></tr>';
      document.querySelector('tbody').replaceWith(body);
      window.NocTableSearch(document.querySelector('.alarm-table-wrap'));
    }""")
    assert page.locator("tbody").inner_text() == "NEW\tDevice\tAction"
    assert page.locator("colgroup").count() == 0


@pytest.mark.parametrize("count,grouped", [(20, False), (350, True)])
def test_small_and_grouped_tables_keep_all_rows(page, count, grouped):
    mount(page, count, grouped)
    assert page.locator(".table-window-spacer").count() == 0
    assert page.locator("tbody tr[data-id]").count() == count
    page.locator(".alarm-search").fill("SITE00019")
    page.wait_for_function("document.querySelector('.alarm-row-count').textContent === '1 record'")
    assert page.locator("tr[data-id='19']").is_visible()


def test_uneven_rows_keep_original_layout(page):
    mount(page, count=350)
    page.evaluate("""() => {
      const wrap = document.querySelector('.alarm-table-wrap');
      window.dispatchEvent(new Event('beforeprint'));
      document.querySelector('tr[data-id="100"] td').style.height = '100px';
      window.NocTableSearch(wrap);
    }""")
    assert page.locator('.table-window-spacer').count() == 0
    assert page.locator('tbody tr[data-id]').count() == 350
