"""Partial samples must never be shown as an empty queue."""
from test_quality_browser37 import settings
from test_ui_browser import BASE, browser, fits, panel, pw


def test_vpn_diagnostic_queue_shows_saturation_and_drops_stale_data(panel):
    page, _ = panel
    report = dict(target='local', ocserv_active=True, ocserv_tasks=22, ocserv_tasks_max=250,
                  ocserv_queue=128, ocserv_backlog=128)
    page.route(BASE + '/api/diagnostics/targets',
               lambda r: r.fulfill(json={'local': {'host': 'panel.example.test', 'port': 443}}))
    page.route(BASE + '/api/diagnostics*', lambda r: r.fulfill(json=report)
               if '/targets' not in r.request.url else r.fallback())
    settings(page)
    start = page.locator('#run-diagnostics')
    rows = page.locator('#diagnostic-list')
    start.click()
    pw.expect(rows).to_contain_text('22 / 250')
    pw.expect(rows.locator('b[data-result="false"]')).to_have_text('128 / 128')
    fits(page)
    report.update(ocserv_queue=0)
    start.click()
    pw.expect(rows).to_contain_text('0 / 128')
    pw.expect(rows.locator('b[data-result="false"]')).to_have_count(0)
    report.pop('ocserv_queue')
    report.pop('ocserv_backlog')
    start.click()
    pw.expect(rows).not_to_contain_text('0 / 128')
    pw.expect(rows).to_contain_text('22 / 250')
