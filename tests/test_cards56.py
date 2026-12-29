"""Compact tunnel cards. All requests use synthetic local responses."""
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw, tunnel_dashboard


def open_cards(page):
    policy = tunnel_dashboard(page, default='next')
    metrics = {}
    for row, timestamp, online in zip(policy['gateways'], [100, 400, 300, 200], [7, 1, 0, 0]):
        row.update(registered_at=timestamp, alias='', pinned=False, capacity=0)
        metrics[row['id']] = dict(id=row['id'], online=online, sessions=online, connected=True,
                                  phase='complete', wireguard=True, tls=True,
                                  today_bytes=250000000, month_bytes=4000000000)
    metrics['down'].update(tls=False, unlinked_sessions=2, today_bytes=None)
    metrics['fresh'].update(tls=None, today_bytes=0)
    page.route(BASE + '/api/tunnel-metrics', lambda r: r.fulfill(json={'gateways': list(metrics.values())}))
    page.evaluate('syncCustomers({force:true})')
    page.evaluate("showView('nodes')")
    page.wait_for_selector('.gateway-tls[data-status=up]', state='attached')
    return policy, metrics


def ids(page):
    return page.locator('.access-card [data-tunnel-id]').evaluate_all('rows => rows.map(el => el.dataset.tunnelId)')


def test_order_search_health_and_assigned_filter(panel):
    page, calls = panel
    _, metrics = open_cards(page)
    assert ids(page) == ['next', 'fresh', 'down', 'old']
    for key, first in [('most', 'old'), ('fewest', 'fresh'), ('online', 'old'), ('issues', 'down')]:
        page.select_option('#gateway-sort', key)
        assert ids(page)[0] == first
    assert page.evaluate('cachedState.tunnel_policy.gateways.map(g => g.id)') == ['old', 'next', 'fresh', 'down']
    top = page.locator('.access-card').first
    pw.expect(top.locator('.gateway-health')).to_have_attribute('data-status', 'up')
    pw.expect(top.locator('.gateway-tls')).to_have_attribute('data-status', 'down')
    pw.expect(top.locator('.gateway-unlinked')).to_contain_text('2')
    pw.expect(top.locator('.server-traffic b')).to_have_text(['—', '4 GB'])
    page.fill('#gateway-search', '  Fresh.EXAMPLE ')
    assert ids(page) == ['fresh']
    pw.expect(top.locator('.gateway-tls')).to_have_attribute('data-status', '')
    pw.expect(top.locator('.server-traffic b')).to_have_text(['0 GB', '4 GB'])
    page.fill('#gateway-search', 'nonexistent')
    pw.expect(page.locator('#gateway-empty')).to_be_visible()
    page.fill('#gateway-search', 'published')
    top.locator('summary').click()
    metrics['old']['today_bytes'] = 340000000
    page.evaluate('loadTunnelMetrics()')
    pw.expect(top.locator('.gateway-totals')).to_be_visible()
    top.locator('[data-assigned-gateway]').click()
    pw.expect(page.locator('#tunnel-filter')).to_have_value('old')
    page.select_option('#customer-page-size', '25')
    pw.expect(page.locator('.customer-detail')).to_have_count(12)
    assert not [path for path, method, _ in calls if method != 'GET']


def test_edit_display_and_localized_layout(panel):
    page, calls = panel
    policy, _ = open_cards(page)
    edits = []

    def save(route):
        req = route.request
        data = req.post_data_json
        edits.append((req.method, data, req.headers.get('x-csrf-token')))
        policy['gateways'][0].update({k: data[k] for k in ('alias', 'capacity', 'pinned')})
        policy['revision'] = f'rev-{len(edits)+1}'
        route.fulfill(json=policy)

    page.route(BASE + '/api/tunnel-display', save)
    page.click('[data-display-id=old]')
    form = page.locator('#gateway-display-form')
    alias, capacity, pinned = [form.locator(f'[name={field}]') for field in ('alias', 'capacity', 'pinned')]
    alias.fill('x' * 49)
    page.click('#gateway-display-save')
    pw.expect(page.locator('#gateway-display-error')).to_be_visible()
    assert not edits
    name = 'İstanbul <b>01</b> "A"'
    alias.fill(f' {name} ')
    capacity.fill('100001')
    assert not capacity.evaluate('el => el.checkValidity()')
    capacity.fill('15')
    pinned.check()
    page.click('#gateway-display-save')
    pw.expect(form).to_be_hidden()
    assert edits == [('POST', dict(gateway='old', revision='rev-1', alias=name, capacity=15, pinned=True), 'mock')]
    top = page.locator('.access-card').first
    # Pinned-first is now explicit, the default is strictly newest-first.
    assert ids(page)[-1] == 'old'
    page.select_option('#gateway-sort', 'pinned')
    pw.expect(top.locator('strong')).to_have_text(name)
    assert not top.locator('strong b').count()
    pw.expect(top.locator('.gateway-domain')).to_have_text('published.example.test')
    pw.expect(top.locator('.gateway-capacity')).to_have_attribute('data-level', 'busy')
    pw.expect(top.locator('.gateway-pin')).to_be_visible()
    assert ids(page)[0] == 'old'
    page.select_option('#gateway-sort', 'fewest')
    assert ids(page)[0] == 'fresh'
    page.fill('#gateway-search', 'istanBUL')
    assert ids(page) == ['old']
    for language in LABELS:
        page.evaluate('lang => {language = lang; applyLanguage()}', language)
        fits(page)
        assert top.evaluate('el => el.scrollWidth <= el.clientWidth')
        pw.expect(top.locator('.gateway-capacity')).to_contain_text('80')
        page.click('[data-display-id=old]')
        fits(page)
        pw.expect(alias).to_have_value(name)
        pw.expect(pinned).to_be_checked()
        page.click('#gateway-display-cancel')
        pw.expect(form).to_be_hidden()
    page.fill('#gateway-search', '')
    page.click('[data-display-id=old]')
    alias.fill('')
    capacity.fill('10')
    pinned.uncheck()
    page.click('#gateway-display-save')
    pw.expect(form).to_be_hidden()
    assert edits[-1][1] == dict(gateway='old', revision='rev-2', alias='', capacity=10, pinned=False)
    assert ids(page)[-1] == 'old'
    pw.expect(page.locator('.access-card').last.locator('.gateway-capacity')).to_have_attribute('data-level', 'full')
    assert not [path for path, method, _ in calls if method != 'GET']


def test_stale_display_edit_keeps_new_policy(panel):
    page, calls = panel
    policy, _ = open_cards(page)
    page.click('[data-display-id=old]')
    page.fill('#gateway-display-form [name=alias]', 'Stale')
    policy['revision'] = 'rev-2'
    policy['gateways'][0]['alias'] = 'Current'
    page.evaluate('syncCustomers({force:true})')
    page.click('#gateway-display-save')
    pw.expect(page.locator('#gateway-display-error')).to_have_text(page.evaluate("t('tunnel_changed')"))
    page.click('#gateway-display-cancel')
    pw.expect(page.locator('.access-card').last.locator('strong')).to_have_text('Current')
    assert not [path for path, method, _ in calls if method != 'GET']
