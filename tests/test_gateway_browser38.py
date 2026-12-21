"""Customer form recovery on a phone and desktop, using offline gateway responses."""
import runpy
from types import SimpleNamespace
from unittest.mock import Mock

from test_gateway_reload import load
from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import ONE, customer, hub, installed
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw, tunnel_dashboard


def open_form(page):
    page.click('#show-add')
    page.fill('#add-form [name=username]', 'newaccount')
    page.fill('#add-form [name=password]', 'sample-password')
    page.fill('#add-form [name=days]', '45')


def posts(calls):
    return [body for path, method, body in calls if path == '/api/users' and method == 'POST']


def test_real_policy_recheck_after_gateway_fails_during_creation(dashboard15, tmp_path):
    """Use Flask and real gateway files. No live DNS or TLS requests."""
    page, h = dashboard15.page, dashboard15.h
    script = load('scripts/tunnel-hub.py', 'recheck_gateway')
    script.update(LOCK=tmp_path / 'hub.lock', dns_matches=lambda *_: True, valid_cert=lambda _: True)
    h.runpy = SimpleNamespace(run_path=lambda path: script if path == str(h.HUB_PROGRAM) else runpy.run_path(path))
    h.public_endpoint_checks = Mock(return_value={'endpoint_tls': True})
    page.click('#panel-menu > summary')
    page.click('a[href="#customers"]')
    open_form(page)
    page.select_option('#new-tunnel', ONE)
    # Fail the selected entry while the form is open and auto-refresh is off.
    page.evaluate('clearInterval(customerRefreshTimer)')
    registry = h.load_tunnels()
    before = h.TUNNEL.read_bytes()
    registry['gateways'][ONE]['error'] = 'public_handshake'
    h.save_tunnels(registry)
    def submit(route):
        req = route.request
        response = dashboard15.client.post('/api/users', base_url=BASE, json=req.post_data_json,
                                           headers={'X-CSRF-Token': req.headers.get('x-csrf-token', '')})
        route.fulfill(status=response.status_code, json=response.json)

    try:
        page.route(BASE + '/api/users', submit)
        with page.expect_response(BASE + '/api/users') as denied:
            page.click('#add-form [type=submit]')
        assert denied.value.status == 409 and denied.value.json()['code'] == 'tunnel_unavailable'
        issue = page.locator('#new-tunnel-issue')
        pw.expect(issue).to_have_text(page.evaluate("t('probeHandshake')"))
        page.click('#new-tunnel-recheck')
        pw.expect(issue).to_be_hidden()
        assert page.input_value('#new-tunnel') == ONE
        assert page.input_value('#add-form [name=username]') == 'newaccount'
        assert ('POST', '/api/tunnel-recheck', 200) in dashboard15.requests
        assert not h.load_tunnels()['gateways'][ONE]['error']
        h.public_endpoint_checks.assert_called_once()
    finally:
        h.TUNNEL.write_bytes(before)


def test_recheck_only_the_selected_tunnel_and_require_explicit_submission(panel):
    page, calls = panel
    policy = tunnel_dashboard(page)
    gateway = policy['gateways'][0]
    gateway.update(ready=False, error='public_timeout', recheck=True)
    page.evaluate('syncCustomers({force:true})')
    open_form(page)
    page.select_option('#new-tunnel', 'old')
    issue = page.locator('#new-tunnel-issue')
    recheck = page.locator('#new-tunnel-recheck')
    pw.expect(issue).to_have_text(page.evaluate("t('probeTimeout')"))
    fits(page)
    checks = []

    def probe(route):
        req = route.request
        checks.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        if len(checks) == 1:
            gateway.update(error='public_name')
        else:
            gateway.update(ready=True, error=None, recheck=False)
        route.fulfill(json=policy)

    page.route(BASE + '/api/tunnel-recheck', probe)
    recheck.click()
    pw.expect(issue).to_have_text(page.evaluate("t('probeName')"))
    assert not page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
    page.click('#add-form [type=submit]')
    assert not posts(calls)
    recheck.click()
    pw.expect(issue).to_be_hidden()
    pw.expect(recheck).to_be_hidden()
    assert checks == [('POST', {'gateway': 'old', 'revision': 'rev-1'}, 'mock')] * 2
    assert page.input_value('#new-tunnel') == 'old' and not posts(calls)
    page.click('#add-form [type=submit]')
    pw.expect(page.locator('#add-form')).to_be_hidden()
    body, = posts(calls)
    assert (body['username'], body['password'], body['days']) == ('newaccount', 'sample-password', 45)
    assert (body['tunnel'], body['tunnel_revision']) == ('old', 'rev-1')


def test_health_can_recover_in_an_open_form_but_the_route_cannot_change(panel):
    page, calls = panel
    policy = tunnel_dashboard(page, 'old')
    gateway = policy['gateways'][0]
    gateway.update(ready=False, error='public_tls')
    page.evaluate('syncCustomers({force:true})')
    open_form(page)
    issue = page.locator('#new-tunnel-issue')
    pw.expect(issue).to_have_text(page.evaluate("t('probeTls')"))
    assert page.is_hidden('#new-tunnel-recheck')
    assert page.locator('#new-tunnel option:checked').is_disabled()
    page.click('#add-form [type=submit]')
    assert not posts(calls)
    gateway.update(ready=True, error=None)
    page.evaluate('syncCustomers({force:true})')
    pw.expect(issue).to_be_hidden()
    assert page.locator('#new-tunnel').evaluate('el => el.checkValidity()')
    assert page.input_value('#new-tunnel') == 'old'
    page.select_option('#new-tunnel', 'next')
    policy['gateways'][1].update(ready=False, error='public_expired', recheck=True)
    page.evaluate('syncCustomers({force:true})')
    pw.expect(issue).to_have_text(page.evaluate("t('probeExpired')"))
    assert page.is_visible('#new-tunnel-recheck')
    policy.update(revision='rev-2', default='')
    page.evaluate('syncCustomers({force:true})')
    pw.expect(issue).to_have_text(page.evaluate("t('tunnel_changed')"))
    assert page.is_hidden('#new-tunnel-recheck')
    assert page.input_value('#new-tunnel') == 'next'
    assert page.input_value('#add-form [name=username]') == 'newaccount'
    page.click('#add-form [type=submit]')
    assert not posts(calls)


def test_matching_gateway_reasons_in_form_cards_and_settings_in_all_languages(panel):
    page, calls = panel
    policy = tunnel_dashboard(page, 'old')
    gateway = policy['gateways'][0]
    gateway.update(ready=False, error='public_banned', recheck=True)
    page.evaluate('syncCustomers({force:true})')
    open_form(page)
    for lang in LABELS:
        page.click('#panel-menu > summary')
        page.select_option('#language-select', lang)
        page.click('#panel-menu > summary')
        fits(page)
        pw.expect(page.locator('#new-tunnel-recheck')).to_have_text(page.evaluate("t('probeAgain')"))
        pw.expect(page.locator('#new-tunnel-issue')).to_have_text(page.evaluate("t('probeBanned')"))
        labels = page.evaluate("""() => {
            const names = ['public_handshake','public_timeout','public_name','public_expired','public_banned','public_tls'];
            return names.map(error => {
                const state = {domain:'old', mode:'automatic', connected:true, phase:'failed', error};
                tunnel = state;
                renderTunnelFeedback();
                const title = document.querySelector('#tunnel-state').textContent;
                const detail = document.querySelector('#tunnel-detail').textContent;
                return [title, Boolean(detail && detail !== t('tunnelFailed') && gatewayIssue(state).includes(title))];
            });
        }""")
        assert len({title for title, _ in labels}) == 6 and all(ok for _, ok in labels)
    assert not posts(calls)
