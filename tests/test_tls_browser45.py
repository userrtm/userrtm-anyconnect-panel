"""Simulate delayed panel reads and independent WireGuard and public TLS results."""
from test_gateway_browser38 import open_form, posts
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw, tunnel_dashboard


def open_timeout(page, retry=False):
    policy = tunnel_dashboard(page, 'old')
    page.evaluate('clearInterval(customerRefreshTimer)')
    policy['gateways'][0].update(ready=False, error='public_timeout', probe_retry=retry, recheck=True)
    metric = dict(id='old', connected=True, wireguard=True, phase='failed', error='public_timeout',
                  probe_retry=retry, online=5, sessions=5, rx=10, tx=20)
    page.route(BASE + '/api/tunnel-metrics', lambda route: route.fulfill(json={'gateways': [metric]}))
    page.evaluate('syncCustomers({force:true})')
    page.evaluate('loadTunnelMetrics()')
    open_form(page)
    return policy, metric


def test_background_recovery_preserves_input_counts_and_verification(panel):
    page, calls = panel
    policy, metric = open_timeout(page, retry=True)
    issue = page.locator('#new-tunnel-issue')
    first = page.locator('.access-card').first
    alert = first.locator('.gateway-probe')
    for lang in LABELS:
        page.evaluate('lang => {language = lang; applyLanguage()}', lang)
        for notice in [issue, alert]:
            pw.expect(notice).to_have_attribute('data-level', 'retry')
            pw.expect(notice).to_contain_text(page.evaluate("t('probeTimeoutRetry')"))
        pw.expect(issue).to_contain_text(page.evaluate("t('probePaused')"))
        fits(page)
    assert not page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
    page.click('#add-form [type=submit]')
    assert not posts(calls)
    policy['gateways'][0].update(probe_retry=False)
    page.evaluate('syncCustomers({force:true})')
    for notice in [issue, alert]:
        pw.expect(notice).to_have_attribute('data-level', 'error')
        pw.expect(notice).to_have_text(page.evaluate("t('probeTimeout')"))
    policy['gateways'][0].update(ready=True, error=None, recheck=False)
    page.evaluate('syncCustomers({force:true})')
    pw.expect(issue).to_be_hidden()
    pw.expect(alert).to_have_count(0)
    pw.expect(first.locator('.gateway-health')).to_have_attribute('data-status', 'up')
    pw.expect(first.locator('.gateway-stats dd')).to_have_text(['12', '5', '5'])
    assert page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
    assert page.input_value('#new-tunnel') == 'old'
    assert page.input_value('#add-form [name=username]') == 'newaccount'
    assert page.input_value('#add-form [name=password]') == 'sample-password'
    assert page.input_value('#add-form [name=days]') == '45'
    # A subsequent failure is still visible even with existing sessions.
    metric.update(error='public_expired', probe_retry=False)
    page.evaluate('loadTunnelMetrics()')
    pw.expect(alert).to_have_text(page.evaluate("t('probeExpired')"))
    assert not [path for path, method, _ in calls if method != 'GET']


def test_busy_and_cooldown_do_not_claim_success_or_submit(panel):
    page, calls = panel
    policy, _ = open_timeout(page)

    def verify(route):
        assert route.request.post_data_json == {'gateway': 'old', 'revision': 'rev-1'}
        route.fulfill(json=policy)

    page.route(BASE + '/api/tunnel-recheck', verify)
    check = page.locator('#new-tunnel-recheck')
    for status, key in [('busy', 'probeBusy'), ('cooldown', 'probeCooldown')]:
        policy['recheck_status'] = status
        check.click()
        pw.expect(page.locator('#toast')).to_have_text(page.evaluate('key => t(key)', key))
        assert not page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
        pw.expect(check).to_be_enabled()
    policy.pop('recheck_status')
    policy['gateways'][0].update(error='public_name')
    check.click()
    for notice in ['#new-tunnel-issue', '.access-card .gateway-probe']:
        pw.expect(page.locator(notice)).to_have_text(page.evaluate("t('probeName')"))
    assert not posts(calls)


def test_late_timeout_reads_cannot_restore_an_error_after_manual_success(panel):
    page, calls = panel
    policy, metric = open_timeout(page)
    page.evaluate("""metric => {
        const route = {id:'route1',domain:'published.example.test',target:'local'};
        tunnelGateway = 'old';
        tunnel = {...metric,domain:'old',mode:'automatic',applied:route,desired:route};
        renderTunnelFeedback();
        const priorApi = api;
        const delayed = new Map([
            ['/api/state', structuredClone(cachedState)],
            ['/api/customers', structuredClone(cachedState)],
            ['/api/tunnel-metrics', {gateways:[metric]}],
            ['/api/tunnel?gateway=old', structuredClone(tunnel)]
        ]);
        const hold = new Promise(resolve => {window.releaseReads = resolve});
        api = (path,...args) => delayed.has(path) ? hold.then(() => delayed.get(path)) : priorApi(path,...args);
        window.reads = Promise.all([load(), loadTunnelMetrics(), loadTunnel(true), syncCustomers({force:true})]);
    }""", metric)
    policy['gateways'][0].update(ready=True, error=None, recheck=False)
    page.route(BASE + '/api/tunnel-recheck', lambda route: route.fulfill(json=policy))
    page.click('#new-tunnel-recheck')
    pw.expect(page.locator('#new-tunnel-issue')).to_be_hidden()
    page.evaluate('() => {window.releaseReads(); return window.reads}')
    pw.expect(page.locator('#new-tunnel-issue')).to_be_hidden()
    pw.expect(page.locator('#new-tunnel-recheck')).to_be_hidden()
    pw.expect(page.locator('.access-card .gateway-probe')).to_have_count(0)
    pw.expect(page.locator('#tunnel-feedback')).to_have_attribute('data-phase', 'complete')
    assert page.input_value('#new-tunnel') == 'old'
    assert page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
    assert not posts(calls)
