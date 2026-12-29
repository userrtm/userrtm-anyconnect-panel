"""Customer shortcuts in real compact and desktop layouts, using synthetic data."""
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw, show_customer_info


def start(page):
    page.add_init_script("localStorage.setItem('oc-customer-refresh','0')")
    dashboard(page)
    return page.locator('details[data-user="member00"]')


def test_toolbar_is_one_local_action_row_and_only_more_builds_details(panel):
    page, calls = panel
    row = start(page)
    page.set_viewport_size({"width": 360, "height": 800})
    page.evaluate("""() => {
        const original = customerInformation;
        window.built = 0;
        customerInformation = (...args) => { ++window.built; return original(...args); };
    }""")
    start_index = len(calls)
    row.locator("summary").click()
    actions = row.locator(".customer-action-icon")
    pw.expect(actions).to_have_text(["Link", "QR", "Cihaz", "Süre", "Diğer"])
    assert page.evaluate("window.built") == 0
    assert row.locator(".customer-information").count() == 0
    assert not [path for path, _, _ in calls[start_index:] if path.startswith('/api/users/')]
    assert row.locator(".customer-summary").evaluate("""summary => {
        const next = summary.nextElementSibling;
        return next.getBoundingClientRect().height <= 54 &&
            getComputedStyle(summary).backgroundColor === getComputedStyle(next).backgroundColor &&
            getComputedStyle(summary).boxShadow !== 'none';
    }""")
    for lang in LABELS:
        page.evaluate("lang=>{ language=lang; applyLanguage(); }", lang)
        for width in (320, 360, 430, 650):
            page.set_viewport_size({"width": width, "height": 800})
            assert actions.evaluate_all("""buttons => buttons.length === 5 && buttons.every(button => {
                const b = button.getBoundingClientRect();
                return b.top === buttons[0].getBoundingClientRect().top &&
                    b.width >= 44 && b.height >= 44 && button.scrollWidth <= button.clientWidth;
            })""")
            fits(page)
    show_customer_info(row)
    assert page.evaluate("window.built") == 1
    pw.expect(row.locator(".customer-note")).to_be_visible()
    pw.expect(row.locator(".customer-star")).to_be_visible()
    pw.expect(row.locator(".disconnect-toggle")).to_be_visible()
    row.locator('[data-action="close-info"]').click()
    pw.expect(row.locator("[data-menu-toggle]")).to_be_focused()
    assert row.locator(".customer-information").count() == 0
    show_customer_info(row)
    other = page.locator('details[data-user="member01"]')
    other.locator("summary").click()
    pw.expect(page.locator('.customer-detail[open]')).to_have_count(1)
    pw.expect(other.locator(".customer-action-icon")).to_have_count(5)
    assert not other.locator("[data-url]").count()
    for action in ("qr", "copy-setup"):
        pw.expect(other.locator(f'[data-action="{action}"]')).to_be_disabled()
    row.locator("summary").click()
    pw.expect(row.locator(".customer-information")).to_have_count(0)
    assert not [method for _, method, _ in calls[start_index:] if method != 'GET']


def test_rotation_keeps_open_account_and_one_renewal_action(panel):
    page, _ = panel
    row = start(page)
    page.evaluate("""() => {
        cachedState.users[0].expires_at = Math.floor(Date.now()/1000) + 3600;
        renderUsers(cachedState.users);
    }""")
    page.select_option("#customer-filter", "expiry7")
    row.locator("summary").press("Enter")
    for width in (1050, 360, 950):
        page.set_viewport_size({"width": width, "height": 800})
        renewal = row.locator("[data-action=renew-month]")
        if width <= 650:
            pw.expect(row.locator(".customer-facts")).to_be_hidden()
            row.locator("[data-menu-toggle]").click()
            pw.expect(row.locator("[data-action=inspect]")).to_be_visible()
        else:
            pw.expect(row.locator(".customer-facts")).to_be_visible()
            assert not row.locator("[data-action=inspect]").count()
        pw.expect(renewal).to_have_count(1)
        pw.expect(renewal).to_be_visible()
        pw.expect(row.locator("[data-action=copy-setup]")).to_have_attribute("data-url", BASE + "/setup/0")
        assert row.evaluate("row=>row.open")
        fits(page)
