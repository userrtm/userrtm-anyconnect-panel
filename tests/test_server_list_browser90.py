"""One chronological server list, using only local synthetic dashboard data."""
import time

from test_ui_browser import BASE, LABELS, browser, fits, panel, pw, tunnel_dashboard


def open_servers(page, extra=0):
    now = int(time.time())
    policy = tunnel_dashboard(page, 'old')
    del policy['gateways'][1:]
    policy['gateways'][0].update(alias='Zenvigo 1', count=9, capacity=10, registered_at=now - 3600)
    east = dict(id='a'*24, name='İstanbul 8', host='north.example.test', port=443,
                registered_at=now - 60, status='ready', online=3, count=12, telemetry=dict(sessions=4),
                capacity=dict(used=4, limit=50, at=now))
    west = dict(east, id='b'*24, name='Amsterdam 7', host='west.example.test', port=443,
                registered_at=now - 86400, online=1, count=4, pinned=True, capacity=dict(used=4, limit=50, at=now-80))
    old = dict(west, id='c'*24, name='Legacy', host='legacy.example.test', pinned=False,
               registered_at=None, last_seen=now)
    nodes = [old, west, east] + [dict(west, name=f'Deployment {i}', host=f'server-{i}.example.test',
                id=f'{i:024x}', registered_at=now-90000-i, pinned=False) for i in range(extra)]
    metrics = [dict(id='old', online=8, sessions=9, connected=True, phase='complete', wireguard=True, tls=True)]
    page.route(BASE + '/api/tunnel-metrics', lambda r: r.fulfill(json={'gateways': metrics}))
    page.route(BASE + '/api/nodes', lambda r: r.fulfill(json=dict(nodes=nodes, active='local', measured_at=now)))
    page.evaluate("load()")
    page.evaluate("async () => {showView('nodes'); await loadNodes()}")
    pw.expect(page.locator('#server-count')).to_have_text(str(4 + extra))
    return east, west, nodes


def names(page):
    return page.locator('#tunnel-access-list .gateway-title strong').all_text_contents()


def test_single_list_by_registration_not_last_seen_and_common_filters(panel):
    page, calls = panel
    east, west, nodes = open_servers(page)
    expected = [east['name'], 'Zenvigo 1', west['name'], 'Legacy']
    assert names(page) == expected
    pw.expect(page.locator('#nodes [role=tab]')).to_have_count(0)
    pw.expect(page.locator('#nodes .server-type')).to_have_text(['Node', 'Tünel', 'Node', 'Node'])
    pw.expect(page.locator('.server-time')).to_have_count(3)
    pw.expect(page.locator('.server-tools .gateway-capacity')).to_have_text(['Oturum 4 / 50 %8', 'Müşteri hedefi 9 / 10 %90'])
    pw.expect(page.locator('.node-card .gateway-domain').first).to_have_text(east['host'])
    pw.expect(page.locator('.access-card .gateway-domain')).to_have_text('published.example.test')
    for query, matches in [('istanbul', expected[:1]), (' Published.Example ', expected[1:2]),
                           ('west.', expected[2:3]), ('legacy', ['Legacy']), ('none', []), ('', expected)]:
        page.fill('#gateway-search', query)
        assert names(page) == matches
        assert page.is_visible('#gateway-empty') == (not matches)
    for mode, first in [('pinned', west['name']), ('online', 'Zenvigo 1'), ('most', east['name']),
                        ('fewest', west['name']), ('recent', east['name'])]:
        page.select_option('#gateway-sort', mode)
        assert names(page)[0] == first
    assert page.evaluate('nodeRouting.nodes.map(item => item.id)') == [node['id'] for node in nodes]
    east_summary = page.locator('.node-tools summary').first
    pw.expect(page.locator('.node-main-actions').first).to_be_hidden()
    east_summary.focus()
    page.keyboard.press('Enter')
    pw.expect(page.locator('.node-main-actions').first).to_be_visible()
    page.evaluate("() => {nodeRouting.nodes[2].online=0; renderNodes()}")
    pw.expect(east_summary).to_be_focused()
    pw.expect(page.locator('.node-main-actions').first).to_be_visible()
    page.keyboard.press('Enter')
    pw.expect(page.locator('.node-main-actions').first).to_be_hidden()
    for lang in LABELS:
        page.evaluate('code => {language = code; applyLanguage()}', lang)
        fits(page)
        assert names(page) == expected
        assert page.locator('#tunnel-access-list article').evaluate_all(
            'cards=>cards.every(card=>card.scrollWidth<=card.clientWidth)')
    assert all(method == 'GET' for _, method, _ in calls)


def test_paging_is_shared_and_search_includes_hidden_servers(panel):
    page, calls = panel
    east, _, _ = open_servers(page, extra=11)
    assert len(names(page)) == 12
    pw.expect(page.locator('#server-range')).to_have_text('1–12 / 15')
    page.click('#server-next')
    pw.expect(page.locator('#access-heading')).to_be_focused()
    assert names(page) == ['Deployment 9', 'Deployment 10', 'Legacy']
    pw.expect(page.locator('#server-next')).to_be_disabled()
    page.fill('#gateway-search', 'north')
    assert names(page) == [east['name']]
    pw.expect(page.locator('#server-pages')).to_be_hidden()
    page.fill('#gateway-search', '')
    assert names(page)[0] == east['name']
    page.click('#server-next')
    page.click('#server-prev')
    pw.expect(page.locator('#server-prev')).to_be_disabled()
    assert len(names(page)) == 12
    page.fill('#gateway-search', 'Deployment 10')
    assert names(page) == ['Deployment 10']
    fits(page)
    assert all(method == 'GET' for _, method, _ in calls)


def test_stale_capacity_is_hidden_and_unverified_gateway_is_neutral(panel):
    page, calls = panel
    open_servers(page)
    pw.expect(page.locator('.access-card .status-dot.online')).to_have_count(1)
    pw.expect(page.locator('.node-card .gateway-capacity')).to_have_count(1)
    page.evaluate("""() => {
      tunnelMetrics.clear();
      fleetReadAt = performance.now() - 70000;
      renderNodes();
    }""")
    pw.expect(page.locator('.access-card .status-dot.unconfirmed')).to_have_count(1)
    pw.expect(page.locator('.node-card .gateway-capacity')).to_have_count(0)
    pw.expect(page.locator('.access-card .gateway-capacity')).to_have_count(1)
    assert all(method == 'GET' for _, method, _ in calls)
