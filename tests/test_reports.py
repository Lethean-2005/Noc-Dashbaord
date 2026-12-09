import pytest


@pytest.mark.parametrize("path", ["/reports", "/reports/", "/reports/?old=bookmark"])
def test_retired_custom_dashboard_redirects(client, path):
    response = client.get(path)
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    assert client.get(path, follow_redirects=True).status_code == 200


def test_custom_dashboard_removed_from_navigation(client):
    response = client.get("/")
    assert b"Custom Dashboard" not in response.data
    assert b'data-page-choice="/reports/"' not in response.data
    assert b"Overall Dashboard" in response.data
    assert b"Cell Performance" in response.data


def test_retired_page_picker_and_flags_removed(client):
    from app.config import get_feature_flags

    response = client.get("/")
    assert b"cardLayoutPageDropdown" not in response.data
    assert b"cardLayoutPageBtn" not in response.data
    assert b"cardLayoutOptCustom" in response.data  # Overall arrangement remains.
    flags = get_feature_flags()
    assert "FEATURE_INCIDENT_SITEDOWN" not in flags
    assert "FEATURE_IT_NODE" not in flags
    assert "FEATURE_VVIP_SITE" in flags


def test_overall_card_arrangement_still_saves(client):
    import re
    from pathlib import Path

    playwright = pytest.importorskip("playwright.sync_api")
    html = client.get("/").get_data(as_text=True)
    html = re.sub(r"<script\b[^>]*>.*?</script>", "", html, flags=re.S)
    html = re.sub(r"<link\b[^>]*>", "", html)
    root = Path(__file__).resolve().parents[1]
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.route("http://layout.test/**", lambda route: route.fulfill(
                status=200, content_type="text/html", body=html,
            ))
            page.goto("http://layout.test/")
            page.add_style_tag(path=str(root / "app/static/css/components/card_layout.css"))
            page.add_script_tag(path=str(root / "app/static/js/card-layout.js"))
            page.evaluate("window.openCardLayoutModal()")
            assert page.locator("#cardLayoutOverlay").is_visible()
            page.locator("#cardLayoutOptCustom").click()
            page.locator("#cardLayoutSave").click()
            page.locator("#cardArrangeOverlay").wait_for(state="visible")
            count = page.locator(".dashboard-grid > .card").count()
            assert count > 0
            assert page.locator("#cardArrangeGrid > .card-arrange-item").count() == count
            page.locator(".card-arrange-hide-toggle").first.click()
            page.locator("#cardArrangeSave").click()
            assert page.locator(".dashboard-grid > .card-hidden-by-user").count() == 1
            page.evaluate("window.openCardLayoutModal()")
            assert "is-selected" in page.locator("#cardLayoutOptCustom").get_attribute("class")
        finally:
            browser.close()
