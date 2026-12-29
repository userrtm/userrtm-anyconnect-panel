"""Offline v1.8.51 access picker against Chromium and isolated local panel files."""
import time

from test_server_access86 import with_inventory
from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import ONE, TWO, assign, call, card, customer, hub, installed, publish
from test_ui_browser import LABELS, browser, fits, panel, pw, tunnel_dashboard


def test_access_preview_apply_filter_and_revoke(dashboard15):
    page, h = dashboard15.page, dashboard15.h
    before = {path: path.read_bytes() for path in (h.META, h.TUNNEL)}
    try:
        enrollment = call(h, 'tunnel_enroll', domain=TWO, public_ip='1.1.1.1', automatic=True)
        call(h, 'tunnel_sync', key=enrollment['key'], wireguard_key='B' * 43 + '=',
             forwarding_ready=True, checks={'wg_handshake': True, 'wg_handshake_at': int(time.time())})
        publish(h, TWO)
        assign(h, TWO)
        page.click('#refresh-nodes')
        pw.expect(page.locator(f'[data-access-id="{TWO}"]')).to_be_enabled()
        page.click('#gateway-bulk-access')
        for name in ('paid02', 'paid03'):
            page.fill('#access-search', name)
            page.click('#access-select')
        second = page.locator(f'#access-tunnels input[value="{TWO}"]')
        second.check()
        page.click('#access-submit')
        changes = page.locator('#access-change-list')
        for text in ('paid02', 'paid03', ONE, TWO):
            pw.expect(changes).to_contain_text(text)
        assert 'alice' not in changes.inner_text()
        assert card(h, TWO)['count'] == 0
        fits(page)
        page.click('#cancel-action')
        second.uncheck()
        assert page.is_hidden('#access-changes')
        second.check()
        page.click('#access-submit')
        page.click('#submit-action')
        pw.expect(page.locator('#access-dialog')).to_be_hidden()
        page.wait_for_function('cachedState.users.find(u => u.username==="paid02").tunnels.length === 2')
        assert card(h, TWO)['count'] == 2

        # A legacy group save must leave both grants in place.
        page.click(f'[data-server-key="tunnel:{TWO}"] summary')
        page.click(f'[data-access-id="{TWO}"]')
        pw.expect(page.locator('#access-members input:checked')).to_have_count(2)
        page.click('#access-submit')
        pw.expect(page.locator('#access-dialog')).to_be_hidden()
        assert card(h, ONE)['count'] == 15
        page.click('#panel-menu > summary')
        page.click('a[href="#customers"]')
        page.select_option('#tunnel-filter', '@multi')
        pw.expect(page.locator('.customer-detail')).to_have_count(2)
        row = page.locator('details[data-user=paid02]')
        row.locator('summary').click()
        row.locator('[data-menu-toggle]').click()
        with_inventory(h)
        row.locator('[data-action=server-access]').click()
        pw.expect(row.locator('.customer-access-list input:checked')).to_have_count(2)
        row.locator('.customer-access [name=tunnel_all]').check()
        row.locator('[data-access-save]').click()
        pw.expect(changes).to_contain_text(page.evaluate("t('accessAll')"))
        page.click('#submit-action')
        pw.expect(page.locator('#action-dialog')).to_be_hidden()
        # The changed customer is no longer in the multiple-tunnels filter.
        pw.expect(row).to_have_count(0)
        page.select_option('#tunnel-filter', '@all')
        pw.expect(row).to_be_visible()
        assert h.load_meta()['users']['paid02']['tunnel_all']
        page.click('#customer-bulk-access')
        assert page.input_value('#access-filter') == '@all'
        page.click('#access-select')
        page.select_option('#access-mode', 'remove')
        first = page.locator(f'#access-tunnels input[value="{ONE}"]')
        first.check()
        second.check()
        page.click('#access-submit')
        pw.expect(page.locator('#access-error')).to_have_text(page.evaluate("t('accessLast')"))
        assert page.is_hidden('#access-changes')
        first.uncheck()
        page.click('#access-submit')
        pw.expect(changes).to_contain_text('paid02')
        assert 'paid03' not in changes.inner_text()
        page.click('#submit-action')
        pw.expect(page.locator('#access-dialog')).to_be_hidden()
        pw.expect(page.locator('.customer-detail')).to_have_count(0)
        assert card(h, TWO)['count'] == 1
        assert h.load_meta()['users']['paid02']['tunnel'] == ONE
    finally:
        for path, data in before.items():
            path.write_bytes(data)


def test_create_multi_all_and_translations(panel):
    page, calls = panel
    policy = tunnel_dashboard(page)
    for row in policy['gateways']:
        row['eligible'] = True
    page.evaluate('load()')
    for mode in ('@multi', '@all'):
        page.click('#show-add')
        page.select_option('#new-tunnel', mode)
        if mode == '@multi':
            for key in ('old', 'next'):
                page.check(f'#new-tunnel-list input[value="{key}"]')
            assert page.locator('#new-tunnel-list input[value="down"]').is_disabled()
            page.evaluate('load()')
            assert page.locator('#new-tunnel-list input:checked').count() == 2
        else:
            assert page.is_hidden('#new-tunnel-list')
        page.fill('#add-form [name=username]', mode[1:] + 'account')
        page.fill('#add-form [name=password]', 'sample-password')
        fits(page)
        page.click('#add-form [type=submit]')
        pw.expect(page.locator('#add-form')).to_be_hidden()
        body = [body for path, method, body in calls if path == '/api/users' and method == 'POST'][-1]
        assert 'tunnel' not in body and body['tunnel_revision'] == 'rev-1'
        if mode == '@multi':
            assert body['tunnels'] == ['old', 'next'] and 'tunnel_all' not in body
        else:
            assert body['tunnel_all'] and 'tunnels' not in body

    for language in LABELS:
        page.click('#panel-menu > summary')
        page.select_option('#language-select', language)
        page.click('#panel-menu > summary')
        page.click('#customer-bulk-access')
        assert page.inner_text('#access-title') == page.evaluate("t('accessBulk')")
        assert page.inner_text('#access-submit') == page.evaluate("t('save')")
        page.select_option('#access-mode', 'all')
        assert page.inner_text('#access-hint') == page.evaluate("t('accessAllHint')")
        fits(page)
        page.click('#access-cancel')
