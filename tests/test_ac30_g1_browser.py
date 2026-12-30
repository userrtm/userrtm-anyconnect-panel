"""A lagging DOM must not select a replacement with the same username."""
from test_ui_browser import browser, dashboard, panel, pw


def test_delete_checks_the_visible_account_before_confirmation(panel):
    page, calls = panel
    dashboard(page)
    row = page.locator("details[data-user=member00]")
    row.locator("summary").click()
    row.locator("[data-menu-toggle]").click()
    page.evaluate("""() => {
        cachedState.users = cachedState.users.map(u => u.username === "member00"
            ? {...u, profile_token: "Z".repeat(43)} : u);
    }""")
    row.locator("[data-action=delete]").click()
    assert not page.is_visible("#action-dialog")
    pw.expect(page.locator("#toast")).to_have_text(page.evaluate("t('deleteRefresh')"))
    assert not any(method == "DELETE" for _, method, _ in calls)


def test_admin_password_form_translates_policy_and_preserves_unicode(panel):
    from test_quality_browser37 import set_language

    page, _ = panel
    requests = []

    def submit(route):
        body = route.request.post_data_json
        requests.append((route.request.headers.get("x-csrf-token"), body))
        if body["new"] == "123":
            return route.fulfill(status=400, json={"code": "admin_password_policy", "error": "fallback"})
        return route.fulfill(json={"logout": True})

    page.route("**/api/admin/password", submit)
    page.set_default_navigation_timeout(15000)
    dashboard(page)
    page.click("#panel-menu > summary")
    page.click('a[href="#settings"]')
    page.click("#settings-advanced > summary")
    form = page.locator("#admin-password-form")
    current, new = form.locator("[name=current]"), form.locator("[name=new]")
    warnings = set()
    for language in ("tr", "tk", "ru", "en"):
        set_language(page, language)
        assert "15–256" in new.get_attribute("placeholder")
        current.fill("old")
        new.fill("123")
        form.locator("button").click()
        warning = page.evaluate("t('admin_password_policy')")
        pw.expect(page.locator("#toast.show.error")).to_have_text(warning)
        warnings.add(warning)
    assert len(warnings) == 4
    new.fill("ö🌲" * 128)
    form.locator("button").click()
    pw.expect(current).to_have_value("")
    pw.expect(new).to_have_value("")
    assert requests[-1] == ("mock", {"current": "old", "new": "ö🌲" * 128})
    page.wait_for_url("**/login")
