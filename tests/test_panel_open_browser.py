"""Exercise the opening sequence with held responses, independent of CPU speed."""
from test_ui_browser import BASE, browser, panel, pw


def test_customer_list_precedes_telemetry_and_release_lookup(panel):
    page, calls = panel
    page.add_init_script("localStorage.setItem('oc-customer-refresh', '0')")
    held = []
    page.route(BASE + '/api/telemetry', lambda route: held.append(route))
    with page.expect_request(BASE + '/api/state') as request:
        page.goto(BASE)
    assert request.value.headers.get('x-panel-view') == 'customers'
    pw.expect(page.locator('.customer-summary').first).to_be_visible()
    assert len(held) == 1
    assert not any(path == '/api/update' for path, _, _ in calls)
    with page.expect_response(BASE + '/api/update'):
        held.pop().fulfill(json={'available': False, 'users': {}})


def test_visible_service_never_replaces_customer_or_settings_edits(panel):
    page, calls = panel
    page.add_init_script("localStorage.setItem('oc-customer-refresh', '0')")
    initial = {'service_deferred': True, 'settings': {'domain': 'vpn.example.test'},
               'users': [{'username': 'alice', 'status': 'active', 'profile_token': 'a' * 43}]}
    page.route(BASE + '/api/state', lambda route: route.fulfill(json=initial))
    held = []
    page.route(BASE + '/api/state/service', lambda route: held.append(route))
    page.goto(BASE)
    pw.expect(page.locator('.customer-summary')).to_be_visible()
    assert not held
    with page.expect_request(BASE + '/api/state/service'):
        page.evaluate("showView('logs')")
    page.evaluate("""() => {
        showView('overview');
        showView('settings');
        $('#dns-input').value = 'unsaved';
        cachedState.users[0].note = 'new note';
    }""")
    assert len(held) == 1
    held.pop().fulfill(json={'service': {'active': 'active', 'since': 'current'}, 'logs': 'ready'})
    pw.expect(page.locator('#service-since')).to_have_text('current')
    pw.expect(page.locator('#logs-output')).to_have_text('ready')
    pw.expect(page.locator('#dns-input')).to_have_value('unsaved')
    assert page.evaluate('cachedState.users[0].note') == 'new note'
    assert all(method == 'GET' for _, method, _ in calls)
