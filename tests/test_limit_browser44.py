"""Offline DOM checks for server labels and explicit limit reduction choices."""
import time

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


URL = BASE + "/api/users/member00/limit"
CHANGE = {"expected_profile": "0" * 43, "max_same_clients": 1, "expected_limit": 10}


def inventory():
    now = int(time.time())
    return {
        "required": 2, "revision": "b" * 64, "expires_at": now + 90,
        "sessions": [
            {"id": "1" * 64, "kind": "local", "host": "vpn.example.test", "model": "Pixel",
             "platform": "Android", "agent": "OpenConnect", "connected_at": now - 60, "transport": "dtls"},
            {"id": "2" * 64, "kind": "node", "server": "Berlin", "host": "remote.example.test",
             "platform": "iOS", "model": "Pixel", "connected_at": now - 360, "transport": "tls"},
            {"id": "3" * 64, "kind": "tunnel", "host": "entry.example.test", "agent": "AnyConnect"},
        ]
    }


def open_reduction(page, model, applied):
    def preview(route):
        assert route.request.method == "POST"
        assert route.request.post_data_json == CHANGE
        route.fulfill(json=model)

    def commit(route):
        applied.append(route.request.post_data_json)
        route.fulfill(json={"max_same_clients": 1, "disconnected": 1, "queued": 1, "unavailable": 0})

    page.route(URL + "/preview", preview)
    page.route(URL + "/apply", commit)
    dashboard(page)
    row = page.locator("details[data-user=member00]")
    row.locator("summary").click()
    row.locator("[data-menu-toggle]").click()
    row.locator("[data-action=limit]").click()
    page.fill("#action-input", "1")
    pw.expect(page.locator("#submit-action")).to_have_text(page.evaluate("t('limitReview')"))
    with page.expect_response(URL + "/preview"):
        page.click("#submit-action")


def test_choose_exact_sessions_and_report_queued_requests(panel):
    page, calls = panel
    applied, model = [], inventory()
    open_reduction(page, model, applied)
    save = page.locator("#limit-save")
    choices = page.locator("#limit-sessions input")
    pw.expect(choices).to_have_count(3)
    assert not applied and not page.locator("#limit-sessions input:checked").count()
    for lang in LABELS:
        page.evaluate("lang => {language = lang; applyLanguage(); return previewLimit()}", lang)
        fits(page)
        assert page.locator("#limit-dialog").evaluate("el => el.scrollWidth <= el.clientWidth")
        assert "remote.example.test" in page.inner_text("#limit-sessions")
        assert "entry.example.test" in page.inner_text("#limit-sessions")
        assert page.evaluate("t('presenceLocal')") in page.inner_text("#limit-sessions")
    choices.nth(1).check()
    pw.expect(save).to_be_disabled()
    choices.nth(0).check()
    pw.expect(choices.nth(2)).to_be_disabled()
    pw.expect(save).to_be_enabled()
    choices.nth(1).uncheck()
    choices.nth(2).check()
    assert model["revision"] not in page.content()
    with page.expect_response(URL + "/apply"):
        save.click()
    pw.expect(page.locator("#limit-dialog")).not_to_be_visible()
    pw.expect(page.locator("#toast")).to_contain_text(page.evaluate("t('limitQueued')"))
    assert applied == [{**CHANGE, "revision": model["revision"], "disconnect": ["1" * 64, "3" * 64]}]
    assert not any(path.endswith("/limit") and method == "POST" for path, method, _ in calls)
    assert not page.locator("#limit-sessions input").count()


def test_stale_review_and_reused_account_cannot_disconnect(panel):
    page, _ = panel
    applied, model = [], inventory()
    open_reduction(page, model, applied)
    page.route(URL + "/apply", lambda route: route.fulfill(status=409, json={"code": "limit_changed"}))
    page.check("#limit-sessions input[value='0']")
    page.check("#limit-sessions input[value='1']")
    page.click("#limit-save")
    pw.expect(page.locator("#limit-error")).to_have_text(page.evaluate("t('limit_changed')"))
    pw.expect(page.locator("#limit-sessions input")).to_have_count(0)
    model["revision"] = "c" * 64
    model["sessions"].reverse()
    page.click("#limit-refresh")
    pw.expect(page.locator("#limit-sessions input")).to_have_count(3)
    assert not page.locator("#limit-sessions input:checked").count()
    page.check("#limit-sessions input[value='0']")
    page.check("#limit-sessions input[value='1']")
    page.evaluate("cachedState.users.find(u => u.username==='member00').profile_token='x'.repeat(43)")
    page.click("#limit-save")
    pw.expect(page.locator("#limit-error")).to_have_text(page.evaluate("t('deleteRefresh')"))
    assert not applied and not page.is_visible("#limit-refresh")
    page.click("#limit-cancel")


def test_expired_or_ambiguous_snapshot_then_no_disconnect(panel):
    page, _ = panel
    applied, model = [], inventory()
    model["expires_at"] -= 120
    open_reduction(page, model, applied)
    pw.expect(page.locator("#limit-error")).to_have_text(page.evaluate("t('limitExpired')"))
    model["expires_at"] += 120
    model["sessions"][2]["id"] = model["sessions"][0]["id"]
    page.click("#limit-refresh")
    pw.expect(page.locator("#limit-error")).to_have_text(page.evaluate("t('limit_unavailable')"))
    model.update(required=0, sessions=model["sessions"][:1])
    page.click("#limit-refresh")
    pw.expect(page.locator("#limit-save")).to_be_enabled()
    assert not page.locator("#limit-sessions input").count()
    assert not applied
    page.keyboard.press("Escape")
    pw.expect(page.locator("#limit-dialog")).not_to_be_visible()
    assert not applied


def test_devices_use_observed_server_not_setup_browser_or_history(panel):
    page, _ = panel
    now = int(time.time())
    row = {
        "sessions": 3,
        "devices": [
            {"server": {"kind": "node", "name": "Berlin", "host": "node.example.test"},
             "model": "Same", "transport": "TLS", "connected_at": now - 80},
            {"server": {"kind": "tunnel", "host": "gateway.example.test"}, "model": "Same"},
            {"server": {"kind": "unknown"}, "platform": "Android", "agent": "OpenConnect"},
        ],
        "device_history": [{"model": "Earlier", "last_seen": now, "server": {"kind": "node", "host": "old.example.test"}}]
    }
    page.route(BASE + "/api/telemetry", lambda route: route.fulfill(json={
        "available": True, "server_time": now, "users": {"member02": row},
    }))
    dashboard(page)
    customer = page.locator("details[data-user=member02]")
    customer.locator("summary").click()
    customer.locator("[data-action=clients]").click()
    endpoint = page.locator("#client-history-list .device-endpoint")
    pw.expect(endpoint).to_have_count(3)
    assert "node.example.test" in endpoint.nth(0).inner_text()
    assert "gateway.example.test" in endpoint.nth(1).inner_text()
    assert page.evaluate("t('presenceUnknown')") == endpoint.nth(2).inner_text()
    text = page.inner_text("#client-history-list")
    assert "Earlier" in text and "SM-S948B" in text and "old.example.test" not in text
    assert "SM-S948B" not in "".join(page.locator(".client-live").all_text_contents())
    row.update(sessions=0, devices=[], last_device={"model": "Old", "server": {"kind": "local"}})
    page.evaluate("refreshTelemetry()")
    pw.expect(endpoint).to_have_count(0)
    page.evaluate("cachedState.users.find(u => u.username==='member02').profile_token='x'.repeat(43)")
    page.evaluate("refreshTelemetry()")
    pw.expect(page.locator("#client-history-list")).to_have_text(page.evaluate("t('deleteRefresh')"))
