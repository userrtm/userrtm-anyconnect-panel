"""Read-only server presence on touch and desktop, using isolated panel fixtures."""
import json
import re
import time
from types import SimpleNamespace

import pytest

from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import IP, ONE, customer, hub, installed
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw, tunnel_dashboard


PRESENCE = '/api/server-presence'


@pytest.fixture
def presence15(dashboard15):
    """Forward live lookups to Flask just like the other dashboard15 API routes."""
    page, client = dashboard15.page, dashboard15.client

    def intercept(route):
        req = route.request
        response = client.open(PRESENCE, method=req.method, base_url=BASE)
        dashboard15.requests.append((req.method, PRESENCE, response.status_code))
        route.fulfill(status=response.status_code, body=response.data, content_type=response.content_type)

    page.route(BASE + PRESENCE, intercept)
    yield dashboard15
    assert ('GET', PRESENCE, 200) in dashboard15.requests
    assert all(method == 'GET' for method, _, _ in dashboard15.requests)


def group(page, server):
    return page.locator(f'#presence-list .presence-group[data-server="{server}"]')


def check_tab(page, mode):
    pw.expect(page.locator('#presence-dialog')).to_be_visible()
    pw.expect(page.locator(f'[data-presence-tab="{mode}"]')).to_have_attribute('aria-pressed', 'true')
    pw.expect(page.locator('[data-presence-tab][aria-pressed="true"]')).to_have_count(1)


def check_count(section, count):
    pw.expect(section.locator('summary .presence-count')).to_have_text(re.compile(rf'(?<!\d){count}(?!\d)'))


def test_customer_cards_open_live_and_assigned_groups_in_every_language(presence15):
    page = presence15.page
    page.click('#panel-menu > summary')
    page.click('a[href="#customers"]')
    tunnel = group(page, ONE)
    for language in LABELS:
        page.click('#panel-menu > summary')
        page.select_option('#language-select', language)
        page.click('#panel-menu > summary')
        fits(page)
        page.click('[data-presence="online"]')
        check_tab(page, 'online')
        check_count(tunnel, 2)
        pw.expect(page.locator('#presence-title')).to_have_text(page.evaluate("t('presenceTitle')"))
        pw.expect(page.locator('#presence-summary')).to_contain_text(re.compile(r'\b2\b.*\b3\b'))
        assert page.locator('#presence-dialog').get_by_role('button', name=page.evaluate("t('presenceClose')")).count()
        pw.expect(tunnel.locator('summary')).to_contain_text(ONE)
        if not tunnel.evaluate('el => el.open'):
            tunnel.locator('summary').click()
        pw.expect(tunnel.locator('.presence-user')).to_have_count(2)
        pw.expect(tunnel.locator('[data-username="alice"]')).to_be_visible()
        pw.expect(tunnel.locator('[data-username="paid01"]')).to_be_visible()
        pw.expect(tunnel.locator('[data-username="paid14"]')).to_have_count(0)
        assert page.locator('#presence-dialog').evaluate('el => el.scrollWidth <= el.clientWidth')
        page.fill('#presence-search', 'ALIcE')
        pw.expect(tunnel.locator('[data-username="alice"]')).to_be_visible()
        pw.expect(tunnel.locator('[data-username="paid01"]')).to_be_hidden()
        page.fill('#presence-search', '')
        pw.expect(tunnel.locator('[data-username="paid01"]')).to_be_visible()
        for mode in ('active', 'keys'):
            page.click(f'[data-presence-tab="{mode}"]')
            check_tab(page, mode)
            check_count(tunnel, 15)
            assert page.locator('#presence-dialog').evaluate('el => el.scrollWidth <= el.clientWidth')
        page.click('#presence-close')
        pw.expect(page.locator('#presence-dialog')).to_be_hidden()
    for mode in ('keys', 'active'):
        page.click(f'[data-presence="{mode}"]')
        check_tab(page, mode)
        check_count(tunnel, 15)
        page.keyboard.press('Escape')
        pw.expect(page.locator('#presence-dialog')).to_be_hidden()


def test_gateway_shortcut_refresh_and_failed_inventory_clear_old_users(presence15):
    page, h = presence15.page, presence15.h
    tunnel = group(page, ONE)
    page.click(f'[data-presence-gateway="{ONE}"]')
    check_tab(page, 'online')
    check_count(tunnel, 2)
    pw.expect(tunnel.locator('[data-username="alice"]')).to_be_visible()
    pw.expect(tunnel.locator('[data-username="paid01"]')).to_be_visible()
    rows = [{'ID': 4, 'State': 'connected', 'Username': 'paid03', 'IP': IP[ONE], 'vhost': ONE}]
    prior = h.run

    def run(args, *a, **kw):
        if args == ['occtl', '--json', 'show', 'users']:
            return SimpleNamespace(stdout=json.dumps(rows), returncode=int(rows is None))
        return prior(args, *a, **kw)

    h.run = run
    with page.expect_response(BASE + PRESENCE):
        page.click('#presence-refresh')
    check_count(tunnel, 1)
    pw.expect(tunnel.locator('[data-username="paid03"]')).to_be_visible()
    pw.expect(tunnel.locator('[data-username="alice"]')).to_have_count(0)
    rows = None
    with page.expect_response(BASE + PRESENCE):
        page.click('#presence-refresh')
    pw.expect(page.locator('#presence-list [data-username]')).to_have_count(0)
    pw.expect(tunnel.locator('summary .presence-count')).to_contain_text('—')
    rows = []
    with page.expect_response(BASE + PRESENCE):
        page.click('#presence-refresh')
    check_count(tunnel, 0)
    page.click('#presence-close')
    pw.expect(page.locator('#presence-dialog')).to_be_hidden()
    pw.expect(page.locator('#access-dialog')).to_be_hidden()
    assert page.get_attribute('body', 'data-view') == 'nodes'


def test_failed_refresh_then_identical_success_repopulates_the_list(presence15):
    page = presence15.page
    page.click(f'[data-presence-gateway="{ONE}"]')
    tunnel = group(page, ONE)
    check_count(tunnel, 2)
    pw.expect(tunnel.locator('[data-username="alice"]')).to_be_visible()
    page.route(BASE + PRESENCE, lambda route: route.fulfill(status=503, json={'error': 'unavailable'}), times=1)
    with page.expect_response(BASE + PRESENCE) as failure:
        page.click('#presence-refresh')
    assert failure.value.status == 503
    pw.expect(page.locator('#presence-note')).to_have_text(page.evaluate("t('presenceError')"))
    pw.expect(page.locator('#presence-list')).to_be_empty()
    pw.expect(page.locator('#presence-time')).to_be_empty()
    # The next snapshot is byte-for-byte identical in all displayed rows.
    # A cached copy of the pre-failure markup must not suppress the render.
    with page.expect_response(BASE + PRESENCE) as refreshed:
        page.click('#presence-refresh')
    assert refreshed.value.status == 200
    pw.expect(page.locator('#presence-note')).to_be_hidden()
    check_count(tunnel, 2)
    pw.expect(tunnel.locator('[data-username="alice"]')).to_be_visible()
    pw.expect(tunnel.locator('[data-username="paid01"]')).to_be_visible()
    page.click('#presence-close')
    pw.expect(page.locator('#presence-dialog')).to_be_hidden()
    pw.expect(page.locator('#presence-list')).to_be_empty()


def test_live_node_and_gateway_sessions_are_independent_of_assignments(panel):
    page, calls = panel
    policy = tunnel_dashboard(page)
    node_id = 'e' * 24
    # One customer has a session on both the node and the main server.
    # member00 is assigned to old, but the currently observed session is on next.
    report = {
        'revision': policy['revision'], 'server_time': int(time.time()), 'coverage_complete': True,
        'servers': [
            {'kind': 'local', 'id': 'local', 'host': 'main.test', 'available': True, 'users': {'member13': 1}},
            {'kind': 'node', 'id': node_id, 'name': 'Node A', 'host': 'node.test', 'available': True,
             'users': {'member13': 1, 'member14': 2}},
            {'kind': 'tunnel', 'id': 'next', 'host': 'next.example.test', 'available': True,
             'users': {'member00': 1}},
            {'kind': 'tunnel', 'id': 'old', 'host': 'published.example.test', 'available': True, 'users': {}},
        ]}
    page.route(BASE + PRESENCE, lambda route: route.fulfill(json=report))
    page.click('[data-presence="online"]')
    check_count(group(page, node_id), 2)
    check_count(group(page, 'local'), 1)
    check_count(group(page, 'old'), 0)
    check_count(group(page, 'next'), 1)
    # Three distinct customers, five sessions. Counting the per-server users gives four.
    pw.expect(page.locator('#presence-summary')).to_contain_text(re.compile(r'\b3\b.*\b5\b'))
    pw.expect(group(page, 'next').locator('[data-username="member00"]')).to_have_count(1)
    pw.expect(group(page, 'old').locator('[data-username="member00"]')).to_have_count(0)
    for server in ('local', node_id):
        pw.expect(group(page, server).locator('[data-username="member13"]')).to_have_count(1)
    page.click('[data-presence-tab="active"]')
    check_count(group(page, 'old'), 11)  # member01 is disabled
    page.click('[data-presence-tab="keys"]')
    check_count(group(page, 'old'), 12)
    pw.expect(group(page, 'old').locator('[data-username="member00"]')).to_have_count(1)
    page.click('[data-presence-tab="online"]')
    # Old sessions cannot be applied to a replacement account with the same username.
    report['revision'] = 'stale-revision'
    page.click('#presence-refresh')
    pw.expect(page.locator('#presence-note')).to_have_text(page.evaluate("t('presenceError')"))
    pw.expect(page.locator('#presence-list')).to_be_empty()
    page.click('#presence-close')
    assert not [path for path, method, _ in calls if method != 'GET']
