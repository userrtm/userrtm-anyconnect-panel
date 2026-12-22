"""Verify local and public TLS results remain distinct on both dashboard layouts."""
from test_gateway_browser38 import posts
from test_tls_browser45 import open_timeout
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw


def open_cards(page):
    policy, metric = open_timeout(page)
    page.evaluate("showView('nodes')")
    pw.expect(page.locator('#refresh-nodes')).to_be_enabled()
    return policy, metric, page.locator('[data-recheck-id="old"]')


def test_local_tls_never_unlocks_an_unverified_public_route(panel):
    page, calls = panel
    policy, metric, _ = open_cards(page)
    page.evaluate("""metric => {
        const route = {id:'route1',domain:'published.example.test',target:'local'};
        tunnel = {...metric,domain:'old',mode:'automatic',applied:route,desired:route};
        renderTunnelFeedback();
    }""", metric)
    card = page.locator('.access-card').first
    issue = page.locator('#new-tunnel-issue')
    for local in ['ok', 'cert', 'timeout', 'tcp', 'tls', '<secret>']:
        policy['gateways'][0].update(tls_local=local)
        page.evaluate('syncCustomers({force:true})')
        for lang in LABELS:
            page.evaluate("lang => {language = lang; applyLanguage()}", lang)
            if local == '<secret>':
                pw.expect(card.locator('.gateway-probe')).to_have_text(page.evaluate("t('probeTimeout')"))
                assert '<secret>' not in page.text_content('body')
                continue
            public, hub, paused = page.evaluate(
                "key => [t('probeExternalTimeout'), t(key), t('probePaused')]", 'probeHub' + local.title())
            expected = public + ' ' + hub
            pw.expect(card.locator('.gateway-probe')).to_have_text(expected)
            pw.expect(card.locator('.gateway-probe')).to_have_attribute('data-level', 'error')
            pw.expect(issue).to_have_text(expected + ' ' + paused)
            pw.expect(page.locator('#tunnel-detail')).to_have_text(expected + ' ' + paused)
            pw.expect(card.locator('.gateway-health')).to_have_attribute('data-status', 'up')
            assert not page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
            fits(page)
    assert not [path for path, method, _ in calls if method != 'GET']


def test_card_recheck_is_explicit_scoped_and_single_flight(panel):
    page, calls = panel
    policy, metric, button = open_cards(page)
    checks = []

    def verify(route):
        req = route.request
        checks.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        route.fulfill(json=policy)

    page.route(BASE + '/api/tunnel-recheck', verify)
    pw.expect(button).to_have_accessible_name(page.evaluate("t('probeAgain')") + ' · published.example.test')
    page.evaluate("""() => {
        const previous = api;
        const gate = new Promise(resolve => {window.releaseProbe = resolve});
        api = (path,...args) => path === '/api/tunnel-recheck'
            ? gate.then(() => previous(path,...args)) : previous(path,...args);
    }""")
    button.click()
    metric.update(online=1, sessions=2)
    page.evaluate('loadTunnelMetrics()')
    pw.expect(button).to_be_disabled()
    pw.expect(button).to_have_attribute('aria-busy', 'true')
    pw.expect(page.locator('#new-tunnel-recheck')).to_be_disabled()
    page.evaluate("""() => {
        document.querySelector('[data-recheck-id]').click();
        document.querySelector('#new-tunnel-recheck').click();
    }""")
    policy['gateways'][0].update(ready=True, error=None, recheck=False)
    page.evaluate('window.releaseProbe()')
    pw.expect(button).to_have_count(0)
    pw.expect(page.locator('#toast')).to_have_text(page.evaluate("t('probeReady')"))
    pw.expect(page.locator('.access-card .gateway-probe')).to_have_count(0)
    pw.expect(page.locator('.access-card').first.locator('.gateway-stats dd')).to_have_text(['12', '1', '2'])
    assert page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
    assert page.input_value('#add-form [name=username]') == 'newaccount'
    assert checks == [('POST', {'gateway': 'old', 'revision': 'rev-1'}, 'mock')]
    assert not posts(calls)


def test_card_recheck_rejects_stale_results_and_handles_errors(panel):
    page, calls = panel
    policy, metric, button = open_cards(page)
    for status, key in [('busy', 'probeBusy'), ('cooldown', 'probeCooldown')]:
        page.route(BASE + '/api/tunnel-recheck', lambda route: route.fulfill(json=dict(policy, recheck_status=status)), times=1)
        button.click()
        pw.expect(page.locator('#toast')).to_have_text(page.evaluate('key => t(key)', key))
        pw.expect(button).to_be_enabled()
    page.route(BASE + '/api/tunnel-recheck', lambda route: route.fulfill(status=500, json={'error': 'secret'}), times=1)
    button.click()
    pw.expect(page.locator('#toast')).to_have_text(page.evaluate("t('probeNetwork')"))
    pw.expect(button).to_be_enabled()
    page.evaluate("""() => {
        const previous = api;
        api = (path,...args) => path !== '/api/tunnel-recheck' ? previous(path,...args)
            : new Promise(resolve => {window.finishProbe = resolve});
    }""")
    button.click()
    policy.update(revision='rev-2')
    page.evaluate('syncCustomers({force:true})')
    policy['gateways'][0].update(ready=True, error=None, recheck=False)
    page.evaluate('policy => window.finishProbe(policy)', dict(policy, revision='rev-1'))
    pw.expect(page.locator('#toast')).to_have_text(page.evaluate("t('tunnel_changed')"))
    pw.expect(button).to_be_enabled()
    pw.expect(button).to_have_attribute('data-revision', 'rev-2')
    pw.expect(page.locator('.access-card .gateway-probe')).to_have_text(page.evaluate("t('probeTimeout')"))
    metric.update(wireguard=False)
    page.evaluate('loadTunnelMetrics()')
    pw.expect(button).to_have_count(0)
    assert not posts(calls)


def test_recheck_drops_a_stale_timeout_when_local_certificate_is_unavailable(panel):
    page, calls = panel
    policy, _, button = open_cards(page)
    policy['gateways'][0].update(error='hub_cert', recheck=False)
    page.route(BASE + '/api/tunnel-recheck', lambda route: route.fulfill(json=policy))
    button.click()
    pw.expect(button).to_have_count(0)
    for selector in ('#new-tunnel-issue', '.access-card .gateway-probe'):
        pw.expect(page.locator(selector)).to_have_text(page.evaluate("t('probeCert')"))
    assert not page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
    assert not posts(calls)
