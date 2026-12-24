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
