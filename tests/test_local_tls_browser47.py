"""Offline recovery UX. All connection checks and restarts are intercepted."""
from test_tls_browser46 import open_cards
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw


def stalled(page, kind='tls_timeout'):
    policy, metric, check = open_cards(page)
    policy['gateways'][0].update(tls_local=kind)
    metric.update(tls_local=kind)
    page.evaluate('syncCustomers({force:true})')
    return policy, metric, check, page.locator('[data-recover-id="old"]')


def test_recovery_scope_translation_and_cancel(panel):
    page, calls = panel
    policy, metric, _, button = stalled(page)
    first = page.locator('.access-card').first
    for kind, key in [('timeout', 'probeHubTimeout'), ('tcp_timeout', 'probeHubTcpTimeout'),
                      ('tls_timeout', 'probeHubTlsTimeout')]:
        policy['gateways'][0]['tls_local'] = metric['tls_local'] = kind
        page.evaluate('syncCustomers({force:true})')
        for lang in LABELS:
            page.evaluate("lang => {language = lang; applyLanguage()}", lang)
            text = page.evaluate('key => t(key)', key)
            pw.expect(first.locator('.gateway-probe')).to_contain_text(text)
            pw.expect(page.locator('#new-tunnel-issue')).to_contain_text(text)
            pw.expect(button).to_have_accessible_name(page.evaluate("t('recoverMain')") + ' · published.example.test')
            fits(page)
    button.click()
    pw.expect(page.locator('#action-message')).to_contain_text(page.evaluate("t('recoverWarning')"))
    pw.expect(page.locator('#action-message')).to_contain_text('published.example.test')
    fits(page)
    page.click('#cancel-action')
    pw.expect(button).to_be_enabled()
    metric['wireguard'] = None
    page.evaluate('loadTunnelMetrics()')
    pw.expect(button).to_have_count(0)
    metric['wireguard'] = True
    page.evaluate('loadTunnelMetrics()')
    pw.expect(button).to_be_enabled()
    for kind in ['ok', 'cert', 'tcp', 'tls', None, 'constructor']:
        policy['gateways'][0]['tls_local'] = kind
        page.evaluate('syncCustomers({force:true})')
        pw.expect(button).to_have_count(0)
    for reason in [dict(probe_retry=True), dict(ready=True), dict(recheck=False),
                   dict(managed=False), dict(error='public_banned')]:
        row = policy['gateways'][0]
        before = dict(row)
        row.update(tls_local='tls_timeout', **reason)
        page.evaluate('syncCustomers({force:true})')
        pw.expect(button).to_have_count(0)
        row.update(before)
    assert not [path for path, method, _ in calls if method != 'GET']


def test_recovery_is_bound_to_the_confirmed_gateway_and_revision(panel):
    page, calls = panel
    policy, metric, check, button = stalled(page)
    button.click()
    pw.expect(check).to_be_disabled()
    metric['wireguard'] = False
    page.evaluate('loadTunnelMetrics()')
    page.click('#submit-action')
    pw.expect(page.locator('#toast')).to_have_text(page.evaluate("t('tunnel_changed')"))
    metric['wireguard'] = True
    page.evaluate('loadTunnelMetrics()')
    button.click()
    policy['revision'] = 'rev-2'
    page.evaluate('syncCustomers({force:true})')
    page.click('#submit-action')
    pw.expect(button).to_be_enabled()
    assert not [path for path, method, _ in calls if method != 'GET']


def test_confirmed_restart_and_already_healthy_require_public_verification(panel):
    page, calls = panel
    policy, metric, check, button = stalled(page)
    actions = []
    receipt = page.locator('[data-recovery-status]')

    def recover(route):
        req = route.request
        actions.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        route.fulfill(json={'recovery_status': 'restarted', 'tls_local': 'ok', 'service_since': 'Mon 10:00 UTC'})

    def recheck(route):
        req = route.request
        actions.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        route.fulfill(json=policy)

    page.route(BASE + '/api/tunnel-recover', recover)
    page.route(BASE + '/api/tunnel-recheck', recheck)
    page.evaluate("""() => {
        const previous = api;
        const gate = new Promise(resolve => {window.releaseRecovery = resolve});
        api = (path,...args) => path === '/api/tunnel-recover'
            ? gate.then(() => previous(path,...args)) : previous(path,...args);
    }""")
    button.click()
    page.click('#submit-action')
    pw.expect(page.locator('#action-dialog')).to_be_hidden()
    metric.update(online=1, sessions=2)
    page.evaluate('loadTunnelMetrics()')
    pw.expect(check).to_be_disabled()
    pw.expect(button).to_be_disabled()
    pw.expect(button).to_have_attribute('aria-busy', 'true')
    page.evaluate("""() => {
        document.querySelector('[data-recover-id]').click();
        document.querySelector('[data-recheck-id]').click();
    }""")
    policy['recheck_status'] = 'cooldown'
    page.evaluate('window.releaseRecovery()')
    pw.expect(page.locator('#toast')).to_have_text(page.evaluate("t('probeCooldown')"))
    pw.expect(receipt).to_have_text(page.evaluate("t('recoverRestarted')+' '+t('recoverPublic')"))
    assert page.locator('#service-since').text_content() == 'Mon 10:00 UTC'
    assert page.evaluate('cachedState.service.since') == 'Mon 10:00 UTC'
    assert not page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
    pw.expect(button).to_have_count(0)
    pw.expect(check).to_be_enabled()
    assert actions == [
        ('POST', {'gateway': 'old', 'revision': 'rev-1', 'confirm': 'restart_ocserv'}, 'mock'),
        ('POST', {'gateway': 'old', 'revision': 'rev-1'}, 'mock'),
    ]
    policy.pop('recheck_status')
    check.click()
    pw.expect(button).to_be_enabled()
    page.route(BASE + '/api/tunnel-recover', lambda route: route.fulfill(json={'recovery_status': 'healthy'}))
    policy['gateways'][0].update(ready=True, recheck=False, error=None, tls_local=None)
    button.click()
    page.click('#submit-action')
    pw.expect(receipt).to_have_text(page.evaluate("t('recoverHealthy')"))
    pw.expect(check).to_have_count(0)
    assert page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
    assert page.input_value('#add-form [name=username]') == 'newaccount'
    assert len(actions) == 4
    assert not [path for path, method, _ in calls if method != 'GET']


def test_recovery_does_not_retry_pending_or_unconfirmed_restarts(panel):
    page, calls = panel
    policy, metric, check, button = stalled(page)
    receipt = page.locator('[data-recovery-status]')
    for code in ('busy', 'cooldown', 'unsafe', 'pending', 'failed', 'constructor', 'network'):
        def reply(route):
            if code == 'network':
                return route.fulfill(status=500, json={'error': 'server-secret'})
            if code == 'pending':
                return route.fulfill(json={'recovery_status': code, 'tls_local': 'tcp_timeout'})
            route.fulfill(json={'recovery_status': code})
        page.route(BASE + '/api/tunnel-recover', reply, times=1)
        button.click()
        page.click('#submit-action')
        status = 'failed' if code in ('network', 'constructor') else code
        pw.expect(receipt).to_have_attribute('data-recovery-status', status)
        pw.expect(check).to_be_enabled()
        if status == 'pending':
            pw.expect(page.locator('#new-tunnel-issue')).to_contain_text(page.evaluate("t('probeHubTcpTimeout')"))
        page.evaluate('loadTunnelMetrics()')
        pw.expect(receipt).to_have_attribute('data-recovery-status', status)
        assert not page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
        assert 'server-secret' not in page.text_content('body')
        if status in ('pending', 'failed'):
            pw.expect(button).to_have_count(0)
            page.route(BASE + '/api/tunnel-recheck', lambda route: route.fulfill(json=policy), times=1)
            check.click()
            pw.expect(button).to_be_enabled()
    assert not [path for path, method, _ in calls if method != 'GET']
