"""Large Cell drilldowns remain scrollable with a bounded number of DOM rows."""

import threading
import pytest
from werkzeug.serving import make_server, WSGIRequestHandler
from app.cell_kpis import KPIS
from app.repositories.cell.cell_cache_repository import save_snapshot


def test_cell_virtual_scrolling_and_mobile(app):
    playwright = pytest.importorskip("playwright.sync_api")
    rows = [
        dict(
            vendor="Huawei",
            cell_name=f"CELL1234_{i:05d}",
            site_code="1234",
            invalid=[],
            **{k.key: 90 if k.key == "prb" else 1 for k in KPIS},
        )
        for i in range(2000)
    ]
    save_snapshot("2026-11-26 08:00:00", rows)

    class QuietHandler(WSGIRequestHandler):
        def log_request(self, *args, **kwargs):
            pass

    server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with playwright.sync_playwright() as driver:
            try:
                browser = driver.chromium.launch(channel="msedge", headless=True)
            except playwright.Error:
                pytest.skip("Microsoft Edge is unavailable")
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/cells")
                page.wait_for_load_state("networkidle")
                assert page.locator(".cell-kpi").count() == 8
                page.evaluate(
                    "Object.defineProperty(document, 'fullscreenElement', { configurable: true, get: () => document.documentElement }); document.dispatchEvent(new Event('fullscreenchange'))"
                )
                assert "ti-minimize" in page.locator(
                    'button[aria-label="Fullscreen"] i'
                ).get_attribute("class")
                page.evaluate(
                    "Object.defineProperty(document, 'fullscreenElement', { configurable: true, get: () => null }); document.dispatchEvent(new Event('fullscreenchange'))"
                )
                assert "ti-maximize" in page.locator(
                    'button[aria-label="Fullscreen"] i'
                ).get_attribute("class")
                for selector in (
                    ".cell-kpi",
                    ".cell-panel",
                    ".cell-vendor-trigger",
                    ".cell-search input",
                ):
                    assert (
                        page.locator(selector).first.evaluate(
                            "e => getComputedStyle(e).borderRadius"
                        )
                        == "3px"
                    )
                search = page.locator(".cell-search input")
                neutral = search.evaluate("e => getComputedStyle(e).borderColor")
                search.hover()
                search.click()
                assert search.evaluate("e => getComputedStyle(e).borderColor") == neutral
                trigger = page.locator(".cell-vendor-filter > .cell-vendor-trigger")
                neutral = trigger.evaluate("e => getComputedStyle(e).borderColor")
                trigger.click()
                assert trigger.evaluate("e => getComputedStyle(e).borderColor") == neutral
                options = page.get_by_role("group", name="Vendor options", exact=True)
                assert options.is_visible()
                assert options.evaluate("e => getComputedStyle(e).borderRadius") == "3px"
                page.locator(".cell-vendor-option").filter(has_text="Nokia").click()
                assert page.locator("#cell-vendor-value").inner_text() == "Nokia"
                assert options.is_visible()
                options.locator("[data-select-all]").check()
                page.locator(".cell-heading h1").click()
                assert not options.is_visible()
                assert page.locator(".cell-table").count() == 0
                page.locator("#global-search").fill("DL PRB")
                assert page.locator("#search-results a").count() == 1
                page.locator("#global-search").press("Enter")
                page.wait_for_load_state("networkidle")
                assert "/cells/drilldown?" in page.url
                assert page.locator(".cell-kpi").count() == 0
                assert (
                    page.locator(".cell-detail").evaluate("e => getComputedStyle(e).borderRadius")
                    == "3px"
                )
                assert (
                    page.locator(".cell-table-scroll").evaluate(
                        "e => getComputedStyle(e).borderRadius"
                    )
                    == "3px"
                )
                assert page.locator(".cell-table").evaluate(
                    "e => e.classList.contains('alarm-table')"
                )
                assert page.locator(".cell-table thead th").all_text_contents() == [
                    "Vendor",
                    "Site code",
                    "Cell",
                    "Measured value",
                    "Status",
                ]
                visible = page.locator(".cell-table tbody tr:not([aria-hidden])").first
                assert visible.locator("td").nth(1).inner_text() == "1234"
                assert "CELL1234_" in visible.locator("td").nth(2).inner_text()
                assert page.locator(".cell-table").get_attribute("aria-rowcount") == "2001"
                assert page.locator(".cell-table tbody tr").count() < 100
                viewport = page.locator(".cell-table-scroll")
                viewport.evaluate("e => e.scrollTop=e.scrollHeight")
                page.wait_for_timeout(150)
                assert "CELL1234_01999" in page.locator(".cell-table tbody").inner_text()
                assert page.locator(".cell-table tbody tr").count() < 100
                for width in (768, 390):
                    page.set_viewport_size({"width": width, "height": 850})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                # Header search on drilldown must submit the full cached-data filter.
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.locator("#global-search").fill("CELL1234_01999")
                page.locator("#global-search").press("Enter")
                page.wait_for_load_state("networkidle")
                assert page.locator(".cell-table tbody tr").count() == 1
                assert "CELL1234_01999" in page.locator(".cell-table tbody").inner_text()
                page.locator("a").filter(has_text="Back to cells").click()
                page.wait_for_load_state("networkidle")
                assert page.locator(".cell-kpi").count() == 8
                assert page.locator(".cell-table").count() == 0
                page.locator(".cell-time-filter summary").click()
                assert page.locator(".cell-time-quick-list button[data-time-range]").count() == 10
                page.get_by_role("button", name="Last 24 hours", exact=True).click()
                page.wait_for_load_state("networkidle")
                assert "time_range=24h" in page.url
                assert page.locator("#cell-time-value").inner_text() == "Last 24 hours"
                assert not errors
            finally:
                browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_cell_time_picker_layout_and_custom_navigation(app, tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with playwright.sync_playwright() as driver:
            browser = driver.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/cells")
                page.locator(".cell-time-filter summary").click()
                panel = page.locator(".cell-time-panel")
                assert panel.is_visible()
                assert panel.bounding_box()["width"] == 548
                box = panel.bounding_box()
                assert box["x"] >= 0 and box["x"] + box["width"] <= 1440
                page.set_viewport_size({"width": 768, "height": 1000})
                box = panel.bounding_box()
                assert box["x"] >= 0 and box["x"] + box["width"] <= 768
                page.set_viewport_size({"width": 1440, "height": 1000})

                assert page.locator("#cell-time-from").input_value() == ""
                assert page.locator("#cell-time-to").input_value() == ""
                page.get_by_role("button", name="Choose From date", exact=True).click()
                assert page.locator(".cell-calendar-in-range").count() == 0
                assert page.locator('.cell-calendar-days button[aria-pressed="true"]').count() == 0
                page.get_by_role("button", name="Close calendar", exact=True).click()

                page.screenshot(path=str(tmp_path / "cell-time-picker.png"))
                assert page.locator(".lucide-globe-clock").count() == 1
                assert page.locator(".lucide-files").count() == 1
                assert page.locator(".lucide-clipboard-list").count() == 1
                page.locator("#cell-time-from").fill("2026-11-26 07:00:00")
                page.locator("#cell-time-to").fill("2026-11-28 09:00:00")
                page.get_by_role("button", name="Choose From date", exact=True).click()
                calendar = page.get_by_role("dialog", name="Select a time range")
                assert calendar.is_visible()
                assert (
                    calendar.locator(".cell-calendar-month strong").inner_text() == "November 2026"
                )
                assert calendar.locator(".cell-calendar-in-range").count() == 3
                page.screenshot(path=str(tmp_path / "cell-range-calendar.png"))
                page.get_by_role("button", name="Previous month", exact=True).click()
                assert (
                    calendar.locator(".cell-calendar-month strong").inner_text() == "October 2026"
                )
                page.get_by_role("button", name="Next month", exact=True).click()
                calendar.locator('[data-date="2026-11-25"]').click()
                assert page.locator("#cell-time-from").input_value() == "2026-11-25 00:00:00"
                assert page.locator("#cell-time-to").input_value() == "2026-11-25 23:59:59"
                assert calendar.is_visible()
                page.keyboard.press("ArrowRight")
                page.keyboard.press("ArrowRight")
                assert calendar.locator('[data-date="2026-11-27"]').evaluate(
                    "e => e === document.activeElement"
                )
                page.keyboard.press("Enter")
                assert page.locator("#cell-time-to").input_value() == "2026-11-27 23:59:59"
                assert calendar.is_visible()
                assert calendar.locator(".cell-calendar-in-range").count() == 3
                assert (
                    calendar.locator('[aria-pressed="true"]').evaluate(
                        "e => getComputedStyle(e).boxShadow"
                    )
                    == "none"
                )
                page.get_by_role("button", name="Close calendar", exact=True).click()
                page.get_by_role("button", name="Choose From date", exact=True).click()
                assert calendar.locator(".cell-calendar-in-range").count() == 3
                calendar.locator('[data-date="2026-11-28"]').click()
                assert calendar.is_visible()
                calendar.locator('[data-date="2026-11-24"]').click()
                assert page.locator("#cell-time-from").input_value() == "2026-11-24 00:00:00"
                assert page.locator("#cell-time-to").input_value() == "2026-11-28 23:59:59"
                page.get_by_role("button", name="Choose From date", exact=True).click()
                assert calendar.locator(".cell-calendar-in-range").count() == 5
                page.get_by_role("button", name="Close calendar", exact=True).click()

                page.get_by_role("searchbox", name="Search quick ranges").fill("2 days")
                assert page.get_by_role("button", name="Last 2 days", exact=True).is_visible()
                assert not page.get_by_role(
                    "button", name="Last 5 minutes", exact=True
                ).is_visible()
                page.locator("#cell-time-from").fill("2026-11-25")
                page.locator("#cell-time-to").click()
                assert page.locator("#cell-time-from").input_value() == "2026-11-25 00:00:00"
                assert page.locator("#cell-time-to").input_value() == "2026-11-25 23:59:59"
                page.locator("#cell-time-to").fill("2026-11-27")
                page.locator("#cell-time-from").click()
                assert page.locator("#cell-time-to").input_value() == "2026-11-27 23:59:59"
                page.locator("#cell-time-from").fill("2026-02-30 00:00:00")
                page.locator("#cell-time-to").fill("2026-03-01 23:59:59")
                page.get_by_role("button", name="Apply time range", exact=True).click()
                assert page.locator(".cell-time-error").is_visible()
                assert "time_range=custom" not in page.url
                page.locator("#cell-time-from").fill("now")
                page.locator("#cell-time-to").fill("now-1h")
                page.get_by_role("button", name="Apply time range", exact=True).click()
                assert page.locator(".cell-time-error").is_visible()
                page.locator("#cell-time-from").fill("2026-11-26 07:00:00")
                page.locator("#cell-time-to").fill("2026-11-26 09:00:00")
                page.get_by_role("button", name="Apply time range", exact=True).click()
                page.wait_for_url("**time_range=custom**")
                assert "from=2026-11-26" in page.url
                page.locator(".cell-kpi").first.click()
                page.wait_for_url("**/cells/drilldown?**")
                assert "time_range=custom" in page.url
                page.set_viewport_size({"width": 390, "height": 844})
                page.locator(".cell-time-filter summary").click()
                box = panel.bounding_box()
                assert box["x"] >= 0 and box["x"] + box["width"] <= 390
                page.keyboard.press("Escape")
                assert not panel.is_visible()
                assert not errors
            finally:
                browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_cell_multiselect_filters_cascade_and_apply(app):
    playwright = pytest.importorskip("playwright.sync_api")
    rows = [
        dict(
            vendor="Huawei",
            cell_name=f"H_CELL_{i:03d}",
            site_code="0001" if i < 2 else "0002",
            invalid=[],
            **{k.key: 90 if k.key == "prb" else 1 for k in KPIS},
        )
        for i in range(205)
    ]
    rows.append(dict(rows[0], vendor="Nokia", cell_name="N_CELL", site_code="0003"))
    save_snapshot("2026-12-08 08:00:00", rows)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with playwright.sync_playwright() as driver:
            browser = driver.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/cells")
                vendor = page.locator('[data-cell-select="vendor"]')
                site = page.locator('[data-cell-select="site"]')
                cells = page.locator('[data-cell-select="cell"]')
                cells.locator("summary").click()
                page.wait_for_function(
                    "document.querySelector('[data-cell-select=cell] .cell-options-message').textContent.includes('100 of')"
                )
                assert cells.locator("input[data-option]").count() == 100
                cells.locator(".cell-options-more").click()
                page.wait_for_function(
                    "document.querySelectorAll('[data-cell-select=cell] input[data-option]').length === 200"
                )
                assert cells.locator("input[data-option]").count() == 200
                vendor.locator("summary").click()
                vendor.get_by_label("Huawei", exact=True).check()
                vendor.get_by_label("Nokia", exact=True).check()
                assert page.locator("#cell-vendor-value").inner_text() == "Selected (2)"
                site.locator("summary").click()
                site.get_by_role("searchbox", name="Search site code").fill("0001")
                site.get_by_label("0001", exact=True).check()
                cells.locator("summary").click()
                cells.get_by_label("H_CELL_000", exact=True).check()
                assert cells.locator("input[data-option]").count() == 2
                cells.get_by_role("button", name="Done", exact=True).click()
                page.get_by_role("button", name="Apply filters", exact=True).click()
                page.wait_for_url("**cell=H_CELL_000**")
                assert page.locator(".cell-count strong").first.inner_text() == "1"
                page.locator(".cell-kpi").first.click()
                page.wait_for_url("**/cells/drilldown?**")
                assert page.locator(".cell-table tbody tr").count() == 1
                assert "H_CELL_000" in page.locator(".cell-table tbody").inner_text()
                vendor.locator("summary").click()
                vendor.locator("[data-select-clear]").click()
                assert page.locator("#cell-site-value").inner_text() == "All sites"
                assert page.locator("#cell-cell-value").inner_text() == "All cells"
                assert not page.locator("input[type=hidden][name=site]").count()
                # Stalled bodies and malformed pagination must recover without reloading.
                page.evaluate("""() => {
                    const originalFetch = window.fetch.bind(window);
                    const originalTimer = window.setTimeout.bind(window);
                    window.setTimeout = (callback, delay, ...args) => originalTimer(callback, delay === 10000 ? 1000 : delay, ...args);
                    window.fetch = (url, options) => {
                        const query = new URL(url, location.href).searchParams;
                        if (query.get('search') === 'stallbody') return Promise.resolve({ok: true, json: () => new Promise(() => {})});
                        if (query.get('search') === 'malformed') return Promise.resolve({ok: true, json: async () => ({values: ['Bogus'], total: 2, next_offset: 0, revision: 'bad'})});
                        return originalFetch(url, options);
                    };
                }""")
                site.locator("summary").click()
                site.get_by_role("searchbox", name="Search site code").fill("stallbody")
                site.get_by_role("button", name="Retry", exact=True).wait_for(state="visible")
                site.get_by_role("searchbox", name="Search site code").fill("malformed")
                page.wait_for_timeout(250)
                site.get_by_role("button", name="Retry", exact=True).wait_for(state="visible")
                assert not site.get_by_label("Bogus", exact=True).count()
                site.get_by_role("searchbox", name="Search site code").fill("0001")
                site.get_by_label("0001", exact=True).check()
                assert page.locator("#cell-site-value").inner_text() == "0001"
                assert not errors
            finally:
                browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)


@pytest.mark.parametrize("scenario", ["future_month", "quick_search_enter", "recent_history"])
def test_cell_picker_edge_flows(app, scenario):
    playwright = pytest.importorskip("playwright.sync_api")
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with playwright.sync_playwright() as driver:
            browser = driver.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                if scenario == "recent_history":
                    page.add_init_script(
                        "localStorage.setItem('noc.cell.time-ranges', JSON.stringify([['2026-12-03 00:00:00', '2026-12-08 23:59:59']]))"
                    )
                page.goto(f"http://127.0.0.1:{server.server_port}/cells")
                page.locator(".cell-time-filter summary").click()
                if scenario == "future_month":
                    page.get_by_role("button", name="Choose From date", exact=True).click()
                    page.get_by_role("button", name="Next month", exact=True).click()
                    page.get_by_role("button", name="Next month", exact=True).click()
                    assert page.get_by_role("dialog", name="Select a time range").is_visible()
                    page.get_by_role("button", name="Previous month", exact=True).click()
                    assert not errors
                elif scenario == "quick_search_enter":
                    search = page.get_by_role("searchbox", name="Search quick ranges")
                    search.fill("24 hours")
                    initial_url = page.url
                    search.press("Enter")
                    page.wait_for_timeout(300)
                    assert page.url == initial_url
                    assert page.locator(".cell-time-panel").is_visible()
                else:
                    assert page.locator("[data-recent-ranges] button").count() == 1
                    assert (
                        page.locator(".cell-time-recent > p").inner_text() == "Recently used ranges"
                    )
                assert not errors
            finally:
                browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=5)
