"""Synthetic, read-only Node indicators in Chromium on phone and desktop."""
import time

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def test_node_capacity_listener_and_login_indicators(panel):
    page, calls = panel
    now = int(time.time())
    sample = dict(at=now, since=now-120, used=11, peak=23, limit=253, samples=4, spare=230, free=242)
    node = dict(id='b'*24, host='north.example.test', name='North', status='ready',
                port=443, last_seen=now, capacity=sample, client_limit=1024, pool_slots=253,
                capacity_basis='pool', listeners={'tcp': True, 'udp': True},
                login_form='single_oneconnect_split', engine=dict(version='1.6.1', build='mobile-recovery'))
    data = dict(measured_at=now, nodes=[node], active='local', standby='')
    page.route(BASE+'/api/nodes', lambda r: r.fulfill(json=data))
    dashboard(page)
    page.evaluate("showView('nodes')")
    card = page.locator('.node-card')
    card.locator('.node-tools summary').click()
    page.click('#fleet81 summary')
    row = page.locator('.fleet-row').last
    def draw(**changes):
        node.update(changes)
        page.evaluate('data => {nodeRouting=data; renderNodes()}', data)
    assert '11 / 253' in row.inner_text() and '230' in row.inner_text() and '242' in row.inner_text()
    assert '1024' in card.inner_text() and '242' in card.inner_text()
    assert card.locator('.status-dot.online').count() == 1
    assert card.locator('[data-node-align]').count() == 0
    translated = set()
    for lang in LABELS:
        page.evaluate('l=>{language=l; applyLanguage()}', lang)
        prompt = card.locator('.node-form-status').inner_text()
        assert 'OneConnect' in prompt and 'Cisco' in prompt and 'OpenConnect' in prompt
        translated.add(prompt)
        fits(page)
        assert card.evaluate('el => el.scrollWidth <= el.clientWidth')
    assert len(translated) == len(LABELS)
    page.evaluate("() => {language='tr'; applyLanguage()}")
    draw(status='vpn', listeners=dict(tcp=True, udp=False))
    assert 'Yalnız TCP' in card.inner_text() and 'Hazır' not in card.inner_text()
    assert '242' not in row.inner_text() and '230' not in row.inner_text()
    draw(listeners=dict(tcp=True, udp=None))
    assert 'Yalnız TCP' not in card.inner_text() and 'UDP' in card.inner_text()
    draw(status='ready', capacity_basis='configured', pool_slots=None,
         capacity=dict(sample, limit=1024, spare=1001, free=None),
         listeners=dict(tcp=None, udp=None), login_form='unknown')
    assert '1001' not in row.inner_text() and '1024' in row.inner_text()
    assert 'Hazır' not in card.inner_text() and card.locator('.status-dot.online').count() == 0
    assert card.locator('.gateway-capacity').count() == 0
    assert 'OneConnect' not in card.locator('.node-form-status').inner_text()
    draw(login_form='split', engine=dict(version='1.3.0', build='system'), legacy_prompt=True)
    assert 'ayrı' in card.locator('.node-form-status').inner_text().lower()
    draw(listeners=dict(tcp=True, udp=True), capacity=sample, pool_slots=253, capacity_basis='pool')
    page.evaluate('() => {fleetReadAt=performance.now()-70000; renderNodes()}')
    assert '242' not in row.inner_text() and '230' not in row.inner_text()
    assert 'Hazır' not in card.inner_text() and card.locator('.status-dot.online').count() == 0
    assert 'ayrı' not in card.locator('.node-form-status').inner_text().lower()
    assert all(method == 'GET' for _, method, _ in calls)
