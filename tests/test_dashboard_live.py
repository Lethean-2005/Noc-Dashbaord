"""Live badge polling is cache-only, current, and preserves browser state."""

import re
from urllib.parse import urlsplit

import pytest

from app.repositories.alarm.alarm_cache_repository import AlarmCacheRepository
from app.services.alarm.alarm_sync_service import AlarmSyncService


def seed_crc(count):
    rows = [
        AlarmSyncService._normalize(
            {
                "ID": f"CRC-{index}",
                "AlarmName": "TCT_CRC",
                "alarm_type": "crc",
                "IPAddress": f"192.0.2.{index + 1}",
            },
            "alarm_type",
        )
        for index in range(count)
    ]
    AlarmCacheRepository().replace_all("tct_alarm_cache", rows)


def crc_value(response):
    match = re.search(r'data-badge-key="tct_crc"[^>]*>\s*(\d+)', response.get_data(as_text=True))
    assert match
    return int(match.group(1))


def test_live_badges_see_cache_changes_without_ttl_delay(app, client, monkeypatch):
    from app.routes import dashboard

    monkeypatch.setattr(
        dashboard, "_graph_cards_context", lambda **_: pytest.fail("Computed graphs")
    )
    monkeypatch.setattr(
        dashboard, "_performance_cards_context", lambda: pytest.fail("Computed history")
    )
    seed_crc(1)
    first = client.get("/dashboard/live-badges")
    assert first.status_code == 200
    assert first.headers["Cache-Control"] == "no-store"
    assert crc_value(first) == 1
    assert b"graph-row" not in first.data
    seed_crc(2)
    assert crc_value(client.get("/dashboard/live-badges")) == 2
    seed_crc(0)
    assert crc_value(client.get("/dashboard/live-badges")) == 0


def test_live_badge_browser_updates_and_preserves_inputs(app):
    playwright = pytest.importorskip("playwright.sync_api")
    app.config["DASHBOARD_LIVE_INTERVAL_SECONDS"] = 5
    seed_crc(1)
    client = app.test_client()
    calls = []
    statuses = []
    fail = [False]
    with playwright.sync_playwright() as engine:
        try:
            browser = engine.chromium.launch(channel="msedge", headless=True)
        except playwright.Error:
            pytest.skip("Microsoft Edge is unavailable")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def respond(route):
            parsed = urlsplit(route.request.url)
            if parsed.hostname != "dashboard.test":
                route.abort()
                return
            if parsed.path == "/dashboard/live-badges":
                calls.append(parsed.path)
                if fail[0]:
                    route.fulfill(status=503, body="Unavailable")
                    return
            conditional = route.request.header_value("if-none-match")
            response = client.get(
                parsed.path + (("?" + parsed.query) if parsed.query else ""),
                headers={"If-None-Match": conditional} if conditional else {},
            )
            if parsed.path == "/dashboard/live-badges":
                statuses.append(response.status_code)
            headers = dict(response.headers)
            headers.pop("Content-Length", None)
            route.fulfill(status=response.status_code, headers=headers, body=response.data)

        page.route("**/*", respond)
        try:
            page.clock.install()
            page.goto("http://dashboard.test/", wait_until="networkidle")
            badge = page.locator('[data-badge-key="tct_crc"]')
            playwright.expect(badge).to_have_text("1")
            page.evaluate("""() => {
                window.originalLiveBadge = document.querySelector('[data-badge-key="tct_crc"]');
                const input = document.createElement('input');
                input.id = 'live-test-input'; input.value = 'keep my draft';
                document.querySelector('.dashboard-grid').append(input); input.focus();
            }""")
            seed_crc(2)
            page.clock.fast_forward(5500)
            playwright.expect(badge).to_have_text("2")
            assert page.evaluate(
                "window.originalLiveBadge === document.querySelector('[data-badge-key=\"tct_crc\"]')"
            )
            assert page.locator("#live-test-input").input_value() == "keep my draft"
            assert page.locator("#live-test-input").evaluate("e => e === document.activeElement")
            assert "badge-alert" in badge.get_attribute("class")
            with page.expect_response(lambda response: response.url.endswith("/dashboard/live-badges")
                                      and response.status == 304):
                page.clock.fast_forward(5500)
            playwright.expect(page.locator("[data-live-badges-url]")).to_have_attribute(
                "data-live-state", "current"
            )
            assert 304 in statuses
            assert badge.inner_text() == "2"
            assert page.locator("#live-test-input").input_value() == "keep my draft"
            fail[0] = True
            page.clock.fast_forward(5500)
            playwright.expect(page.locator("[data-live-badges-url]")).to_have_attribute(
                "data-live-state", "retrying"
            )
            assert badge.inner_text() == "2"
            fail[0] = False
            seed_crc(0)
            page.clock.fast_forward(5500)
            playwright.expect(badge).to_have_text("0")
            assert "badge-alert" not in badge.get_attribute("class")
            assert len(calls) >= 3 and not errors
        finally:
            browser.close()


def test_unchanged_badges_return_no_body_but_changed_counts_are_immediate(client):
    seed_crc(1)
    first = client.get("/dashboard/live-badges")
    validator = first.headers["ETag"]
    unchanged = client.get("/dashboard/live-badges", headers={"If-None-Match": validator})
    assert unchanged.status_code == 304 and unchanged.data == b""
    assert unchanged.headers["Cache-Control"] == "no-store"
    seed_crc(2)
    changed = client.get("/dashboard/live-badges", headers={"If-None-Match": validator})
    assert changed.status_code == 200 and crc_value(changed) == 2
    assert changed.headers["ETag"] != validator


def test_conditional_badges_work_with_compression_validator(client):
    seed_crc(1)
    first = client.get("/dashboard/live-badges", headers={"Accept-Encoding": "gzip"})
    assert first.status_code == 200
    assert first.headers.get("Content-Encoding") == "gzip"
    response = client.get("/dashboard/live-badges", headers={
        "Accept-Encoding": "gzip", "If-None-Match": first.headers["ETag"],
    })
    assert response.status_code == 304 and response.data == b""


def test_unrelated_validator_does_not_suppress_current_counts(client):
    seed_crc(1)
    response = client.get("/dashboard/live-badges", headers={"If-None-Match": 'W/"unrelated:gzip"'})
    assert response.status_code == 200 and crc_value(response) == 1
