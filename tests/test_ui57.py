"""v1.8.57 health controls using a real mobile/desktop dashboard and isolated API."""
from test_monitor_browser53 import URL, refresh, tr
from test_quality_browser37 import set_language
from test_resilience_browser54 import visit
from test_ui55 import overview
from test_ui_browser import LABELS, browser, fits, panel, pw


def observed():
    data = overview()
    now = data['now']
    data.update(slowdown=dict(mode='observe', minutes=1440, started_at=now - 3600,
                              until=now + 82800, notify=False, windows=53, suspects=8),
                panel_watch=dict(enabled=False, at=now - 10, status='ok', action=None, action_at=None))
    group = dict(at=now - 10, serial=now - 10, online=8, active=6, eligible=5,
                 slow=4, mbps=.24, baseline=2, status='suspect')
    data['gateways'][0]['slowdown'] = group
    data['gateways'][1]['slowdown'] = dict(group, at=now - 61, mbps=666)
    data['events'][:0] = [
        dict(group, state='observed', kind='slowdown', domain=data['gateways'][0]['domain']),
        dict(at=now - 20, state='open', kind='panel_sync', affected=2, domains=[g['domain'] for g in data['gateways']]),
        dict(at=now - 30, state='resolved', kind='panel_web', reason='ok'),
    ]
    data['alerts'] = [dict(kind='panel_web', since=now - 50, reason='timeout')]
    return data


def test_observation_status_group_metrics_expiry_and_legacy(panel):
    page, calls = panel
    data = observed()
    visit(page, data)
    page.click('#settings-speed > summary')
    assert page.input_value('#slowdown-duration') == '24'
    assert page.input_value('#slowdown-unit') == '60'
    page.click('#monitor-slowdown summary')
    assert '0,60 Mbps' in page.inner_text('#monitor-slowdown')
    assert '53' in page.inner_text('#slowdown-counts') and '8' in page.inner_text('#slowdown-counts')
    rows = page.locator('#slowdown-table tbody tr')
    assert rows.first.locator('td').all_text_contents() == ['8', '6', '5', '4', '240 Kbps', '2 Mbps']
    assert rows.last.locator('td').all_text_contents() == ['—'] * 6
    for language in LABELS:
        set_language(page, language)
        assert tr(page, 'slowdownObserving') in page.inner_text('#slowdown-status')
        assert '23' in page.inner_text('#slowdown-status')
        assert tr(page, 'slowdownSuspect') in rows.first.inner_text()
        assert tr(page, 'monitorStale') in rows.last.inner_text()
        assert tr(page, 'panelTimeout') in page.text_content('#monitor-warnings')
        events = page.text_content('#monitor-events')
        for key in ('panelWeb', 'panelSync', 'slowdownSuspect', 'slowdownMedian'):
            assert tr(page, key) in events
        assert data['gateways'][1]['domain'] in events and '240 Kbps' in events
        assert page.evaluate("activityLabel('Toplu yavaşlama takibi güncellendi')") == tr(page, 'slowdownEdited')
        assert page.evaluate("activityLabel('Panel kurtarma ayarı güncellendi')") == tr(page, 'panelWatchEdited')
        assert page.evaluate("""() => [...document.querySelectorAll(
            '#vpn-health, #monitor-slowdown, #slowdown-table, #monitor-panel-watch, .slowdown-duration, #monitor-slowdown button'
        )].every(el => el.scrollWidth <= el.clientWidth + 1)""")
        fits(page)

    # A long-open page must not keep reporting fresh speeds or time remaining.
    page.evaluate("() => { healthLoadedAt -= 86400000; renderHealth() }")
    assert tr(page, 'slowdownEnded') in page.inner_text('#slowdown-status')
    assert '240 Kbps' not in rows.first.inner_text()
    data['gateways'][0]['slowdown'].update(status='<b>bad</b>', mbps=555)
    data['panel_watch'].update(action='deferred', action_at=data['now'], status='<bad>')
    data['slowdown'].update(mode='alert', notify=False)
    data['enabled'] = False
    refresh(page)
    assert tr(page, 'monitorSpeedRequires') in page.inner_text('#slowdown-status')
    assert tr(page, 'panelDeferred') in page.text_content('#panel-watch-status')
    assert '555' not in rows.first.inner_text()
    assert '<bad>' not in page.text_content('#panel-watch-status')
    del data['slowdown'], data['panel_watch']
    refresh(page)
    pw.expect(page.locator('#monitor-slowdown')).to_be_hidden()
    pw.expect(page.locator('#monitor-panel-watch')).to_be_hidden()
    assert not [path for path, method, _ in calls if method != 'GET']


def test_custom_observation_change_alert_early_off_and_reenable(panel):
    page, calls = panel
    data = observed()
    posts = []

    def submit(route):
        req = route.request
        body = req.post_data_json
        posts.append((req.method, body, req.headers.get('x-csrf-token')))
        data['slowdown'].update(body, started_at=data['now'], notify=body['mode'] == 'alert',
                                until=data['now'] + body['minutes'] * 60 if 'minutes' in body else None)
        route.fulfill(json=data)

    page.route(URL + '/slowdown', submit)
    visit(page, data)
    page.click('#settings-speed > summary')
    duration = page.locator('#slowdown-duration')
    observe = page.locator('#slowdown-observe')
    observe.click()
    pw.expect(page.locator('#action-message')).to_contain_text(tr(page, 'slowdownPrivacy'))
    page.click('#cancel-action')
    pw.expect(observe).to_be_enabled()
    page.click('#settings-notify > summary')
    page.click('#monitor-toggle')
    pw.expect(page.locator('#action-message')).to_contain_text(tr(page, 'slowdownReset'))
    page.click('#cancel-action')
    pw.expect(observe).to_be_enabled()
    page.click('#settings-speed > summary')
    for unit, invalid in [('1', '525601'), ('60', '8761'), ('1440', '366')]:
        page.select_option('#slowdown-unit', unit)
        for value in (invalid, '0', '-1', '1.5', '', '1e2'):
            duration.fill(value)
            pw.expect(observe).to_be_disabled()
            pw.expect(page.locator('#slowdown-error')).to_be_visible()
            pw.expect(page.locator('#slowdown-off')).to_be_enabled()
    assert not posts

    def change(selector, body):
        page.click(selector)
        page.click('#submit-action')
        page.wait_for_selector('#monitor-refresh:enabled')
        assert posts[-1] == ('POST', body, 'mock')

    duration.fill('365')
    change('#slowdown-observe', {'mode':'observe', 'minutes':525600})
    assert page.input_value('#slowdown-unit') == '1440'
    page.select_option('#slowdown-unit', '1')
    duration.fill('71')
    set_language(page, 'en')
    assert duration.input_value() == '71'
    change('#slowdown-observe', {'mode':'observe', 'minutes':71})
    change('#slowdown-alert', {'mode':'alert'})
    assert tr(page, 'slowdownAlerting') in page.inner_text('#slowdown-status')
    pw.expect(page.locator('#slowdown-alert')).to_be_hidden()
    data.update(enabled=False, configured=False)
    refresh(page)
    change('#slowdown-off', {'mode':'off'})
    pw.expect(page.locator('#slowdown-table')).to_be_hidden()
    pw.expect(page.locator('#slowdown-off')).to_be_hidden()
    page.select_option('#slowdown-unit', '60')
    duration.fill('24')
    change('#slowdown-observe', {'mode':'observe', 'minutes':1440})
    change('#slowdown-off', {'mode':'off'})
    assert len(posts) == 6
    assert tr(page, 'monitorOff') == page.text_content('#monitor-recovery-status')
    assert not [path for path, method, _ in calls if method != 'GET']


def test_panel_watch_opt_in_cancel_and_confirm_is_independent_of_vpn(panel):
    page, calls = panel
    data = observed()
    data.update(enabled=False, configured=False)
    posts = []

    def submit(route):
        req = route.request
        posts.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        data['panel_watch'].update(req.post_data_json)
        route.fulfill(json=data)

    page.route(URL + '/panel-watch', submit)
    visit(page, data)
    page.click('#settings-advanced > summary')
    toggle = page.locator('#panel-watch-toggle')
    toggle.click()
    pw.expect(page.locator('#action-message')).to_have_text(tr(page, 'panelWatchHint'))
    page.click('#cancel-action')
    assert not posts
    for enabled in (True, False):
        toggle.click()
        page.click('#submit-action')
        pw.expect(toggle).to_have_text(tr(page, 'panelWatchOff' if enabled else 'panelWatchOn'))
        assert posts[-1] == ('POST', {'enabled':enabled}, 'mock')
        assert tr(page, 'monitorOff') == page.text_content('#monitor-recovery-status')
        assert tr(page, 'slowdownObserving') in page.text_content('#slowdown-status')
    assert len(posts) == 2
    assert not [path for path, method, _ in calls if method != 'GET']
