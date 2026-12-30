"""Never keep offering an old update after release verification stops working."""
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def test_only_verified_release_is_offered(panel):
    page, calls = panel
    info = {"current": "1.8.31", "available": True, "latest": "1.8.43", "checked_at": 1234}

    def respond(route):
        if info:
            route.fulfill(json=info)
        else:
            route.fulfill(status=503, json={"error": "offline"})

    page.route(BASE + "/api/update*", respond)
    dashboard(page)
    page.click("#panel-menu > summary")
    page.click('a[href="#settings"]')
    page.click("#settings-update > summary")
    install = page.locator("#install-update")
    banner = page.locator("#update-banner")
    pw.expect(install).to_be_visible()
    for lang in LABELS:
        page.click("#panel-menu > summary")
        page.select_option("#language-select", lang)
        page.click("#panel-menu > summary")
        pw.expect(page.locator("#update-details")).to_contain_text("1.8.43")
        fits(page)

    def verify():
        with page.expect_response(BASE + "/api/update?refresh=1"):
            page.click("#check-update")
        pw.expect(page.locator("#check-update")).to_be_enabled()

    info.update(latest=None, available=False)
    verify()
    pw.expect(install).to_be_hidden()
    pw.expect(banner).to_be_hidden()
    info.update(latest="1.8.43", available=True)
    verify()
    pw.expect(install).to_be_visible()
    info.clear()
    verify()
    pw.expect(banner).to_be_hidden()
    pw.expect(install).to_be_hidden()
    assert not any(path == "/api/update" and method == "POST" for path, method, _ in calls)


def test_interrupted_install_never_appears_current_or_retries_automatically(panel):
    page, calls = panel
    info = dict(current="1.8.95", latest="1.8.95", available=True, checked_at=123,
                status={"phase": "interrupted", "stage": "installing"})
    requests = []

    def respond(route):
        requests.append(route.request.method)
        route.fulfill(json=info)

    page.route(BASE + "/api/update", respond)
    page.route(BASE + "/api/update?refresh=1", respond)
    dashboard(page)
    page.click("#panel-menu > summary")
    page.click('a[href="#settings"]')
    page.click("#settings-update > summary")
    button = page.locator("#install-update")
    pw.expect(button).to_be_visible()
    labels = set()
    for language in LABELS:
        page.click("#panel-menu > summary")
        page.select_option("#language-select", language)
        page.click("#panel-menu > summary")
        page.click("#check-update")
        warning = page.evaluate("t('updateInterrupted')")
        pw.expect(page.locator("#toast")).to_have_text(warning)
        pw.expect(page.locator("#update-details")).to_contain_text(warning)
        pw.expect(button).to_have_text(page.evaluate("t('retryUpdate')"))
        labels.add(button.inner_text())
        fits(page)
    assert len(labels) == len(LABELS)
    info.update(latest=None, available=False)
    page.click("#check-update")
    pw.expect(button).to_be_hidden()
    pw.expect(page.locator("#update-banner")).to_be_hidden()
    pw.expect(page.locator("#update-details")).to_contain_text(warning)
    info.update(latest="1.8.95", status={"phase": "current"})
    page.click("#check-update")
    pw.expect(page.locator("#update-details")).to_have_text(page.evaluate("fill('upToDate', {version:'1.8.95'})"))
    assert requests and set(requests) == {"GET"}


def test_restore_capacity_message_is_distinct_from_a_rollback(panel):
    page, _ = panel
    dashboard(page)
    page.route(BASE + "/api/maintenance", lambda r: r.fulfill(json={
        "restore_status": {"id": "sample", "phase": "failed", "error_code": "restore_capacity"}
    }))
    page.click("#panel-menu > summary")
    page.click('a[href="#settings"]')
    page.click("#telegram-backups > summary")
    page.evaluate("pollBackupJob('restore', 'sample')")
    status = page.locator("#restore-status")
    pw.expect(status).to_have_text(page.evaluate("t('restoreCapacity')"))
    pw.expect(status).to_have_attribute("data-tone", "bad")
    assert status.inner_text() not in ("restoreCapacity", page.evaluate("t('restoreRolledBack')"))
    fits(page)
