"""Offline VPN engine comparison screens for an administrator."""
from test_quality_browser37 import settings
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


NODE = 'a' * 24
MAIN = dict(version='1.6.1', build='mobile-adaptive')


def translate(page, key):
    return page.evaluate('key => t(key)', key)


def test_card_separates_agent_and_engine_and_never_guesses_parity(panel):
    page, calls = panel
    node = dict(id=NODE, host='node.example.test', name='Remote', port=4444, status='ready',
                version='1.8.74', engine=MAIN, engine_comparison='different')
    payload = dict(local_engine=MAIN, nodes=[node], active='local', standby='')
    page.route(BASE + '/api/nodes', lambda r: r.fulfill(json=payload))
    page.route(BASE + '/api/update*', lambda r: r.fulfill(json={'latest': '1.8.75', 'current': '1.8.75'}))
    dashboard(page)
    page.evaluate("showView('nodes')")
    card = page.locator('.node-card')
    card.locator('.server-tools > summary').click()
    agent = card.locator('.node-update-row')
    engines = card.locator('.node-engines')
    status = card.locator('.node-compare dd')
    pw.expect(agent).to_contain_text('Node ajanı v1.8.74')
    pw.expect(engines).to_contain_text('1.6.1 · mobile-adaptive')
    pw.expect(engines).not_to_contain_text('1.8.74')
    for lang in LABELS:
        page.evaluate("code => {language = code; applyLanguage()}", lang)
        pw.expect(agent).to_contain_text(translate(page, 'nodeVersion'))
        pw.expect(status).to_have_text(translate(page, 'engineDifferent'))
        fits(page)
        assert card.evaluate('el => el.scrollWidth <= el.clientWidth')
    # A missing worker digest gives the same visible versions but no confirmed match.
    for values, expected in [
        ({'engine_comparison': 'same'}, 'engineSame'),
        ({'engine_comparison': 'unknown'}, 'engineUnknown'),
        ({'engine': None, 'engine_comparison': 'same'}, 'engineUnknown'),
        ({'engine': dict(version='1.3.0', build='system'), 'engine_comparison': 'different'}, 'engineDifferent'),
        ({'engine_comparison': 'unknown'}, 'engineUnknown'),
        ({'status': 'offline', 'engine': MAIN, 'engine_comparison': 'same'}, 'engineUnknown'),
    ]:
        node.update(values)
        page.evaluate('data => {nodeRouting=data; renderNodes()}', payload)
        pw.expect(status).to_have_text(translate(page, expected))
        if not node['engine'] or node['status'] == 'offline':
            pw.expect(engines.locator('dd').first).to_have_text(translate(page, 'unknown'))
        else:
            pw.expect(engines.locator('dd').first).to_contain_text(node['engine']['version'])
    assert not [path for path, method, _ in calls if method != 'GET']


def test_diagnostics_separate_cli_live_engine_and_firewall_rule(panel):
    page, calls = panel
    targets = {'local': {'host': 'panel.example.test', 'port': 443},
               NODE: {'host': 'node.example.test', 'port': 4444, 'name': 'Remote'}}
    report = dict(target='local', engine=MAIN, ocserv_version='1.2.4')
    page.route(BASE + '/api/diagnostics/targets', lambda r: r.fulfill(json=targets))
    page.route(BASE + '/api/diagnostics?target=*', lambda r: r.fulfill(json=report))
    settings(page)
    start, rows = page.locator('#run-diagnostics'), page.locator('#diagnostic-list')
    note = page.locator('#diagnostic-note')
    start.click()
    pw.expect(rows).to_contain_text('1.6.1 · mobile-adaptive')
    pw.expect(rows.locator('li').filter(has_text='Komut satırındaki ocserv')).to_contain_text('1.2.4')
    pw.expect(note).to_be_hidden()
    report.clear()
    report.update(target=NODE, engine=dict(version='1.3.0', build='system'), local_engine=MAIN,
                  engine_comparison='different', udp_port=4444, udp_firewall=False, udp_forwarding=True)
    page.select_option('#diagnostic-target', NODE)
    pw.expect(rows).to_be_empty()
    start.click()
    pw.expect(rows).to_contain_text('1.3.0 · Sistem paketi')
    pw.expect(rows).to_contain_text('1.6.1 · mobile-adaptive')
    pw.expect(rows).not_to_contain_text('1.2.4')
    for lang in LABELS:
        page.evaluate("code => {language = code; applyLanguage()}", lang)
        pw.expect(rows).to_contain_text(translate(page, 'engineDifferent'))
        pw.expect(note).to_contain_text('ocserv-worker')
        rule = rows.locator('li').filter(has_text='UFW')
        pw.expect(rule).to_contain_text('4444')
        pw.expect(rule).to_contain_text(translate(page, 'udpRuleMissing'))
        pw.expect(rule).not_to_contain_text('443')
        pw.expect(rule.locator('b[data-result="false"]')).to_have_count(0)
        fits(page)
    report.update(engine=None, engine_comparison='unknown', udp_firewall=None)
    start.click()
    pw.expect(rows).to_contain_text(translate(page, 'engineUnknown'))
    pw.expect(rows).not_to_contain_text('1.3.0')
    pw.expect(rule).to_contain_text(translate(page, 'unknown'))
    assert not [path for path, method, _ in calls if method != 'GET']
