"""Offline v1.8.54 checks against the real settings view in touch and desktop layouts."""
from test_monitor_browser53 import URL, open_health, refresh, report, tr
from test_quality_browser37 import settings, set_language
from test_ui_browser import LABELS, browser, fits, panel, pw


def sample():
    data = report()
    now = data['now']
    data.update(enabled=True, test=None, recovery=dict(enabled=False, at=None, status=None),
                standby=dict(last_backup_at=now - 3600, encrypted=True, interval_hours=5, hub=True,
                             armed=False, verify=None))
    first, other = data['gateways']
    hour = now - now % 3600
    history = [
        dict(at=hour - 168*3600, checks=1, ms=9999),
        dict(at=hour - 167*3600, checks=2, failures=0, ms=150, rx_mbps=1, tx_mbps=0, loss_pct=0),
        dict(at=hour - 10800, checks=0, failures=0, ms=None, rx_mbps=2),
        dict(at=hour - 7200, checks=1, failures=1, ms=None, rx_mbps=3, tx_mbps=None, loss_pct=None),
        dict(at=hour, checks=5, failures=0, ms=65, rx_mbps=18.5, tx_mbps=0.1, loss_pct=2),
        dict(at=hour + 3600, checks=1, ms=7777),
    ]
    first.update(rate_at=now - 30, loss_at=now - 45, rx_mbps=18.5, tx_mbps=0.1, loss_pct=2, history=history)
    other.update(rate_at=now - 200, loss_at=None, rx_mbps=666, tx_mbps=777, loss_pct=None, history=[])
    return data


def visit(page, data):
    page.route(URL, lambda route: route.fulfill(json=data))
    settings(page)
    open_health(page)


def test_seven_day_chart_respects_gaps_bounds_language_and_stale_samples(panel):
    page, calls = panel
    data = sample()
    visit(page, data)
    now = page.locator('#monitor-gateways li').first
    pw.expect(now).to_contain_text('100 Kbps')
    pw.expect(now).to_contain_text('2%')
    assert '666' not in page.inner_text('#monitor-gateways')
    assert '777' not in page.inner_text('#monitor-gateways')
    pw.expect(page.locator('#monitor-peak')).to_contain_text('150 ms')
    pw.expect(page.locator('#monitor-value')).to_contain_text('65 ms')
    bar_path = page.get_attribute('#monitor-bars', 'd')
    assert bar_path.count('M') == 2 and 'NaN' not in bar_path
    slider = page.locator('#monitor-hour')
    slider.press('ArrowLeft')
    pw.expect(page.locator('#monitor-value')).to_contain_text(tr(page, 'monitorGap'))
    slider.press('ArrowLeft')
    pw.expect(page.locator('#monitor-value')).to_contain_text(tr(page, 'monitorGap'))
    page.select_option('#monitor-metric', 'failures')
    pw.expect(page.locator('#monitor-value')).to_contain_text('· 1')
    assert page.get_attribute('#monitor-bars', 'd').count('M') == 3
    page.select_option('#monitor-metric', 'loss_pct')
    slider.press('Home')
    pw.expect(page.locator('#monitor-value')).to_contain_text('· 0%')
    assert '0%' in slider.get_attribute('aria-valuetext')
    page.click('#monitor-graph')
    pw.expect(page.locator('#monitor-value')).to_contain_text(tr(page, 'monitorGap'))
    slider.press('End')
    page.select_option('#monitor-metric', 'rx_mbps')
    for lang in LABELS:
        set_language(page, lang)
        assert page.input_value('#monitor-metric') == 'rx_mbps'
        assert 'Mbps' in page.inner_text('#monitor-value')
        assert page.inner_text('#monitor-chart-title') == tr(page, 'monitorPerformance')
        assert tr(page, 'monitorUnarmed') in page.text_content('#monitor-standby-status')
        assert tr(page, 'backup5h') in page.text_content('#monitor-standby-backup')
        assert page.evaluate("document.querySelector('#vpn-health').scrollWidth <= document.querySelector('#vpn-health').clientWidth")
        fits(page)
    page.select_option('#monitor-metric', 'tx_mbps')
    pw.expect(page.locator('#monitor-value')).to_contain_text('100 Kbps')
    page.select_option('#monitor-domain', data['gateways'][1]['domain'])
    pw.expect(page.locator('#monitor-plot')).to_be_hidden()
    pw.expect(page.locator('#monitor-empty')).to_be_visible()
    data['gateways'][0].update(rate_at=data['now'] - 300, loss_at=data['now'] + 10)
    refresh(page)
    assert 'Kbps' not in now.inner_text() and '2%' not in now.inner_text()
    assert not [path for path, method, _ in calls if method != 'GET']


def test_recovery_requires_confirmation_and_preserves_backup_and_telegram(panel):
    page, calls = panel
    data = sample()
    actions = []
    visit(page, data)

    def toggle(route):
        req = route.request
        actions.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        data['recovery'].update(enabled=req.post_data_json['enabled'], at=data['now'], status='blocked')
        route.fulfill(json=data)

    page.route(URL + '/recovery', toggle)
    page.click('#settings-advanced > summary')
    control = page.locator('#monitor-recovery-toggle')
    control.click()
    assert tr(page, 'monitorRecoveryHint') in page.inner_text('#action-message')
    assert tr(page, 'monitorRecoveryLimit') in page.inner_text('#action-message')
    assert page.is_visible('#submit-action.danger')
    page.click('#cancel-action')
    pw.expect(control).to_be_enabled()
    assert not actions
    control.click()
    page.evaluate("document.querySelector('#submit-action').click(); document.querySelector('#submit-action').click()")
    pw.expect(control).to_have_text(tr(page, 'monitorRecoveryOff'))
    for code, key in [('blocked', 'monitorBlocked'), ('pending', 'monitorRecoverPending'),
                      ('failed', 'monitorRecoverFailed'), ('restarted', 'monitorRestarted')]:
        data['recovery']['status'] = code
        refresh(page)
        pw.expect(page.locator('#monitor-recovery-status')).to_contain_text(tr(page, key))
    control.click()
    assert tr(page, 'monitorRecoveryStop') in page.inner_text('#action-message')
    page.click('#submit-action')
    pw.expect(control).to_have_text(tr(page, 'monitorRecoveryOn'))
    assert actions == [('POST', {'enabled': True}, 'mock'), ('POST', {'enabled': False}, 'mock')]
    assert not [path for path, method, _ in calls if method != 'GET']


def test_test_message_and_backup_verification_require_explicit_consent(panel):
    page, calls = panel
    data = sample()
    data['standby']['encrypted'] = False
    data['enabled'] = False
    visit(page, data)
    pw.expect(page.locator('#monitor-test')).to_be_disabled()
    pw.expect(page.locator('#monitor-verify')).to_be_disabled()
    data['enabled'] = True
    data['standby']['encrypted'] = True
    refresh(page)
    actions = []

    def submit(route):
        req = route.request
        actions.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        if req.url.endswith('telegram-test'):
            data['test'] = dict(ok=False, at=data['now'])
        else:
            data['standby'].update(armed=True, verify=dict(at=data['now'], ok=True, created_at=data['now'] - 200))
        route.fulfill(json=data)

    for name, endpoint, key, payload, result in [
            ('test', 'telegram-test', 'monitorTestConfirm', 'send_test', 'monitorTestFailed'),
            ('verify', 'verify-backup', 'monitorVerifyConfirm', 'verify_backup', 'monitorVerifyOk')]:
        page.route(URL + '/' + endpoint, submit)
        page.click('#settings-notify > summary' if name == 'test' else '#settings-advanced > summary')
        button = page.locator('#monitor-' + name)
        before = len(actions)
        button.click()
        pw.expect(page.locator('#action-message')).to_have_text(tr(page, key))
        page.click('#cancel-action')
        pw.expect(button).to_be_enabled()
        assert len(actions) == before
        button.click()
        page.click('#submit-action')
        pw.expect(page.locator('#monitor-' + name + '-status')).to_contain_text(tr(page, result))
        assert actions[before:] == [('POST', {'confirm': payload}, 'mock')]
    assert tr(page, 'monitorArmed') in page.text_content('#monitor-standby-status')
    data['test']['ok'] = True
    data['standby']['verify']['ok'] = False
    refresh(page)
    assert tr(page, 'monitorTestOk') in page.text_content('#monitor-test-status')
    assert tr(page, 'monitorVerifyFailed') in page.inner_text('#monitor-verify-status')
    page.route(URL + '/telegram-test', lambda r: r.fulfill(status=429, json={'code':'health_cooldown','error':'secret'}))
    page.click('#settings-notify > summary')
    page.click('#monitor-test')
    page.click('#submit-action')
    pw.expect(page.locator('#toast')).to_have_text(tr(page, 'health_cooldown'))
    pw.expect(page.locator('#monitor-test')).to_be_enabled()
    page.click('#settings-advanced > summary')
    page.click('#monitor-open-backup')
    pw.expect(page.locator('#backup-summary')).to_be_visible()
    assert not [path for path, method, _ in calls if method != 'GET']
    fits(page)
