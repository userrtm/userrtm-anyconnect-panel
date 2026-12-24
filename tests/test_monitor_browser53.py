"""Offline VPN health views with mocked HTTPS and synthetic samples."""
import time

from test_quality_browser37 import settings, set_language
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


URL = BASE + '/api/diagnostics/health'


def report():
    now = int(time.time())
    metrics = dict(cpu=18.2, ram=38, queue=0, sessions=12, other=2, limit=100, service=True)
    gateway = dict(domain='vpn.example.test', at=now-20, ms=66, attempts=1, expires=now+360000,
                   error=None, local=None, checks=120, failures=0)
    issue = dict(gateway, domain='long-' + 'a'*50 + '.example.test', ms=10500, attempts=2,
                 error='public_timeout', local='tls_timeout', failures=2)
    event = dict(metrics, domain=issue['domain'], at=now-50, ms=10500, queue=104, kind='gateway',
                 reason='public_timeout', local='tls_timeout', state='open')
    return dict(now=now, last_sample=now-10, metrics=metrics, configured=True, enabled=False, delivery=None,
                gateways=[gateway, issue], alerts=[dict(kind='gateway', domain=issue['domain'], since=now-50)],
                events=[event, dict(event, state='observed', at=now-95), dict(event, state='resolved',
                        kind='sessions', domain=None, reason=None, local=None, ms=None, at=now-300)])


def open_health(page):
    page.click('#vpn-health > summary')
    page.wait_for_selector('#monitor-refresh:enabled')


def refresh(page):
    with page.expect_response(URL):
        page.click('#monitor-refresh')
    page.wait_for_selector('#monitor-refresh:enabled')


def tr(page, key):
    return page.evaluate('key => t(key)', key)


def test_health_loads_on_demand_and_localizes_observations_and_alerts(panel):
    page, calls = panel
    data = report()
    reads = []
    page.route(URL, lambda r: reads.append(r.request.method) or r.fulfill(json=data))
    settings(page)
    assert reads == ['GET']
    open_health(page)
    pw.expect(page.locator('#monitor-gateways li')).to_have_count(2)
    assert '66 ms' in page.inner_text('#monitor-gateways')
    assert '12 / 100' in page.inner_text('#monitor-metrics')
    assert '104' in page.inner_text('#monitor-events')
    assert data['gateways'][1]['domain'] in page.inner_text('#monitor-warnings')
    titles = set()
    for lang in LABELS:
        set_language(page, lang)
        titles.add(page.inner_text('#vpn-health > summary'))
        events = page.inner_text('#monitor-events')
        for key in ('monitorOpen', 'monitorObserved', 'monitorResolved', 'probeTimeoutBadge', 'probeHubTlsTimeout'):
            assert tr(page, key) in events
        assert tr(page, 'monitorEnable') == page.text_content('#monitor-toggle')
        assert page.evaluate("d => dateText(d,{dateStyle:'short',timeStyle:'medium'})", data['gateways'][0]['expires']) in page.inner_text('#monitor-gateways')
        assert page.evaluate("document.querySelector('#vpn-health').scrollWidth <= document.querySelector('#vpn-health').clientWidth")
        fits(page)
    assert len(titles) == 4 and reads == ['GET']
    assert not [path for path, method, _ in calls if method != 'GET']


def test_telegram_requires_config_and_confirmation_does_not_change_backups(panel):
    page, calls = panel
    data = report()
    data['configured'] = False
    posts = []
    page.route(URL, lambda r: r.fulfill(json=data))

    def submit(route):
        req = route.request
        posts.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        data['enabled'] = req.post_data_json['enabled']
        data['delivery'] = 'pending' if data['enabled'] else None
        route.fulfill(json=data)

    page.route(URL + '/telegram', submit)
    settings(page)
    open_health(page)
    page.click('#settings-notify > summary')
    toggle = page.locator('#monitor-toggle')
    pw.expect(toggle).to_be_disabled()
    assert tr(page, 'health_telegram_required') in page.inner_text('#monitor-delivery')
    data['configured'] = True
    refresh(page)
    toggle.click()
    pw.expect(page.locator('#action-message')).to_have_text(tr(page, 'monitorConfirm'))
    assert 'Telegram' in page.inner_text('#action-message')
    page.click('#cancel-action')
    pw.expect(toggle).to_be_enabled()
    assert not posts
    toggle.click()
    page.evaluate("document.querySelector('#submit-action').click(); document.querySelector('#submit-action').click()")
    pw.expect(toggle).to_have_text(tr(page, 'monitorDisable'))
    pw.expect(page.locator('#monitor-delivery')).to_contain_text(tr(page, 'monitorPending'))
    for code, label in [('ok','monitorSent'), ('failed','monitorFailed')]:
        data['delivery'] = code
        refresh(page)
        pw.expect(page.locator('#monitor-delivery')).to_contain_text(tr(page, label))
    toggle.click()
    pw.expect(page.locator('#action-message')).to_have_text(tr(page, 'monitorStop'))
    page.click('#submit-action')
    pw.expect(toggle).to_have_text(tr(page, 'monitorEnable'))
    assert posts == [('POST', {'enabled': True}, 'mock'), ('POST', {'enabled': False}, 'mock')]
    assert not [path for path, method, _ in calls if method != 'GET']


def test_stale_missing_or_invalid_reports_never_show_a_fresh_success(panel):
    page, _ = panel
    data = report()
    data.update(last_sample=data['now'] - 181)
    data['gateways'][0]['at'] = data['now'] - 600
    page.route(URL, lambda r: r.fulfill(json=data))
    settings(page)
    open_health(page)
    status = page.locator('#monitor-status')
    pw.expect(status).to_contain_text(tr(page, 'monitorStale'))
    assert tr(page, 'monitorStale') in page.inner_text('#monitor-gateways')
    assert tr(page, 'testOk') not in page.inner_text('#monitor-gateways')
    data.update(last_sample=None, metrics={}, alerts=[], events=[], gateways=[])
    refresh(page)
    pw.expect(status).to_have_text(tr(page, 'monitorWaiting'))
    pw.expect(page.locator('#monitor-alerts')).to_be_hidden()
    assert tr(page, 'testOk') not in page.inner_text('#vpn-health')
    data.clear()
    refresh(page)
    pw.expect(status).to_have_text(tr(page, 'health_unavailable'))
    pw.expect(page.locator('#monitor-data')).to_be_hidden()
    pw.expect(page.locator('#monitor-toggle')).to_be_disabled()


def test_overview_link_private_errors_safe_domain_text_and_history_paging(panel):
    page, _ = panel
    data = report()
    data['gateways'][0]['domain'] = '<img src=x onerror="alert(1)">'
    data['events'] *= 4
    page.route(URL, lambda r: r.fulfill(json=data))
    page.route(URL + '/telegram', lambda r: r.fulfill(status=400, json={'code':'health_invalid','error':'secret text'}))
    dashboard(page)
    page.click('#panel-menu > summary')
    page.click('a[href="#overview"]')
    page.click('#open-vpn-health')
    pw.expect(page.locator('#monitor-events li')).to_have_count(6)
    page.click('#monitor-more')
    pw.expect(page.locator('#monitor-events li')).to_have_count(12)
    assert page.locator('#monitor-gateways img').count() == 0
    assert '<img' in page.inner_text('#monitor-gateways')
    page.click('#settings-notify > summary')
    page.click('#monitor-toggle')
    page.click('#submit-action')
    pw.expect(page.locator('#monitor-status')).to_have_text(tr(page, 'health_invalid'))
    assert 'secret text' not in page.text_content('#settings')
    page.route(URL, lambda r: r.fulfill(status=500, json={'error':'secret text'}))
    refresh(page)
    pw.expect(page.locator('#monitor-status')).to_have_text(tr(page, 'health_unavailable'))
    assert 'secret text' not in page.text_content('#settings')
