"""Simulate video checks against the real panel UI and a local fake API."""
from test_quality_browser37 import CLIENT, SAMPLE, live_customer, set_language
from test_ui_browser import LABELS, browser, fits, panel, pw


def measurement():
    return dict(status='ok', tested=1, total=1,
                video=dict(negotiated='dtls', mtu=1254, confirmed_mtu=1230, verdict='smaller',
                           sizes=[dict(size=84, sent=4, received=4), dict(size=1254, sent=4, received=2),
                                  dict(size=1230, sent=4, received=4)],
                           down_bps=8200000, tcp_bps=None))


def test_video_check_is_explicit_localized_and_separate(panel):
    page, _ = panel
    requests = []
    reply = measurement()

    def api(route):
        req = route.request
        requests.append((req.method, req.headers.get('x-csrf-token'), req.post_data_json))
        route.fulfill(json=reply if req.post_data_json.get('video') else
                      dict(status='ok', total=1, tested=1, samples=[SAMPLE]))

    page.route(CLIENT, api)
    trigger = live_customer(page)
    result = page.locator('#client-probe-result')
    button = page.locator('#client-probe-video')
    labels = set()
    for lang in LABELS:
        set_language(page, lang)
        page.click('[data-presence="online"]')
        trigger.click()
        labels.add(button.inner_text().strip())
        assert not requests
        with page.expect_request(CLIENT):
            button.click()
        pw.expect(button).to_be_enabled()
        base = dict(username='member00', expected_profile='0' * 43, gateway='next')
        assert requests.pop() == ('POST', 'mock', dict(base, video=True))
        for key in ['videoProbeSmaller', 'flowUnknown', 'videoProbeMax', 'videoProbeNote']:
            pw.expect(result).to_contain_text(page.evaluate('k => t(k)', key))
        for text in ['1254 B', '1230 B', '2 / 4', 'DTLS/UDP', 'Mbps']:
            pw.expect(result).to_contain_text(text)
        assert page.locator('#client-probe-dialog').evaluate('el => el.scrollWidth <= el.clientWidth')
        with page.expect_request(CLIENT):
            page.click('#client-probe-start')
        pw.expect(result).to_contain_text('22 ms')
        assert requests.pop() == ('POST', 'mock', base)
        pw.expect(result).not_to_contain_text('1230 B')
        page.click('#client-probe-close')
        pw.expect(result).to_be_empty()
        page.click('#presence-close')
        fits(page)
    assert '' not in labels and len(labels) == len(LABELS)


def test_video_probe_late_busy_and_missing_results(panel):
    page, _ = panel
    held = []
    page.route(CLIENT, lambda route: held.append(route))
    trigger = live_customer(page)
    page.click('[data-presence="online"]')
    trigger.click()
    result = page.locator('#client-probe-result')
    video = page.locator('#client-probe-video')
    normal = page.locator('#client-probe-start')

    def request():
        with page.expect_request(CLIENT):
            video.click()
        pw.expect(video).to_be_disabled()
        pw.expect(normal).to_be_disabled()
        return held.pop()

    stale = request()
    page.click('#client-probe-close')
    pw.expect(result).to_be_empty()
    trigger.click()
    live = request()
    stale.fulfill(json=measurement())
    pw.expect(result).to_have_text(page.evaluate("t('videoProbeWait')"))
    pw.expect(normal).to_be_disabled()
    partial = measurement()
    partial['video'].update(verdict='inconclusive', negotiated='tls', confirmed_mtu=None,
                            sizes=[dict(size=84, sent=4, received=None)], tcp_bps=0)
    live.fulfill(json=partial)
    pw.expect(result).to_contain_text(page.evaluate("t('videoProbeUnknown')"))
    pw.expect(result).to_contain_text('TLS/TCP')
    pw.expect(result).to_contain_text('0 Mbps')
    pw.expect(normal).to_be_enabled()
    for data, key in [
        (dict(status='unavailable', reason='busy'), 'qualityBusy'),
        (dict(status='unavailable', reason='single'), 'videoProbeSingle'),
        (dict(status='changed'), 'qualityChanged'),
        (dict(measurement(), total=2), 'qualityChanged'),
        (dict(measurement(), video=dict(measurement()['video'], verdict='<unsafe>')), 'qualityChanged'),
        (dict(measurement(), video=dict(measurement()['video'], confirmed_mtu=1254)), 'qualityChanged'),
    ]:
        request().fulfill(json=data)
        pw.expect(result).to_have_text(page.evaluate('k => t(k)', key))
        pw.expect(normal).to_be_enabled()
    pending = request()
    page.evaluate("cachedState.users.find(u => u.username === 'member00').profile_token = 'changed'")
    pending.fulfill(json=measurement())
    pw.expect(result).to_have_text(page.evaluate("t('qualityChanged')"))
    page.click('#client-probe-close')
    page.click('#presence-close')
