"""Edit terms on the actual mobile sheet and desktop expiry dialog."""
import time

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def open_term(page, expiry, status="active"):
    page.evaluate("""([expires_at, status]) => {
        Object.assign(cachedState.users.find(u => u.username === "member00"), {expires_at, status});
        renderUsers(cachedState.users);
    }""", [expiry, status])
    row = page.locator("details[data-user=member00]")
    if not row.get_attribute("open") == "":
        row.locator("summary").click()
    row.locator("[data-action=expiry]").click()
    return page.locator("#expiry-dialog")


def test_extend_keeps_original_customer_and_expiry_and_shows_local_preview(panel):
    page, _ = panel
    dashboard(page)
    expiry = int(time.time()) + 240000
    token = page.evaluate("cachedState.users.find(u => u.username === 'member00').profile_token")
    for lang in LABELS:
        page.click("#panel-menu > summary")
        page.select_option("#language-select", lang)
        page.click("#panel-menu > summary")
        dialog = open_term(page, expiry)
        assert page.input_value("#expiry-mode") == "extend"
        page.fill("#expiry-days", "17")
        preview = page.evaluate("ts => dateText(ts, {dateStyle:'medium',timeStyle:'short'})", expiry + 17 * 86400)
        pw.expect(page.locator("#expiry-preview")).to_have_text(preview)
        pw.expect(page.locator("#expiry-hint")).to_have_text(page.evaluate("t('extendActiveHint')"))
        assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth")
        fits(page)
        if lang != "en":
            page.click("#cancel-expiry")
            pw.expect(dialog).to_be_hidden()
    edits = []

    def reject(route):
        edits.append(route.request.post_data_json)
        route.fulfill(status=409, json={"code": "expiry_changed"})

    page.route(BASE + "/api/users/member00/extend", reject)
    page.evaluate("""() => {
        Object.assign(cachedState.users.find(u => u.username === "member00"),
            {expires_at: 3000000000, profile_token: 'Q'.repeat(43)});
        renderUsers(cachedState.users);
        document.getElementById('expiry-form').requestSubmit();
        document.getElementById('expiry-form').requestSubmit();
    }""")
    pw.expect(page.locator("#expiry-error")).to_have_text(page.evaluate("t('expiryChanged')"))
    assert edits == [{"renew_from": expiry, "add_days": 17, "expected_profile": token}]


def test_elapsed_paused_and_unlimited_terms_and_manual_replacement(panel):
    page, _ = panel
    dashboard(page)
    dialog = open_term(page, int(time.time()) - 100, "expired")
    pw.expect(page.locator("#expiry-hint")).to_have_text(page.evaluate("t('extendExpiredHint')"))
    page.click("#cancel-expiry")
    pw.expect(dialog).to_be_hidden()
    dialog = open_term(page, int(time.time()) + 80000, "disabled")
    pw.expect(page.locator("#expiry-hint")).to_contain_text(page.evaluate("t('disabledExpiryHint')"))
    page.select_option("#expiry-mode", "days")
    pw.expect(page.locator("#expiry-hint")).to_contain_text(page.evaluate("t('replaceDaysHint')"))
    page.fill("#expiry-days", "9999")
    page.select_option("#expiry-mode", "date")
    assert page.is_visible("#expiry-date")
    assert page.locator("#expiry-form").evaluate("el => el.checkValidity()")
    page.click("#cancel-expiry")
    pw.expect(dialog).to_be_hidden()
    dialog = open_term(page, None)
    assert page.input_value("#expiry-mode") == "unlimited"
    assert page.locator('#expiry-mode option[value=extend]').evaluate("option => option.disabled")
    pw.expect(page.locator("#expiry-hint")).to_have_text(page.evaluate("t('unlimitedDaysHint')"))
    page.select_option("#expiry-mode", "days")
    page.fill("#expiry-days", "23")
    with page.expect_response(BASE + "/api/users/member00/expiry") as response:
        page.click('#expiry-form [type="submit"]')
    assert response.value.request.post_data_json == {"days": 23, "expected_profile": "0"*43, "expected_expiry": None}
    pw.expect(dialog).to_be_hidden()
