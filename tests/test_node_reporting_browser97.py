"""Offline responsive fleet and agent review with synthetic node reports."""
import time

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def test_expired_review_old_agent_and_confirmed_faults(panel):
    page, calls = panel
    now = int(time.time())
    sample = dict(at=now, since=now-120, used=11, peak=23, limit=253, samples=4, spare=230, free=242)
    change = dict(id='f'*24, host='north.example.test', ip='8.8.8.8', action='replace', status='expired')
    node = dict(id='b'*24, host=change['host'], name='North', status='ready', change=change, version='1.8.96',
                node_revision='a'*64, port=443, last_seen=now, capacity=sample, client_limit=1024, pool_slots=253,
                capacity_basis='pool', listeners={'tcp': True, 'udp': True})
    data = dict(measured_at=now, nodes=[node], active='local', standby='')
    page.route(BASE+'/api/nodes', lambda r: r.fulfill(json=data))
    page.route(BASE+'/api/update*', lambda r: r.fulfill(json=dict(current='1.8.97', latest='1.8.97')))
    dashboard(page)
    page.evaluate("showView('nodes')")
    card = page.locator('.node-card')
    card.locator('.node-tools summary').click()
    page.click('#fleet81 summary')
    row = page.locator('.fleet-row').last
    def draw(**changes):
        node.update(changes)
        page.evaluate('d => {nodeRouting=d; fleetReadAt=performance.now(); renderNodes()}', data)
    assert '11 / 253' in row.inner_text() and '242' in row.inner_text()
    assert card.locator('[data-node-setup]').count() == 1
    assert card.locator('.gateway-capacity').count() == 1
    assert card.locator('[data-move-node]').count() == 1
    draw(change=dict(change, status='ready'))
    assert '11 / 253' not in row.inner_text() and card.locator('.gateway-capacity').count() == 0
    assert card.locator('[data-move-node]').count() == 0
    draw(change=change, capacity=dict(sample, at=now-1))
    assert '11 / 253' not in row.inner_text()
    draw(change=None, version='1.8.95', capacity_basis='configured', pool_slots=None, listeners=dict(udp=True),
         update=dict(phase='failed', version='1.8.94'))
    assert card.locator('.node-update-status[data-phase="historical"]').count() == 1
    translations = set()
    for lang in LABELS:
        page.evaluate('l=>{language=l; applyLanguage()}', lang)
        help_text = card.locator('.node-report-help').inner_text()
        assert 'TCP/UDP' in help_text and 'IPv4' in help_text
        assert '1024' in row.inner_text() and '242' not in row.inner_text()
        assert page.evaluate("t('nodePoolUnknown')") in row.inner_text()
        assert page.evaluate("t('nodeLimitedReport')") in row.inner_text()
        assert card.locator('.status-dot.online').count() == 0
        translations.add(help_text)
        fits(page)
        assert card.evaluate('el => el.scrollWidth <= el.clientWidth')
    assert len(translations) == 4
    draw(status='vpn', update=dict(phase='failed', version='1.8.95'))
    assert card.locator('.node-update-status[data-phase="failed"]').count() == 1
    assert card.locator('.node-report-help').count() == 0
    assert page.evaluate("t('nodeVpn')") in row.inner_text()
    draw(listeners=dict(tcp=True, udp=False))
    assert page.evaluate("t('nodeOnlyTcp')") in row.inner_text()
    draw(status='ready', version='1.8.96', listeners=dict(tcp=True, udp=True), capacity_basis='unknown')
    assert card.locator('.node-report-help').count() == 0
    assert page.evaluate("t('nodePoolUnknown')") in row.inner_text()
    draw(last_seen=now-66, version='1.8.95', listeners=dict(udp=True))
    assert '1024' not in row.inner_text() and card.locator('.node-report-help').count() == 0
    assert all(method == 'GET' for _, method, _ in calls)


def test_update_dialog_cannot_queue_after_node_replacement(panel):
    page, calls = panel
    node = dict(id='b'*24, host='north.example.test', name='North', status='ready', version='1.8.95',
                node_revision='a'*64, port=443, last_seen=int(time.time()), listeners=dict(udp=True))
    data = dict(nodes=[node], active='local', standby='')
    page.route(BASE+'/api/nodes', lambda r: r.fulfill(json=data))
    page.route(BASE+'/api/update*', lambda r: r.fulfill(json=dict(current='1.8.97',latest='1.8.97')))
    dashboard(page)
    page.evaluate("showView('nodes')")
    page.evaluate('refreshUpdate(true,false)')
    page.click('.node-card .node-tools summary')
    page.click('[data-node-update]')
    node.update(node_revision='c'*64)
    page.evaluate('d=>{nodeRouting=d; renderNodes()}', data)
    with page.expect_response('**/api/nodes'):
        page.click('#submit-action')
    assert all(method == 'GET' for _, method, _ in calls)
    page.click('[data-node-update]')
    with page.expect_response('**/api/nodes/*/update'):
        page.click('#submit-action')
    assert [body for path, method, body in calls if method == 'POST' and path.endswith('/update')] == [
        dict(version='1.8.97', node_revision='c'*64)]
