"""Check diagnostics display and stale-value removal on phone and desktop."""
from test_quality_browser37 import settings, set_language
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw


def test_manual_diagnostics_make_retries_visible(panel):
    page, _ = panel
    targets = {'local': {'host': 'panel.example.test', 'port': 443},
               'tunnel:next': {'host': 'next.example.test', 'port': 443, 'name': 'Next'}}
    report = dict(target='tunnel:next', automatic_gateway=True, endpoint_tls=True,
                  gateway_probe_ms=4790, gateway_probe_attempts=2, ocserv_open_files=76,
                  ocserv_open_files_max=2048, ocserv_rate_limit_ms=100, ocserv_auth_timeout=120,
                  ocserv_connected=13, ocserv_max_clients=16, ocserv_other_states=1,
                  ocserv_client_event_at=1797746400)
    page.route(BASE + '/api/diagnostics/targets', lambda r: r.fulfill(json=targets))
    page.route(BASE + '/api/diagnostics?target=*', lambda r: r.fulfill(json=report))
    settings(page)
    page.select_option('#diagnostic-target', 'tunnel:next')
    start = page.locator('#run-diagnostics')
    rows = page.locator('#diagnostic-list')
    start.click()
    pw.expect(rows).to_contain_text('4790 ms')
    titles = set()
    for lang in LABELS:
        set_language(page, lang)
        title = page.evaluate("t('gatewayProbeCount')")
        titles.add(title)
        pw.expect(rows.locator('li').filter(has_text=title).locator('b')).to_have_text('2')
        pw.expect(rows).to_contain_text('76 / 2048')
        pw.expect(rows).to_contain_text(page.evaluate("t('ocservLimitLog')"))
        pw.expect(rows).not_to_contain_text('Invalid Date')
        fits(page)
    assert len(titles) == 4
    report.clear()
    report.update(target='tunnel:next', gateway_probe_ms=90, gateway_probe_attempts=1,
                  ocserv_rate_limit_ms=0, ocserv_connected=None)
    start.click()
    pw.expect(rows).to_contain_text('90 ms')
    pw.expect(rows).not_to_contain_text('4790 ms')
    pw.expect(rows).not_to_contain_text('76 / 2048')
    pw.expect(rows).not_to_contain_text(page.evaluate("t('ocservLimitLog')"))
    pw.expect(rows).not_to_contain_text(page.evaluate("t('ocservClients')"))
    pw.expect(rows.locator('li').filter(has_text=page.evaluate("t('ocservRate')")).locator('b')).to_have_text('0')
