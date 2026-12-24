"""Offline checks for Settings after retiring the private DNS tunnel UI."""
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def open_settings(page):
    dashboard(page)
    page.click("#panel-menu > summary")
    page.click('a[href="#settings"]')
    page.click("#settings-network > summary")
    page.wait_for_selector("#adguard-preset")


def test_only_public_dns_controls_remain_in_settings(panel):
    page, calls = panel
    open_settings(page)
    assert not page.locator('#adguard-home, #dns-initialize, [id^="yt-"], a[href="#youtube"]').count()
    assert page.evaluate("typeof ytPanel === 'undefined'")
    assert page.evaluate("Object.values(words).every(lang => !Object.hasOwn(lang, 'ytTitle'))")
    for language in LABELS:
        page.click("#panel-menu > summary")
        page.select_option("#language-select", language)
        page.click("#theme-toggle")
        page.click("#panel-menu > summary")
        assert page.inner_text("#view-title") == page.evaluate("t('settings')")
        assert "AdGuard" in page.inner_text("#adguard-preset")
        assert "AdGuard" in page.inner_text('[data-i18n="aghPublicHint"]')
        assert "AdGuard Home" not in page.inner_text("#settings")
        assert "YouTube" not in page.inner_text("#settings")
        for selector in ("#save-dns", "#default-dns", "#dns-presets", "#dns-test", "#repair-whatsapp-dns",
                         "#settings-sub > summary", "#telegram-backups > summary"):
            assert page.is_visible(selector)
        smart = page.locator('summary:has([data-i18n="smartDnsTitle"])')
        smart.click()
        assert page.is_visible("#save-smart-dns") and page.is_visible("#disable-smart-dns")
        fits(page)
        smart.click()
        page.click("#adguard-preset")
        assert page.input_value("#dns-input").splitlines() == ["94.140.14.14", "94.140.15.15"]
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        fits(page)
    page.click("#settings-sub > summary")
    assert page.is_visible("#save-profile-settings")
    page.click("#panel-menu > summary")
    page.click('a[href="#customers"]')
    assert page.is_visible("#refresh-customers")
    assert not any(path.startswith(("/api/youtube", "/api/dns")) for path, _, _ in calls)


def test_adguard_preset_can_be_tested_edited_and_explicitly_saved(panel):
    page, calls = panel
    values = ["94.140.14.14", "94.140.15.15"]
    tested = []

    def dns_test(route):
        tested.append(route.request.post_data_json)
        route.fulfill(json={"results": [{"address": address, "ok": True} for address in values]})

    page.route(BASE + "/api/dns/test", dns_test)
    open_settings(page)
    page.fill("#dns-input", "192.0.2.1")
    page.click("#adguard-preset")
    assert page.input_value("#dns-input").splitlines() == values
    page.click("#dns-test")
    pw.expect(page.locator("#dns-test-result")).to_contain_text(values[1])
    assert tested == [{"dns": values}]
    page.click("#adguard-preset")
    assert not page.is_visible("#dns-test-result")
    assert not any(path.startswith("/api/dns") for path, _, _ in calls)
    page.click("#dns-presets")
    assert page.input_value("#dns-input").splitlines() == values + ["8.8.4.4", "9.9.9.9"]
    page.fill("#dns-input", values[0] + "\n2001:db8::53")
    with page.expect_response(BASE + "/api/dns"):
        page.click("#save-dns")
    assert [item for item in calls if item[0].startswith("/api/dns")] == [
        ("/api/dns", "POST", {"dns": [values[0], "2001:db8::53"]})
    ]
    assert not any(path.startswith("/api/youtube") for path, _, _ in calls)
    fits(page)
