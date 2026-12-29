"""Offline administrator capacity controls. All traffic stays inside the page fixture."""
import pytest

from test_quality_browser37 import settings, set_language
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw


URL = BASE + '/api/diagnostics/raise-capacity'
TARGET = 'tunnel:org'
REPORT = dict(target=TARGET, automatic_gateway=True, local_exit=True, ocserv_active=True, ocserv_max_clients=16)


def setup(page, report):
    targets = {'local': {'host': 'panel.example.test', 'port': 443},
               TARGET: {'host': 'entry.example.test', 'port': 443, 'name': 'Entry'},
               'node': {'host': 'node.example.test', 'port': 443, 'name': 'Other'}}
    page.route(BASE + '/api/diagnostics/targets', lambda r: r.fulfill(json=targets))
    page.route(BASE + '/api/diagnostics?target=*', lambda r: r.fulfill(json=report))
    settings(page)
    page.select_option('#diagnostic-target', TARGET)
    return page.locator('#run-diagnostics'), page.locator('#raise-capacity')


@pytest.mark.parametrize(('before', 'after'), [(16, 64), (16, 100), (64, 100)])
def test_capacity_change_needs_confirmation_and_refreshes_once(panel, before, after):
    page, _ = panel
    report, posts = dict(REPORT, ocserv_max_clients=before), []

    def accept(route):
        req = route.request
        posts.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        report['ocserv_max_clients'] = after
        route.fulfill(json={'changed': True, 'ocserv_max_clients': after})

    page.route(URL, accept)
    test, low = setup(page, report)
    high = page.locator('#raise-capacity-100')
    for button in (low, high):
        pw.expect(button).to_be_hidden()
    test.click()
    pw.expect(high).to_be_visible()
    if before == 16:
        pw.expect(low).to_be_visible()
    else:
        pw.expect(low).to_be_hidden()
    change = low if after == 64 else high
    pw.expect(change).to_have_text(f'Bağlantı sınırını {after}’e çıkar')
    titles = set()
    for lang in LABELS:
        set_language(page, lang)
        change.click()
        titles.add(change.inner_text())
        pw.expect(low).to_be_disabled()
        pw.expect(high).to_be_disabled()
        pw.expect(page.locator('#action-title')).to_contain_text(str(after))
        pw.expect(page.locator('#submit-action')).to_have_text(page.evaluate("t('approveAction')"))
        for term in (str(before), str(after), 'SIGHUP'):
            pw.expect(page.locator('#action-message')).to_contain_text(term)
        fits(page)
        page.click('#cancel-action')
        pw.expect(change).to_be_enabled()
    assert len(titles) == 4 and not posts
    change.click()
    page.evaluate("document.querySelector('#submit-action').click(); document.querySelector('#submit-action').click()")
    pw.expect(page.locator('#diagnostic-list')).to_contain_text(str(after))
    pw.expect(change).to_be_hidden()
    assert posts == [('POST', {'confirm': f'{before}-to-{after}'}, 'mock')]


def test_only_active_matching_local_configuration_can_be_changed(panel):
    page, _ = panel
    report, posts = {}, []
    page.route(URL, lambda route: posts.append(True) or route.fulfill(json={}))
    test, change = setup(page, report)
    for invalid in [dict(local_exit=False), dict(ocserv_active=False), dict(target='local'),
                    dict(automatic_gateway=False), dict(ocserv_max_clients='16'), dict(ocserv_max_clients=100),
                    dict(ocserv_max_clients=32)]:
        report.update({**REPORT, **invalid})
        test.click()
        pw.expect(test).to_be_enabled()
        pw.expect(change).to_be_hidden()
        pw.expect(page.locator('#raise-capacity-100')).to_be_hidden()
    page.select_option('#diagnostic-target', 'node')
    report.update(REPORT, target='node')
    test.click()
    pw.expect(test).to_be_enabled()
    pw.expect(change).to_be_hidden()
    page.select_option('#diagnostic-target', 'local')
    report.clear()
    report.update(target='local', ocserv_active=True, ocserv_max_clients=16)
    test.click()
    change.click()
    page.evaluate('clearDiagnostics()')
    page.click('#submit-action')
    pw.expect(change).to_be_hidden()
    pw.expect(change).to_be_enabled()
    assert not posts


def test_capacity_confirmation_failure_requires_a_fresh_sample(panel):
    page, _ = panel
    posts = []
    page.route(URL, lambda r: posts.append(r.request.method) or r.fulfill(status=409, json={'code':'capacity_changed'}))
    test, change = setup(page, dict(REPORT))
    test.click()
    change.click()
    page.click('#submit-action')
    pw.expect(page.locator('#toast')).to_have_text(page.evaluate("t('capacity_changed')"))
    pw.expect(change).to_be_hidden()
    pw.expect(test).to_be_enabled()
    pw.expect(page.locator('#diagnostic-list')).to_be_empty()
    assert posts == ['POST']
