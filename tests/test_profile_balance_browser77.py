"""Check the dedicated opt-in on a phone and a desktop with synthetic panel responses."""
from test_ui_browser import LABELS, browser, dashboard, fits, panel, pw


def test_balance_switch_confirms_separately_from_general_routing(panel):
    page, calls = panel
    changes = []
    data = {'active': 'local', 'standby': '', 'nodes': [], 'profile_balance': False}

    def change(route):
        changes.append(route.request.post_data_json)
        data['profile_balance'] = changes[-1]['enabled']
        route.fulfill(json={'enabled': data['profile_balance'], 'ok': True})

    page.route('**/api/nodes', lambda r: r.fulfill(json=data))
    page.route('**/api/nodes/profile-balance', change)
    dashboard(page)
    page.evaluate("showView('nodes')")
    switch = page.locator('#profile-balance')
    pw.expect(switch).to_be_enabled()
    pw.expect(switch).not_to_be_checked()
    for lang in LABELS:
        page.evaluate("code=>{language=code;applyLanguage()}", lang)
        fits(page)
        switch.click()
        pw.expect(page.locator('#action-dialog')).to_be_visible()
        assert page.inner_text('#action-message').strip()
        page.click('#cancel-action')
        pw.expect(page.locator('#action-dialog')).to_be_hidden()
        pw.expect(switch).not_to_be_checked()
    assert not changes
    for enabled in (True, False):
        switch.click()
        page.click('#submit-action')
        pw.expect(page.locator('#action-dialog')).to_be_hidden()
        pw.expect(switch).to_be_checked(checked=enabled)
        pw.expect(switch).to_be_enabled()
    assert changes == [{'enabled': True}, {'enabled': False}]
    assert not any(path in ('/api/nodes/routing', '/api/nodes/failover') for path, _, _ in calls)
