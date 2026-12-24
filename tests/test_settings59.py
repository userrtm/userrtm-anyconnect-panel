"""Offline v1.8.59 settings and navigation on a touch screen and desktop."""
from test_monitor_browser53 import URL, tr
from test_quality_browser37 import set_language
from test_ui58 import dashboard58
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def go(page, name):
    page.click('#panel-menu > summary')
    page.click('a[href="#' + name + '"]')


def test_settings_directory_keyboard_search_status_and_scope(panel):
    page, calls = panel
    data = dashboard58()
    data['slowdown'].update(until=data['now'] + 719 * 3600 + 300, minutes=43200)
    reads = []
    page.route(URL, lambda r: reads.append(r.request.method) or r.fulfill(json=data))
    page.goto(BASE + '/#settings')
    groups = page.locator('#settings-groups > details')
    opened = page.locator('#settings-groups > details[open]')
    pw.expect(groups).to_have_count(8)
    pw.expect(opened).to_have_count(0)
    search = page.locator('#settings-search')
    pw.expect(page.locator('#settings-speed > summary')).to_contain_text('29 gün 23 sa')
    search.fill('panel.example.test')
    pw.expect(page.locator('#settings-empty')).to_be_visible()
    search.fill('HIZ takibi')
    pw.expect(page.locator('#settings-speed')).to_be_visible()
    pw.expect(page.locator('#settings-update')).to_be_hidden()
    search.press('Enter')
    pw.expect(opened).to_have_id('settings-speed')
    pw.expect(search).to_have_value('')
    status = page.locator('#slowdown-status')
    pw.expect(status).to_contain_text(page.evaluate('n => healthDate(n)', data['slowdown']['until']))
    for language in LABELS:
        set_language(page, language)
        pw.expect(search).to_have_accessible_name(tr(page, 'findSetting'))
        pw.expect(status).to_contain_text(tr(page, 'slowdownSilent'))
        pw.expect(status).to_contain_text(tr(page, 'slowdownUntil'))
        search.fill(tr(page, 'monitorDevicesAlerts'))
        pw.expect(page.locator('#settings-notify')).to_be_visible()
        search.clear()
        for key in ('settings-notify', 'settings-advanced', 'settings-speed'):
            page.click('#' + key + ' > summary')
            pw.expect(opened).to_have_count(1)
            pw.expect(opened).to_have_id(key)
            pw.expect(page.locator('#monitor-refresh')).to_be_visible()
            fits(page)
    assert reads == ['GET']
    assert not [path for path, method, _ in calls if method != 'GET']


def test_device_limit_notification_is_separate_and_opt_in(panel):
    page, calls = panel
    data = dashboard58()
    data.update(enabled=True, devices_enabled=False)
    event = dict(kind='devices', state='reminder', count=7, at=data['now'] - 4)
    data['events'].insert(0, event)
    data['alerts'].append(event)
    posts = []

    def submit(route):
        req = route.request
        posts.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        data['devices_enabled'] = req.post_data_json['enabled']
        route.fulfill(json=data)

    page.route(URL, lambda r: r.fulfill(json=data))
    page.route(URL + '/devices', submit)
    dashboard(page)
    go(page, 'overview')
    pw.expect(page.locator('#overview-alerts')).to_have_text('1')
    page.click('#overview-alerts')
    pw.expect(page.locator('#monitor-warnings li')).to_have_count(1)
    pw.expect(page.locator('#monitor-events li').first).to_contain_text(tr(page, 'monitorDevicesAlerts') + ' · 7')
    page.click('#settings-notify > summary')
    toggle = page.locator('#monitor-devices-toggle')
    toggle.click()
    pw.expect(page.locator('#action-message')).to_have_text(tr(page, 'monitorDevicesHint'))
    page.click('#cancel-action')
    assert not posts
    for enabled in (True, False):
        toggle.click()
        page.click('#submit-action')
        pw.expect(toggle).to_have_text(tr(page, 'monitorDevicesOff' if enabled else 'monitorDevicesOn'))
        assert posts[-1] == ('POST', {'enabled':enabled}, 'mock')
        pw.expect(page.locator('#monitor-toggle')).to_have_text(tr(page, 'monitorDisable'))
    assert len(posts) == 2
    assert not [path for path, method, _ in calls if method != 'GET']


def test_overview_shortcuts_and_stale_sensor(panel):
    page, _ = panel
    data = dashboard58()
    page.route(URL, lambda r: r.fulfill(json=data))
    dashboard(page)
    go(page, 'overview')
    pw.expect(page.locator('#overview-problems')).to_have_text('2')
    pw.expect(page.locator('#user-count')).to_have_text('25')
    pw.expect(page.locator('#metric-online')).to_have_text('2')
    for selector, target in [('#overview-problems', '#monitor-gateways'),
                             ('.metric-key-speed', '#slowdown-status'),
                             ('#overview-backup', '#backup-summary')]:
        page.click(selector)
        pw.expect(page.locator(target)).to_be_visible()
        go(page, 'overview')
    for selector, target in [('#overview-today','expiry1'), ('#overview-expired','expired'),
                             ('#metric-online','online'), ('#user-count','all')]:
        page.click(selector)
        pw.expect(page.locator('#customer-filter')).to_be_visible()
        pw.expect(page.locator('#customer-filter')).to_have_value(target)
        go(page, 'overview')
    page.evaluate('() => { healthLoadedAt -= 181000; renderHealth() }')
    pw.expect(page.locator('#overview-problems')).to_have_text('—')
    pw.expect(page.locator('#overview-alerts')).to_have_text('—')
    fits(page)
