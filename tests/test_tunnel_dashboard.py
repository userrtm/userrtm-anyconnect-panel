"""Exercise the tunnel dashboard in Chromium against the real Flask routes and temporary hub files."""
import json
import time
from types import SimpleNamespace

import pytest

from test_restore_integration import load_module
from test_tunnel_policy import (
    IP, MAIN, ONE, TWO, assert_only, assign, call, card, connect, customer, hub, installed, publish,
)
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw


@pytest.fixture
def dashboard15(panel, hub, monkeypatch):
    """Reproduce one active automatic gateway with 15 assigned accounts, with all I/O local."""
    page, calls = panel
    h = hub
    h.NETWORK.write_text(json.dumps({'primary_host': MAIN, 'subscription_base_url': BASE}))
    for i in range(1, 15):
        call(h, 'add_user', username=f'paid{i:02d}', password='temporary')
    registry = h.load_tunnels()
    del registry['gateways'][TWO]
    now = int(time.time())
    registry['gateways'][ONE].update(diagnostic_at=now, diagnostic_checks={
        'wg_handshake': True, 'wg_handshake_at': now, 'wg_rx': 7000000, 'wg_tx': 11000000,
    })
    h.save_tunnels(registry)
    call(h, 'route_nodes', active=h.tunnel_choice(ONE), standby='')
    assign(h, ONE, *h.load_meta()['users'])
    before = {path: path.read_bytes() for path in (h.META, h.NODES, h.PASSWD, h.NETWORK, h.CONFIG)}
    h.service_status = lambda: {'active': 'active'}
    h.maintenance_state = lambda: {}
    fake_run = h.run

    def run(args, *a, **kwargs):
        if args[0] == 'journalctl':
            return SimpleNamespace(stdout='', returncode=0)
        if args == ['occtl', '--json', 'show', 'users']:
            rows = [{'ID': i, 'State': 'connected', 'Username': name, 'IP': IP[ONE], 'vhost': ONE}
                    for i, name in enumerate(('alice', 'alice', 'paid01'), 1)]
            return SimpleNamespace(stdout=json.dumps(rows), returncode=0)
        return fake_run(args, *a, **kwargs)

    h.run = run
    monkeypatch.setenv('PANEL_SECRET_KEY', 'offline-dashboard-fixture')
    monkeypatch.setenv('PANEL_DB', str(h.PANEL_DATABASE))
    web = load_module('tunnel_dashboard_web', 'app.py')
    web.helper = h.locked_action
    client = web.app.test_client()
    assert client.get('/api/tunnel-metrics', base_url=BASE).status_code == 401
    with client.session_transaction(base_url=BASE) as session:
        # Match the token in the browser fixture's rendered template and forward the browser's real header.
        session.update(admin='alice', csrf='mock', login_at=time.time())
    requests = []

    def intercept(route):
        req = route.request
        path = req.url.removeprefix(BASE)
        response = client.open(path, base_url=BASE, method=req.method, json=req.post_data_json,
                               headers={'X-CSRF-Token': req.headers.get('x-csrf-token', '')})
        requests.append((req.method, path, response.status_code))
        route.fulfill(status=response.status_code, body=response.data, content_type=response.content_type)

    for path in ('/api/state', '/api/customers', '/api/server-access', '/api/server-access/cancel', '/api/nodes**', '/api/tunnel**'):
        page.route(BASE + path, intercept)
    page.route(BASE + '/panel_icon', lambda route: route.fulfill(
        body=client.get('/panel-icon.png', base_url=BASE).data, content_type='image/png'))
    page.goto(BASE)
    page.click('#panel-menu > summary')
    page.select_option('#language-select', 'tr')
    page.click('a[href="#nodes"]')
    pw.expect(page.locator('#node-route-form [name=active]')).to_have_value('')
    pw.expect(page.locator('#node-published-address')).to_have_text(MAIN)
    assert not page.locator('#node-route-form option[value="tunnel:' + ONE + '"]').count()
    pw.expect(page.locator('#add-server')).to_be_visible()
    state = SimpleNamespace(page=page, client=client, requests=requests, h=h)
    yield state
    assert all(path.read_bytes() == data for path, data in before.items())
    assert h.load_tunnels()['gateways'][ONE] == registry['gateways'][ONE]
    assert not [path for path, method, _ in calls if method != 'GET']


def test_add_server_visible_without_expansion_and_cancel_is_read_only(dashboard15):
    page = dashboard15.page
    for language in LABELS:
        page.click('#panel-menu > summary')
        page.select_option('#language-select', language)
        page.click('#panel-menu > summary')
        for theme in ('dark', 'light'):
            if page.get_attribute('body', 'data-theme') != theme:
                page.click('#panel-menu > summary')
                page.click('#theme-toggle')
                page.click('#panel-menu > summary')
            assert page.get_attribute('body', 'data-theme') == theme
            assert not page.locator('#tunnel-settings').evaluate('el => el.open')
            pw.expect(page.locator('#add-server')).to_be_in_viewport()
            assert page.evaluate("t('serverAdd88')") in page.inner_text('#add-server')
            pw.expect(page.locator('#server-setup')).to_be_hidden()
            page.click('#add-server')
            pw.expect(page.locator('#add-node')).to_have_text(page.evaluate("t('newNodeType88')"))
            pw.expect(page.locator('#add-tunnel')).to_have_text(page.evaluate("t('newTunnelType88')"))
            fits(page)
            page.click('#add-tunnel')
            pw.expect(page.locator('#tunnel-enroll')).to_be_visible()
            assert page.input_value('#tunnel-enroll [name=mode]') == 'automatic'
            assert page.input_value('#tunnel-enroll [name=domain]') == ''
            assert page.input_value('#tunnel-enroll [name=public_ip]') == ''
            assert not page.is_visible('#tunnel-route')
            page.fill('#tunnel-enroll [name=domain]', TWO)
            page.fill('#tunnel-enroll [name=public_ip]', '1.1.1.1')
            page.select_option('#tunnel-enroll [name=mode]', 'manual')
            fits(page)
            page.click('#cancel-tunnel-enroll')
            pw.expect(page.locator('#tunnel-enroll')).to_be_hidden()
    assert all(method == 'GET' for method, _, _ in dashboard15.requests)
    assert set(dashboard15.h.load_tunnels()['gateways']) == {ONE}


def test_second_tunnel_preserves_fifteen_customers_and_active_route(dashboard15):
    page, h = dashboard15.page, dashboard15.h
    page.click('#add-server')
    page.click('#add-tunnel')
    page.fill('#tunnel-enroll [name=domain]', TWO)
    page.fill('#tunnel-enroll [name=public_ip]', '1.1.1.1')
    pw.expect(page.locator('#tunnel-hub-setup')).to_be_hidden()
    pw.expect(page.locator('#tunnel-enroll button[type=submit]')).to_be_enabled()
    with page.expect_response(BASE + '/api/nodes'):
        page.click('#refresh-nodes')
    assert page.input_value('#tunnel-enroll [name=domain]') == TWO
    assert page.input_value('#tunnel-enroll [name=public_ip]') == '1.1.1.1'
    page.click('#tunnel-enroll button[type=submit]')
    pw.expect(page.locator('#action-copy')).to_be_visible()
    key = page.input_value('#action-copy')
    assert key and key == call(h, 'tunnel_key', gateway=TWO)['key']
    assert key != call(h, 'tunnel_key', gateway=ONE)['key']
    page.click('#submit-action')
    pw.expect(page.locator('#action-copy')).to_have_value('')
    pw.expect(page.locator('#tunnel-gateway')).to_have_value(TWO)
    pw.expect(page.locator('#gateway-install-help')).to_be_visible()
    pw.expect(page.locator(f'[data-access-id="{TWO}"]')).to_be_disabled()
    page.click('#tunnel-copy-gateway')
    page.wait_for_function("() => (window.copied || '').includes('--gateway')")
    command = page.evaluate('window.copied')
    assert BASE in command and key not in command
    assert key not in page.content() and key not in page.url
    assert card(h, ONE)['count'] == 15 and card(h, TWO)['count'] == 0
    assert connect(h, 'alice', ONE) and not connect(h, 'alice', TWO)
    assert [path for method, path, _ in dashboard15.requests if method == 'POST'] == ['/api/tunnel/enroll']
    assert all(status == 200 for _, _, status in dashboard15.requests)
    fits(page)


def test_dashboard_metrics_and_management_are_gateway_specific(dashboard15):
    page, h, client = dashboard15.page, dashboard15.h, dashboard15.client
    response = client.get('/api/tunnel-metrics', base_url=BASE)
    assert response.status_code == 200 and 'no-store' in response.cache_control
    metric, = response.get_json()['gateways']
    assert (metric['id'], metric['online'], metric['sessions'], metric['wireguard']) == (ONE, 2, 3, True)
    gateway = h.load_tunnels()['gateways'][ONE]
    secrets = [gateway['key'], gateway['key_hash'], gateway['hub_key'], call(h, 'tunnel_key', gateway=ONE)['key']]
    assert all(secret not in response.text for secret in secrets + ['alice', 'paid01'])
    assert ('GET', '/api/tunnel-metrics', 200) in dashboard15.requests
    cards = page.locator('#tunnel-access-list')
    pw.expect(cards).to_contain_text(ONE)
    pw.expect(cards.locator('.gateway-stats dd')).to_have_text(['15', '2', '3'])
    pw.expect(cards.locator('.gateway-health')).to_have_attribute('data-status', 'up')
    pw.expect(cards.locator('.gateway-totals')).to_contain_text('7 MB')
    pw.expect(cards.locator('.gateway-totals')).to_contain_text('11 MB')
    assert all(secret not in cards.inner_html() for secret in secrets)
    cards.locator(f'[data-tunnel-id="{ONE}"]').click()
    pw.expect(page.locator('#tunnel-domain')).to_have_text(ONE)
    pw.expect(page.locator('#tunnel-gateway')).to_have_value(ONE)
    assert not page.is_visible('#tunnel-enroll')
    pw.expect(page.locator('#tunnel-removal')).to_be_hidden()
    pw.expect(page.locator('#tunnel-locked')).to_be_visible()
    cards.locator(f'[data-access-id="{ONE}"]').click()
    pw.expect(page.locator('#access-dialog')).to_be_visible()
    assert page.inner_text('#access-title') == ONE
    assert page.locator('#access-members input:checked:disabled').count() == 15
    page.click('#access-cancel')
    assert all(method == 'GET' for method, _, _ in dashboard15.requests)


def test_bulk_move_five_then_move_back_keeps_personal_links_and_access(dashboard15):
    page, h = dashboard15.page, dashboard15.h
    result = call(h, 'tunnel_enroll', domain=TWO, public_ip='1.1.1.1', automatic=True)
    call(h, 'tunnel_sync', key=result['key'], wireguard_key='B' * 43 + '=', forwarding_ready=True,
         checks={'wg_handshake': True, 'wg_handshake_at': int(time.time())})
    publish(h, TWO)
    page.click('#refresh-nodes')
    source = page.locator(f'[data-access-id="{ONE}"]')
    target = page.locator(f'[data-access-id="{TWO}"]')
    pw.expect(target).to_be_enabled()
    target.click()
    page.select_option('#access-filter', ONE)
    names = [f'paid{i:02d}' for i in range(2, 7)]
    for name in names:
        page.locator('#access-members label').filter(has_text=name).locator('input').check()
    page.click('#access-preview-count')
    assert set(page.inner_text('#access-preview-list').split(', ')) == set(names)
    page.click('#access-submit')
    pw.expect(page.locator('#action-message')).to_contain_text(f'{ONE} → {TWO} · 5')
    pw.expect(page.locator('#access-change-list li')).to_have_count(5)
    assert card(h, ONE)['count'] == 15
    page.click('#submit-action')
    pw.expect(page.locator('#access-dialog')).to_be_hidden()
    # Cards are now sorted by registration time. Check counters by stable gateway.
    pw.expect(source.locator('xpath=ancestor::article').locator('.gateway-stats div:first-child dd')).to_have_text('10')
    pw.expect(target.locator('xpath=ancestor::article').locator('.gateway-stats div:first-child dd')).to_have_text('5')
    for name in h.load_meta()['users']:
        chosen, other = (TWO, ONE) if name in names else (ONE, TWO)
        assert_only(h, name, chosen)
        assert connect(h, name, chosen)
        assert not connect(h, name, other)
        assert not connect(h, name, MAIN)
    source.click()
    page.select_option('#access-filter', TWO)
    page.click('#access-select')
    page.click('#access-submit')
    page.click('#submit-action')
    pw.expect(source.locator('xpath=ancestor::article').locator('.gateway-stats div:first-child dd')).to_have_text('15')
    pw.expect(target.locator('xpath=ancestor::article').locator('.gateway-stats div:first-child dd')).to_have_text('0')
    target.click()
    page.click('#access-disable')
    page.click('#submit-action')
    pw.expect(page.locator('#access-dialog')).to_be_hidden()
    assert [path for method, path, _ in dashboard15.requests if method == 'POST'] == ['/api/tunnel-policy'] * 5


def test_stale_heartbeat_and_failed_inventory_are_not_displayed_as_live(dashboard15):
    page, h = dashboard15.page, dashboard15.h
    page.click(f'[data-tunnel-id="{ONE}"]')
    pw.expect(page.locator('#tunnel-summary-state')).to_have_attribute('data-phase', 'active')
    h.run = lambda *a, **kw: SimpleNamespace(stdout='', returncode=1)
    registry = h.load_tunnels()
    old = registry['gateways'][ONE]['last_seen']
    registry['gateways'][ONE]['last_seen'] = 1
    h.save_tunnels(registry)
    try:
        page.click('#refresh-nodes')
        pw.expect(page.locator('.gateway-health')).to_have_attribute('data-status', 'down')
        pw.expect(page.locator('.gateway-stats dd')).to_have_text(['15', '—', '—'])
        pw.expect(page.locator('#tunnel-summary-state')).to_have_text(page.evaluate("t('tunnelSyncOff')"))
        pw.expect(page.locator('.gateway-totals > span > span')).to_have_text(['↓ —', '↑ —'])
    finally:
        registry['gateways'][ONE]['last_seen'] = old
        h.save_tunnels(registry)


def test_public_probe_retries_and_recovers_without_losing_wireguard_sessions(dashboard15):
    page, h = dashboard15.page, dashboard15.h
    registry = h.load_tunnels()
    gateway = registry['gateways'][ONE]
    original = dict(gateway)
    cards = page.locator('#tunnel-access-list')
    notice = cards.locator('.gateway-probe')
    try:
        gateway.update(error='public_tls', probe_retry=True)
        h.save_tunnels(registry)
        page.reload()
        pw.expect(notice).to_have_attribute('data-level', 'retry')
        pw.expect(notice).to_contain_text('TLS')
        pw.expect(notice).to_contain_text('Tekrar kontrol ediliyor')
        pw.expect(cards.locator('.gateway-health')).to_have_attribute('data-status', 'up')
        pw.expect(cards.locator('.gateway-stats dd')).to_have_text(['15', '2', '3'])
        cards.locator(f'[data-tunnel-id="{ONE}"]').click()
        pw.expect(page.locator('#tunnel-feedback')).to_have_attribute('data-phase', 'retry')
        pw.expect(page.locator('#tunnel-state')).to_have_text('Tekrar kontrol ediliyor')
        gateway.pop('probe_retry')
        h.save_tunnels(registry)
        page.click('#refresh-nodes')
        pw.expect(notice).to_have_attribute('data-level', 'error')
        pw.expect(notice).not_to_contain_text('Tekrar kontrol ediliyor')
        pw.expect(cards.locator('.gateway-health')).to_have_attribute('data-status', 'up')
        fits(page)
        registry['gateways'][ONE] = original
        h.save_tunnels(registry)
        page.click('#refresh-nodes')
        pw.expect(notice).to_have_count(0)
        pw.expect(cards.locator('.gateway-stats dd')).to_have_text(['15', '2', '3'])
        assert all(method == 'GET' for method, _, _ in dashboard15.requests)
    finally:
        registry['gateways'][ONE] = original
        h.save_tunnels(registry)


def test_server_tabs_and_shared_setup_keep_drafts_without_writes(dashboard15):
    page = dashboard15.page
    page.fill('#gateway-search', ONE)
    page.focus('#tab-tunnels')
    for key, selected, other in [('ArrowRight', 'nodes', 'tunnels'), ('Home', 'tunnels', 'nodes'),
                                 ('End', 'nodes', 'tunnels'), ('ArrowRight', 'tunnels', 'nodes')]:
        page.keyboard.press(key)
        tab = page.locator('#tab-' + selected)
        pw.expect(tab).to_be_focused()
        pw.expect(tab).to_have_attribute('aria-selected', 'true')
        pw.expect(page.locator('#server-' + selected)).to_be_visible()
        pw.expect(page.locator('#server-' + other)).to_be_hidden()
    pw.expect(page.locator('#gateway-search')).to_have_value(ONE)
    page.click('#add-server')
    page.click('#add-node')
    pw.expect(page.locator('#node-add-form')).to_be_visible()
    pw.expect(page.locator('#server-nodes')).to_be_visible()
    pw.expect(page.locator('#tunnel-settings')).to_be_hidden()
    page.fill('#node-add-form [name=name]', 'North')
    fits(page)
    page.click('#add-tunnel')
    pw.expect(page.locator('#node-add-form')).to_be_hidden()
    page.fill('#tunnel-enroll [name=domain]', TWO)
    page.click('#add-node')
    pw.expect(page.locator('#node-add-form [name=name]')).to_have_value('North')
    pw.expect(page.locator('#tunnel-enroll')).to_be_hidden()
    page.click('#add-tunnel')
    pw.expect(page.locator('#tunnel-enroll [name=domain]')).to_have_value(TWO)
    page.click('#add-node')
    page.click('#cancel-node-add')
    pw.expect(page.locator('#add-server')).to_be_focused()
    pw.expect(page.locator('#server-setup')).to_be_hidden()
    pw.expect(page.locator('#tunnel-settings')).to_be_visible()
    pw.expect(page.locator('#node-add-form [name=name]')).to_have_value('')
    pw.expect(page.locator('#tunnel-enroll [name=domain]')).to_have_value('')
    assert all(method == 'GET' for method, _, _ in dashboard15.requests)
