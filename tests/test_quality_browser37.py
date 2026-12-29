"""Manual network measurements in an offline panel, on touch and desktop."""
import re
import time

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw, show_customer_info, tunnel_dashboard


DEVICE = BASE + '/api/diagnostics/device/'
CLIENT = BASE + '/api/diagnostics/client'
SAMPLE = {'sent': 5, 'received': 4, 'loss_pct': 20, 'latency_ms': 22, 'jitter_ms': 1.2,
          'mtu': 1262, 'mtu_ok': True}


def settings(page):
    dashboard(page)
    page.click('#panel-menu > summary')
    page.click('a[href="#settings"]')
    page.click('#settings-network > summary')
    pw.expect(page.locator('#device-probe-start')).to_be_visible()


def set_language(page, language):
    page.click('#panel-menu > summary')
    page.select_option('#language-select', language)
    page.click('#panel-menu > summary')
    pw.expect(page.locator('html')).to_have_attribute('lang', language)


def device_reply(route):
    mode = route.request.url.removeprefix(DEVICE)
    if mode == 'upload':
        return route.fulfill(json={'received': len(route.request.post_data_buffer or b'')})
    size = {'ping': 32, 'download': 524288}[mode]
    route.fulfill(body=bytes(size), content_type='application/octet-stream')


def test_device_measurements_are_manual_same_origin_and_localized(panel):
    page, calls = panel
    probes = []

    def measure(route):
        req = route.request
        probes.append((req.url.removeprefix(DEVICE), req.method, req.headers.get('x-csrf-token'),
                       req.headers.get('content-type'), len(req.post_data_buffer or b'')))
        device_reply(route)

    page.route(DEVICE + '*', measure)
    settings(page)
    start = page.locator('#device-probe-start')
    labels = set()
    for language in LABELS:
        set_language(page, language)
        labels.add(start.inner_text().strip())
        fits(page)
    assert '' not in labels and len(labels) == len(LABELS)
    assert not probes
    with page.expect_request(DEVICE + 'ping'):
        start.click()
    pw.expect(start).to_be_enabled(timeout=15000)
    result = page.locator('#device-probe-result')
    pw.expect(result).to_contain_text(re.compile(r'\d\s*ms'))
    pw.expect(result).to_contain_text(re.compile(r'\d\s*Mbps'))
    assert not re.search(r'NaN|Infinity|undefined', result.inner_text())
    assert [mode for mode, *_ in probes] == ['ping'] * 8 + ['download'] * 4 + ['upload'] * 4
    for mode, method, token, mime, length in probes:
        assert (method, token, mime) == ('POST', 'mock', 'application/octet-stream')
        assert length == (131072 if mode == 'upload' else 0)
    assert not [path for path, method, _ in calls if method != 'GET']
    fits(page)


def test_device_cancel_and_invalid_download_do_not_report_success(panel):
    page, _ = panel
    held = []
    page.route(DEVICE + '*', device_reply)
    page.route(DEVICE + 'ping', lambda route: held.append(route), times=1)
    settings(page)
    start = page.locator('#device-probe-start')
    cancel = page.locator('#device-probe-cancel')
    result = page.locator('#device-probe-result')
    with page.expect_request(DEVICE + 'ping'):
        start.click()
    pw.expect(start).to_be_disabled()
    cancel.click()
    pw.expect(start).to_be_enabled()
    pw.expect(cancel).to_be_hidden()
    device_reply(held.pop())
    pw.expect(result).to_have_text(page.evaluate("t('deviceCancelled')"))
    # A truncated download is not a valid speed sample, even with HTTP 200.
    page.route(DEVICE + 'download', lambda route: route.fulfill(
        body=b'truncated', content_type='application/octet-stream'))
    with page.expect_request(DEVICE + 'download'):
        start.click()
    pw.expect(start).to_be_enabled()
    pw.expect(result).to_be_visible()
    pw.expect(result).to_have_text(page.evaluate("t('probeProblem')"))
    fits(page)


def live_customer(page, detail=None):
    policy = tunnel_dashboard(page)
    if detail is None:
        detail = {'dtls': 1, 'tls': 0, 'mtus': [1262]}
    # member00 is assigned to old. A probe must use the observed tunnel instead.
    report = {
        'revision': policy['revision'], 'server_time': int(time.time()), 'coverage_complete': True,
        'servers': [
            {'kind': 'tunnel', 'id': 'next', 'host': 'next.example.test', 'available': True,
             'users': {'member00': detail['dtls'] + detail['tls']}, 'details': {'member00': detail}},
            {'kind': 'tunnel', 'id': 'old', 'host': 'published.example.test', 'available': True,
             'users': {}},
            {'kind': 'node', 'id': 'e' * 24, 'host': 'node.example.test', 'available': True,
             'users': {'member14': 1}},
        ]}
    page.route(BASE + '/api/server-presence', lambda route: route.fulfill(json=report))
    return page.locator('[data-server="next"] .presence-user[data-username="member00"] [data-probe-user]')


def test_live_probe_targets_observed_session_only_on_request(panel):
    page, calls = panel
    requests = []

    def measure(route):
        req = route.request
        requests.append((req.method, req.headers.get('x-csrf-token'), req.post_data_json))
        route.fulfill(json={'status': 'ok', 'total': 1, 'tested': 1, 'samples': [SAMPLE]})

    page.route(CLIENT, measure)
    trigger = live_customer(page)
    dialog = page.locator('dialog#client-probe-dialog')
    start = page.locator('#client-probe-start')
    result = page.locator('#client-probe-result')
    labels = set()
    for language in LABELS:
        set_language(page, language)
        page.click('[data-presence="online"]')
        trigger.click()
        pw.expect(dialog).to_be_visible()
        pw.expect(dialog).to_contain_text('member00')
        pw.expect(dialog).to_contain_text('DTLS 1 · TLS 0 · MTU 1262')
        labels.add(start.inner_text().strip())
        assert not requests
        with page.expect_request(CLIENT):
            start.click()
        pw.expect(start).to_be_enabled()
        pw.expect(dialog.locator('#client-probe-target')).not_to_contain_text('1262')
        pw.expect(result).to_contain_text('20%')
        pw.expect(result).to_contain_text('22 ms')
        pw.expect(result).to_contain_text('1262')
        assert requests.pop() == ('POST', 'mock', {
            'username': 'member00', 'expected_profile': '0' * 43, 'gateway': 'next'})
        assert dialog.evaluate('el => el.scrollWidth <= el.clientWidth')
        page.click('#client-probe-close')
        pw.expect(dialog).to_be_hidden()
        page.click('#presence-close')
        fits(page)
    assert '' not in labels and len(labels) == len(LABELS)
    assert not [path for path, method, _ in calls if method != 'GET']


def test_partial_or_unavailable_session_never_reuses_previous_measurements(panel):
    page, _ = panel
    silent = dict(SAMPLE, received=0, loss_pct=None, latency_ms=None, jitter_ms=None, mtu_ok=None)
    reply = {'status': 'ok', 'total': 3, 'tested': 2, 'samples': [SAMPLE, silent]}
    page.route(CLIENT, lambda route: route.fulfill(json=reply))
    trigger = live_customer(page, {'dtls': 2, 'tls': 1, 'mtus': [1262, 1254]})
    page.click('[data-presence="online"]')
    trigger.click()
    start = page.locator('#client-probe-start')
    result = page.locator('#client-probe-result')
    with page.expect_request(CLIENT):
        start.click()
    pw.expect(result).to_contain_text('1262')
    pw.expect(result).to_contain_text('2 / 3')
    pw.expect(result).to_contain_text(page.evaluate("t('qualityNoReply')"))
    pw.expect(start).to_be_enabled()
    assert not re.search(r'100\s*%|%\s*100|null|NaN', result.inner_text())
    reply.update(status='unavailable', tested=0, samples=[])
    with page.expect_request(CLIENT):
        start.click()
    pw.expect(start).to_be_enabled()
    pw.expect(result).to_be_visible()
    pw.expect(result).to_have_text(page.evaluate("t('qualityChanged')"))
    reply.update(reason='busy')
    start.click()
    pw.expect(result).to_have_text(page.evaluate("t('qualityBusy')"))
    page.click('#client-probe-close')
    page.click('#presence-close')


def test_transport_labels_track_same_tunnel_and_skip_remote_nodes(panel):
    page, calls = panel
    data = {'server_time': int(time.time()), 'available': True, 'users': {
        'member00': {'sessions': 1, 'dtls': 1},
        'member02': {'sessions': 1, 'dtls': 0},
        'member03': {'sessions': 3, 'dtls': 1},
        'member04': {'sessions': 1},  # Legacy node, no transport observation.
        'member05': {'sessions': 1, 'dtls': 0, 'transport_known': False},
    }}
    page.route(BASE + '/api/telemetry', lambda route: route.fulfill(json=data))
    detail = {'dtls': 1, 'tls': 0, 'mtus': [1262]}
    trigger = live_customer(page, detail)
    for member, label in [('member00', 'DTLS/UDP'), ('member02', 'TLS/TCP'), ('member03', 'DTLS + TLS')]:
        row = page.locator(f'details[data-user="{member}"]')
        row.locator('summary').click()
        show_customer_info(row)
        pw.expect(row.locator('.session-transport')).to_be_visible()
        pw.expect(row.locator('.session-transport')).to_have_text(label)
        row.locator('summary').click()
    for member in ('member04', 'member05'):
        legacy = page.locator(f'details[data-user="{member}"]')
        legacy.locator('summary').click()
        show_customer_info(legacy)
        pw.expect(legacy).to_have_attribute('data-connection', 'online')
        pw.expect(legacy.locator('.session-transport')).to_be_hidden()
        legacy.locator('summary').click()
    page.click('[data-presence="online"]')
    pw.expect(trigger).to_be_visible()
    remote = page.locator('.presence-user[data-username="member14"]')
    pw.expect(remote).to_be_visible()
    pw.expect(remote.locator('[data-probe-user]')).to_have_count(0)
    row = page.locator('.presence-user[data-username="member00"]')
    pw.expect(row).to_contain_text('DTLS 1 · TLS 0 · MTU 1262')
    pw.expect(row.locator('.check')).to_have_count(0)
    detail.update(dtls=0, tls=1)
    page.click('#presence-refresh')
    pw.expect(row).to_contain_text('DTLS 0 · TLS 1')
    pw.expect(row.locator('.check')).to_contain_text(page.evaluate("t('qualityChanges')"))
    assert page.locator('#presence-dialog').evaluate('el => el.scrollWidth <= el.clientWidth')
    page.click('[data-presence-tab="keys"]')
    pw.expect(page.locator('#presence-list [data-probe-user]')).to_have_count(0)
    page.click('#presence-close')
    assert not [path for path, method, _ in calls if method != 'GET']


def test_history_on_demand_shows_only_aggregates_and_clears_failed_refresh(panel):
    page, _ = panel
    endpoint = BASE + '/api/diagnostics/history'
    methods = []
    hours = [{'hour': 3600, 'samples': 10, 'loss': 2, 'missing': 3, 'mtu': 1,
              'checks': 8, 'dns': 2, 'dtls': 17, 'tls': 4}]

    def history(route):
        methods.append(route.request.method)
        route.fulfill(json={'hours': hours})

    page.route(endpoint, history)
    dashboard(page)
    state = page.evaluate('cachedState')
    state.update(log_summary={'window': 150, 'udp_warnings': 31})
    page.route(BASE + '/api/state', lambda route: route.fulfill(json=state))
    page.evaluate('load()')
    page.click('#panel-menu > summary')
    page.click('a[href="#logs"]')
    pw.expect(page.locator('#log-summary')).to_contain_text('31')
    assert not methods
    page.click('#quality-history > summary')
    result = page.locator('#quality-hours')
    pw.expect(result).to_contain_text('2 · 3 · 1')
    pw.expect(result).to_contain_text('8 · 2')
    pw.expect(result).to_contain_text('17 / 4')
    assert 'member00' not in result.inner_text()
    fits(page)
    hours.clear()
    page.click('#quality-reload')
    pw.expect(result).to_have_text(page.evaluate("t('noLogs')"))
    assert methods == ['GET', 'GET']
    page.route(endpoint, lambda route: route.fulfill(status=503, json={'error': 'unavailable'}))
    page.click('#quality-reload')
    pw.expect(result).to_have_text(page.evaluate("t('probeProblem')"))
    pw.expect(page.locator('#quality-reload')).to_be_enabled()


def test_failed_check_or_changed_target_clears_previous_dns_and_mtu(panel):
    page, _ = panel
    targets = {'local': {'host': 'panel.example.test', 'port': 443},
               'tunnel:next': {'host': 'next.example.test', 'port': 443, 'name': 'Next'}}
    page.route(BASE + '/api/diagnostics/targets', lambda r: r.fulfill(json=targets))
    report = {'target': 'tunnel:next', 'automatic_gateway': True, 'wg_mtu': 1420,
              'dns_resolvers': [{'address': '192.0.2.9', 'ok': True, 'latency_ms': 17}]}
    page.route(BASE + '/api/diagnostics?target=*', lambda r: r.fulfill(json=report))
    settings(page)
    page.select_option('#diagnostic-target', 'tunnel:next')
    start = page.locator('#run-diagnostics')
    rows = page.locator('#diagnostic-list')
    resolvers = page.locator('#resolver-list')
    start.click()
    pw.expect(rows).to_contain_text('1420')
    pw.expect(resolvers).to_contain_text('17 ms')
    targets.pop('tunnel:next')
    page.evaluate('loadDiagnosticTargets()')
    pw.expect(page.locator('#diagnostic-target')).to_have_value('local')
    pw.expect(rows).to_be_empty()
    pw.expect(resolvers).to_be_empty()
    report.update(target='local', automatic_gateway=False, forwarding=False)
    start.click()
    pw.expect(resolvers).to_contain_text('17 ms')
    pw.expect(page.locator('#repair-network')).to_be_visible()
    page.route(BASE + '/api/diagnostics?target=*', lambda r: r.fulfill(status=503, json={'error': 'unavailable'}))
    start.click()
    pw.expect(resolvers).to_be_empty()
    pw.expect(rows).to_be_empty()
    pw.expect(page.locator('#repair-network')).to_be_hidden()
