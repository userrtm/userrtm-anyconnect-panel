"""Read-only mobile and desktop ingress details, using synthetic users and sessions."""
import re
import time

from test_ui_browser import BASE, LABELS, browser, panel, pw, tunnel_dashboard


def test_live_traffic_and_multiple_assignments(panel):
    page, calls = panel
    policy = tunnel_dashboard(page)
    users = page.evaluate('cachedState.users')
    users[0].update(tunnel='old', tunnels=['old', 'next'])
    users[1].update(tunnel='*', tunnels=['old', 'next', 'down'], tunnel_all=True)
    page.route('**/api/customers', lambda route: route.fulfill(json={'users': users, 'tunnel_policy': policy}))
    report = {
        'revision': policy['revision'], 'server_time': int(time.time()), 'coverage_complete': True,
        'servers': [
            {'kind': 'tunnel', 'id': 'old', 'host': 'published.example.test', 'available': True,
             'users': {'member00': 2}, 'details': {'member00': {
                 'devices': [{'model': 'LongPhoneName' * 8, 'platform': 'Android', 'transport': 'TLS',
                              'download': 3000, 'upload': 0}, {'model': '<b>Tablet</b>'}],
                 'session_traffic': {'download': 3000, 'upload': 0, 'measured': 1}}}},
            {'kind': 'tunnel', 'id': 'next', 'host': 'next.example.test', 'available': True,
             'users': {'member00': 1}, 'details': {'member00': {
                 'devices': [{'model': 'Phone2', 'download': 1000000, 'upload': 2000}],
                 'session_traffic': {'download': 1000000, 'upload': 2000, 'measured': 1}}}},
        ]}
    page.route(BASE + '/api/server-presence', lambda route: route.fulfill(json=report))
    old = page.locator('#presence-list [data-server="old"]')
    new = page.locator('#presence-list [data-server="next"]')
    for language in LABELS:
        page.click('#panel-menu > summary')
        page.select_option('#language-select', language)
        page.click('#panel-menu > summary')
        page.click('[data-presence="online"]')
        pw.expect(page.locator('#presence-summary')).to_contain_text(re.compile(r'\b1\b.*\b3\b'))
        pw.expect(old.locator('.presence-devices li')).to_have_count(2)
        pw.expect(old.locator('.presence-devices')).to_contain_text('<b>Tablet</b>')
        pw.expect(old.locator('.presence-traffic')).to_contain_text('1/2')
        pw.expect(old.locator('.presence-traffic')).to_contain_text('↓ 3 KB · ↑ 0 B')
        pw.expect(new.locator('.presence-traffic')).to_contain_text('↓ 1 MB · ↑ 2 KB')
        pw.expect(new.locator('.presence-user')).not_to_contain_text(page.evaluate("t('presenceSelected')"))
        assert page.locator('#presence-list').evaluate('el => el.scrollWidth <= el.clientWidth')
        page.click('[data-presence-tab="keys"]')
        pw.expect(old.locator('[data-username="member00"]')).to_have_count(1)
        pw.expect(new.locator('[data-username="member00"]')).to_have_count(1)
        pw.expect(new.locator('[data-username="member01"]')).to_have_count(1)
        pw.expect(page.locator('#presence-list [data-server="*"]')).to_have_count(0)
        pw.expect(page.locator('#presence-summary')).to_contain_text('25')
        page.click('#presence-close')
    assert all(method == 'GET' for _, method, _ in calls)
