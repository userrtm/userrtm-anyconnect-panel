"""Per-tunnel history and sensitivity in isolated touch and desktop browsers."""
from urllib.parse import parse_qs, urlsplit

from test_monitor_browser53 import URL, refresh, tr
from test_quality_browser37 import set_language
from test_resilience_browser54 import visit
from test_ui57 import observed
from test_ui_browser import LABELS, browser, fits, panel, pw


def dashboard58():
    data = observed()
    data['slowdown']['history'] = True
    first, second = data['gateways']
    first.update(minimum=3, error='dns', dns_reason='ipv6',
                 delay=dict(slow_count=1, reason='dns', dns_reason='multiple', last_at=data['now']))
    second.update(minimum=2, error='dns', dns_reason='secret')
    data['events'][:0] = [
        dict(at=data['now'] - 3, kind='gateway', reason='dns', state='observed', dns_reason='temporary'),
        dict(at=data['now'] - 4, kind='speed', state='open', tunnel_mbps=.28, tunnel_baseline=2.1, active_sessions=11),
    ]
    return data


def history(data, domain, before=None):
    now = data['now']
    hours = [dict(at=now - (24-i)*3600, mbps=None, count=0, eligible_count=0, suspects=0) for i in range(24)]
    items = []
    cursor = None
    if domain == data['gateways'][0]['domain']:
        hours[0].update(mbps=2, count=12, eligible_count=3)
        hours[-1].update(mbps=.32, count=42, eligible_count=32, suspects=31)
        items = [dict(at=now - 15 - 33*i, active=8, eligible=4, slow=3,
                      mbps=.42 if i == 30 else .32, baseline=1.5, minimum=3) for i in range(31)]
        if before:
            items = [s for s in items if s['at'] < before]
        else:
            items = items[:30]
            cursor = items[-1]['at']
    return dict(now=now, domain=domain, hours=hours, total=31 if items else 0, suspects=items, next_before=cursor)


def install(page, data):
    reads = []

    def serve(route):
        req = route.request
        args = parse_qs(urlsplit(req.url).query)
        reads.append((req.method, args))
        route.fulfill(json=history(data, args['domain'][0], int(args.get('before', ['0'])[0])))

    page.route(URL + '/slowdown-history?*', serve)
    visit(page, data)
    page.click('#settings-speed > summary')
    assert not reads
    page.click('#slowdown-history > summary')
    page.wait_for_selector('#slowdown-history-data')
    return reads


def test_chart_window_gaps_pagination_languages_and_legacy(panel):
    page, calls = panel
    data = dashboard58()
    reads = install(page, data)
    first, second = (g['domain'] for g in data['gateways'])
    assert reads == [('GET', dict(domain=[first]))]
    assert page.get_attribute('#slowdown-bars', 'd').count('M') == 1
    assert page.get_attribute('#slowdown-flags', 'd').count('M') == 1
    assert '320 Kbps' in page.inner_text('#slowdown-hour-value')
    assert all(n in page.inner_text('#slowdown-hour-counts') for n in ('42','32','31'))
    slider = page.locator('#slowdown-hour')
    slider.press('ArrowLeft')
    assert tr(page, 'monitorGap') in slider.get_attribute('aria-valuetext')
    page.locator('#slowdown-graph').click(position={'x':2, 'y':6})
    assert '2 Mbps' in page.inner_text('#slowdown-hour-value')
    items = page.locator('#slowdown-log li')
    pw.expect(items).to_have_count(30)
    assert '1,5 Mbps → 320 Kbps' in items.first.inner_text()
    assert page.evaluate('t => healthDate(t)', data['now'] - 15) in items.first.inner_text()
    assert '280 Kbps' in page.text_content('#monitor-events')
    assert 'secret' not in page.text_content('#vpn-health')
    for lang in LABELS:
        set_language(page, lang)
        for label in ('dnsIPv6','dnsMultiple'):
            assert tr(page,label) in page.text_content('#monitor-gateways')
        for label in ('dnsTemporary', 'slowdownTraffic'):
            assert tr(page,label) in page.text_content('#monitor-events')
        for label in ('slowdownHistory','slowdownHourly','slowdownSuspects','slowdownStandard','slowdownEligible'):
            assert tr(page,label) in page.inner_text('#slowdown-history')
        assert page.evaluate("activityLabel('Tünel hassasiyeti güncellendi')") == tr(page,'sensitivityEdited')
        assert '2 Mbps' in page.inner_text('#slowdown-hour-value')
        assert page.evaluate("""() => [...document.querySelectorAll(
            '#slowdown-history, #slowdown-history-data, #slowdown-history button, #slowdown-log, #slowdown-plot'
        )].every(el => el.scrollWidth <= el.clientWidth + 1)""")
        fits(page)
    assert len(reads) == 1
    page.click('#slowdown-older')
    pw.expect(items).to_have_count(1)
    assert '420 Kbps' in items.first.inner_text()
    assert reads[-1][1]['before'] == [str(data['now']-15-33*29)]
    pw.expect(page.locator('#slowdown-older')).to_be_disabled()
    page.click('#slowdown-newer')
    pw.expect(items).to_have_count(30)
    page.select_option('#slowdown-domain', second)
    pw.expect(page.locator('#slowdown-no-data')).to_be_visible()
    pw.expect(page.locator('#slowdown-plot')).to_be_hidden()
    assert not items.count() and reads[-1] == ('GET',dict(domain=[second]))
    data['slowdown']['mode'] = 'off'
    refresh(page)
    pw.expect(page.locator('#slowdown-no-data')).to_be_visible()
    assert page.input_value('#slowdown-domain') == second
    del data['slowdown']['history']
    refresh(page)
    pw.expect(page.locator('#slowdown-history')).to_be_hidden()
    assert not [path for path, method, _ in calls if method != 'GET']


def test_confirm_changes_minimum_only_for_selected_tunnel(panel):
    page, _ = panel
    data = dashboard58()
    posts = []
    first, second = data['gateways']

    def save(route):
        req = route.request
        body = req.post_data_json
        posts.append((req.method, body, req.headers.get('x-csrf-token')))
        first['minimum'] = body['minimum']
        route.fulfill(json=data)

    page.route(URL + '/sensitivity', save)
    install(page, data)
    status = page.inner_text('#slowdown-status')
    change = page.locator('#slowdown-change')
    change.click()
    msg = page.inner_text('#action-message')
    assert first['domain'] in msg and tr(page,'slowdownSensitivityHint') in msg
    page.click('#cancel-action')
    pw.expect(change).to_be_enabled()
    assert not posts
    for target, label in [(2,'slowdownSensitive'),(3,'slowdownStandard')]:
        change.click()
        page.click('#submit-action')
        pw.expect(page.locator('#slowdown-threshold')).to_have_text(tr(page,label))
        assert posts[-1] == ('POST',dict(domain=first['domain'], minimum=target),'mock')
        assert page.inner_text('#slowdown-status') == status
    second['minimum'] = None
    refresh(page)
    page.select_option('#slowdown-domain', second['domain'])
    pw.expect(change).to_be_hidden()
    assert len(posts) == 2


def test_outdated_or_invalid_history_never_replaces_selected_tunnel(panel):
    page, _ = panel
    data = dashboard58()
    first, second = (g['domain'] for g in data['gateways'])
    pending = []

    def defer(route):
        if parse_qs(urlsplit(route.request.url).query)['domain'][0] == first:
            pending.append(route)
        else:
            route.fulfill(json=history(data,second))

    page.route(URL + '/slowdown-history?*',defer)
    visit(page,data)
    page.click('#settings-speed > summary')
    with page.expect_request(URL + '/slowdown-history?*'):
        page.click('#slowdown-history > summary')
    page.select_option('#slowdown-domain', second)
    pw.expect(page.locator('#slowdown-no-data')).to_be_visible()
    with page.expect_response(URL + '/slowdown-history?*'):
        pending[0].fulfill(json=history(data,first))
    assert page.input_value('#slowdown-domain') == second
    assert page.inner_text('#slowdown-total') == '0'
    page.route(URL + '/slowdown-history?*',lambda route:route.fulfill(json=history(data,first)))
    refresh(page)
    pw.expect(page.locator('#slowdown-history-status')).to_have_text(tr(page,'health_unavailable'))
    pw.expect(page.locator('#slowdown-history-data')).to_be_hidden()
    pw.expect(page.locator('#slowdown-table')).to_be_visible()
    assert tr(page,'slowdownObserving') in page.inner_text('#slowdown-status')
