"""v1.8.55 on the real dashboard, with isolated API responses and a touch viewport."""
from test_monitor_browser53 import URL, refresh, tr
from test_quality_browser37 import set_language
from test_resilience_browser54 import sample, visit
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw, show_customer_info


def overview():
    data = sample()
    now = data['now']
    data.update(speed_enabled=False, capacity=dict(remaining=86, peak_24h=39, predicted_30m=24, level='normal', samples=49))
    data['gateways'][0].update(
        delay=dict(slow_count=1, peak_ms=6250, last_at=now - 280, reason='retry'),
        traffic=dict(day_bytes=2280000000, month_bytes=40050000000, day_seconds=1800, month_seconds=432000))
    data['gateways'][1].update(
        delay=dict(slow_count=2, peak_ms=None, last_at=now - 20, reason='local_tls'),
        traffic=dict(day_bytes=None, month_bytes=500, day_seconds=0, month_seconds=18))
    data['standby'].update(armed=True, verify=dict(at=now - 60, ok=True, automatic=True, created_at=now - 61))
    data['events'][0]['kind'] = 'speed'
    return data


def test_health_evidence_forecast_encrypted_copy_and_utc_volumes(panel):
    page, calls = panel
    data = overview()
    visit(page, data)
    forecast = page.locator('#monitor-forecast dd')
    assert forecast.all_text_contents() == ['86', '39', '24', '49']
    assert page.locator('#monitor-load-bar').evaluate('el => el.value') == 14
    totals = page.locator('.monitor-volume dt + dd')
    assert totals.all_text_contents() == ['2,28 GB', '40,05 GB', '—', '<0,01 GB']
    assert page.locator('.monitor-volume small').first.inner_text().endswith('30 dk')
    assert 'UTC' in page.inner_text('#monitor-volume-hint')
    for language in LABELS:
        set_language(page, language)
        assert tr(page, 'monitorSpeedDrop') in page.inner_text('#monitor-events')
        assert tr(page, 'monitorSpeedOn') == page.text_content('#monitor-speed-toggle')
        assert tr(page, 'monitorLoadNormal') in page.inner_text('#monitor-load')
        assert tr(page, 'monitorDelayRetry') in page.locator('.monitor-delay').first.inner_text()
        assert tr(page, 'monitorDelayLocal') in page.locator('.monitor-delay').last.inner_text()
        assert tr(page, 'backupAutoKind') in page.text_content('#monitor-verify-status')
        assert tr(page, 'monitorVerifyNote') == page.text_content('#monitor-verify-note')
        assert page.evaluate("""() => [...document.querySelectorAll(
          '#vpn-health, #monitor-outlook, .monitor-volume, .monitor-delay, #monitor-speed'
        )].every(el => el.scrollWidth <= el.clientWidth + 1)""")
        fits(page)
    assert totals.first.inner_text() == '2.28 GB'
    data['standby']['verify']['ok'] = False
    data['capacity'].update(level='critical', remaining=0, predicted_30m=None)
    data['gateways'][0]['delay']['reason'] = '<img src=x>'
    data['gateways'][1]['traffic'].update(month_bytes=0, month_seconds=1000)
    refresh(page)
    assert tr(page, 'monitorPreviousCopy') in page.text_content('#monitor-verify-status')
    assert tr(page, 'monitorDelayUnknown') in page.inner_text('#monitor-gateways')
    assert '<img' not in page.inner_text('#monitor-gateways')
    assert totals.last.inner_text() == '0 GB'
    assert forecast.all_text_contents() == ['0', '39', '—', '49']
    assert page.get_attribute('#monitor-load', 'data-tone') == 'bad'
    data['last_sample'] = data['now'] - 300
    data['capacity'].update(predicted_30m=100)
    refresh(page)
    pw.expect(page.locator('#monitor-load-bar')).to_be_hidden()
    assert tr(page, 'monitorStale') == page.inner_text('#monitor-load')
    assert forecast.all_text_contents() == ['—', '39', '—', '49']
    assert not [path for path, method, _ in calls if method != 'GET']


def test_speed_telegram_alert_is_opt_in_and_independent_from_recovery(panel):
    page, calls = panel
    data = overview()
    data['enabled'] = False
    visit(page, data)
    page.click('#settings-notify > summary')
    button = page.locator('#monitor-speed-toggle')
    pw.expect(button).to_be_disabled()
    assert tr(page,'monitorSpeedRequires') == page.inner_text('#monitor-speed-status')
    data['enabled'] = True
    refresh(page)
    posts = []

    def submit(route):
        req = route.request
        posts.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        data['speed_enabled'] = req.post_data_json['enabled']
        route.fulfill(json=data)

    page.route(URL + '/speed', submit)
    button.click()
    pw.expect(page.locator('#action-message')).to_have_text(tr(page, 'monitorSpeedConfirm'))
    page.click('#cancel-action')
    pw.expect(button).to_be_enabled()
    assert not posts
    button.click()
    page.click('#submit-action')
    pw.expect(button).to_have_text(tr(page, 'monitorSpeedOff'))
    assert tr(page, 'monitorOn') == page.inner_text('#monitor-speed-status')
    page.click('#monitor-toggle')
    pw.expect(page.locator('#action-message')).to_contain_text(tr(page, 'monitorSpeedReset'))
    page.click('#cancel-action')
    button.click()
    pw.expect(page.locator('#action-message')).to_have_text(tr(page, 'monitorSpeedStop'))
    page.click('#submit-action')
    pw.expect(button).to_have_text(tr(page, 'monitorSpeedOn'))
    assert tr(page, 'monitorOff') == page.text_content('#monitor-recovery-status')
    assert tr(page, 'monitorDisable') == page.inner_text('#monitor-toggle')
    assert posts == [('POST', {'enabled': True}, 'mock'), ('POST', {'enabled': False}, 'mock')]
    assert not [path for path, method, _ in calls if method != 'GET']


DISCONNECTS = BASE + '/api/users/member00/disconnects'


def test_customer_history_private_on_demand_and_safe_codes(panel):
    page, calls = panel
    requests = []
    events = [dict(at=1700000000 - index, duration=78, reason=reason)
              for index, reason in enumerate(['network', 'timeout', 'idle', 'shutdown', '<script>', 'user'])]
    data = dict(events=events, available=True)

    def history(route):
        req = route.request
        requests.append((req.url, req.method, req.headers.get('x-customer-ref')))
        route.fulfill(json=data)

    page.route(DISCONNECTS + '*', history)
    dashboard(page)
    row = page.locator('details[data-user=member00]')
    button = row.locator('.disconnect-toggle')
    box = row.locator('.disconnect-history')
    row.locator('summary').click()
    show_customer_info(row)
    assert not requests
    for language in LABELS:
        set_language(page, language)
        button.click()
        pw.expect(box.locator('li')).to_have_count(5)
        for key in ['disconnectNetwork','disconnectTimeout','disconnectIdle','disconnectShutdown','monitorDelayUnknown']:
            assert tr(page, key) in box.inner_text()
        assert '<script>' not in box.inner_text() and tr(page, 'disconnectUser') not in box.inner_text()
        assert requests[-1] == (DISCONNECTS, 'GET', '0'*43)
        button.click()
        pw.expect(box).to_be_hidden()
        assert not box.text_content()
        fits(page)
    data['events'] = []
    button.click()
    pw.expect(box).to_have_text(tr(page, 'disconnectNone'))
    button.click()
    data['available'] = False
    button.click()
    pw.expect(box).to_have_text(tr(page, 'disconnectMissing'))
    row.locator('summary').click()
    pw.expect(row.locator('.disconnect-history:not(:empty)')).to_have_count(0)
    assert not [path for path, method, _ in calls if method != 'GET']


def test_reopening_or_replacing_customer_ignores_late_disconnects(panel):
    page, _ = panel
    dashboard(page)
    pending = []
    def hold(route):
        pending.append(route)
        page.evaluate('n => document.documentElement.dataset.pendingDisconnects = n', len(pending))

    page.route(DISCONNECTS, hold)
    row = page.locator('details[data-user=member00]')
    button = row.locator('.disconnect-toggle')
    box = row.locator('.disconnect-history')
    row.locator('summary').click()
    show_customer_info(row)
    for i in range(2):
        with page.expect_request(DISCONNECTS):
            button.click()
        pw.expect(page.locator('html')).to_have_attribute('data-pending-disconnects', str(i + 1))
        pw.expect(box).to_have_text(tr(page, 'loading'))
        if i == 0:
            button.click()
    assert len(pending) == 2
    reply = dict(events=[dict(at=1700000000, reason='network')], available=True)
    pending[1].fulfill(json=dict(events=[], available=True))
    pw.expect(box).to_have_text(tr(page, 'disconnectNone'))
    pending[0].fulfill(json=reply)
    pw.expect(box).to_have_text(tr(page, 'disconnectNone'))
    button.click()
    with page.expect_request(DISCONNECTS):
        button.click()
    pw.expect(page.locator('html')).to_have_attribute('data-pending-disconnects', '3')
    pw.expect(box).to_have_text(tr(page, 'loading'))
    page.evaluate("""() => {
        const users = cachedState.users.map(u => u.username !== 'member00' ? u : {...u,profile_token:'x'.repeat(43)});
        renderState({...cachedState,users});
    }""")
    pending[2].fulfill(json=reply)
    row.locator('summary').click()
    show_customer_info(row)
    pw.expect(box).to_be_empty()
    pw.expect(box).to_be_hidden()


def test_subscription_notifications_confirm_destination_and_stay_independent(panel):
    page, calls = panel
    data = overview()
    data.update(enabled=False, accounts_enabled=False)
    data['events'].insert(0, dict(kind='expiring', at=data['now'], accounts=23, state='reminder', domain=None))
    visit(page, data)
    page.click('#settings-notify > summary')
    button = page.locator('#monitor-accounts-toggle')
    pw.expect(button).to_be_disabled()
    for language in LABELS:
        set_language(page, language)
        assert tr(page, 'monitorExpiring') + ' · 23' in page.text_content('#monitor-events')
        assert tr(page, 'monitorAccountsOn') == button.inner_text()
        fits(page)
    data['enabled'] = True
    refresh(page)
    posts = []

    def submit(route):
        req = route.request
        posts.append(req.post_data_json)
        data['accounts_enabled'] = req.post_data_json['enabled']
        route.fulfill(json=data)

    page.route(URL + '/accounts', submit)
    button.click()
    pw.expect(page.locator('#action-message')).to_have_text(tr(page, 'monitorAccountsHint'))
    page.click('#cancel-action')
    assert not posts
    button.click()
    page.click('#submit-action')
    pw.expect(button).to_have_text(tr(page, 'monitorAccountsOff'))
    assert posts == [{'enabled': True}]
    assert tr(page, 'monitorOff') == page.text_content('#monitor-recovery-status')
    assert tr(page, 'monitorOff') == page.inner_text('#monitor-speed-status')
