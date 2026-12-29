"""The immediate choice belongs to exactly one review of one account."""
import time

from test_pending_move_browser87 import customers
from test_ui_browser import BASE, browser, fits, panel, pw


def test_immediate_requires_warning_and_resets_to_wait(panel):
    page, _ = panel
    _, row = customers(page)
    page.route(BASE + '/api/nodes/access', lambda r: r.fulfill(json={'revision':'node-rev', 'nodes':[]}))
    calls = []

    def review(route):
        request = route.request.post_data_json
        calls.append(request)
        if request['preview']:
            return route.fulfill(json={
                'preview_token':'c'*72, 'expires_at':int(time.time())+120, 'online_count':2,
                'disconnect_count':1, 'changes':[dict(username='member00', sessions=2, before_nodes=[],
                after_nodes=[], before_tunnels=['old'], after_tunnels=['next'])],
                'blocked':[], 'pending':[], 'remote_pending':True})
        route.fulfill(json={'applied':1, 'queued':0, 'remote_pending':True})

    def enter():
        row.locator('[data-menu-toggle]').click()
        row.locator('[data-action=server-move]').click()
        pw.expect(page.locator('#move-timing')).to_have_value('wait')
        pw.expect(page.locator('#access-hint')).to_contain_text('kapatması beklenir')

    page.route(BASE + '/api/server-access', review)
    row.locator('summary').click()
    enter()
    page.select_option('#move-target','next')
    page.select_option('#move-timing','now')
    pw.expect(page.locator('#access-hint')).to_contain_text('kesilebilir')
    pw.expect(page.locator('#access-hint')).not_to_contain_text('korunur')
    page.click('#access-submit')
    pw.expect(page.locator('#action-title')).to_have_text('Hemen taşı')
    pw.expect(page.locator('#action-message')).to_contain_text('oturum sayısı 1')
    pw.expect(page.locator('#action-message')).to_contain_text('eşitlemede')
    pw.expect(page.locator('#access-change-list')).to_contain_text('next.example.test')
    pw.expect(page.locator('#submit-action.danger')).to_be_visible()
    assert len(calls) == 1 and calls[0]['preview'] and calls[0]['timing'] == 'now'
    assert calls[0]['members'] == [{'username':'member00','expected_profile':'0'*43}]
    assert calls[0]['nodes'] == [] and calls[0]['tunnels'] == ['next']
    fits(page)
    page.click('#cancel-action')
    page.click('#access-cancel')
    assert len(calls) == 1
    page.click('#customer-bulk-access')
    pw.expect(page.locator('#move-timing')).to_be_hidden()
    pw.expect(page.locator('#move-timing')).to_be_disabled()
    pw.expect(page.locator('#access-hint')).to_contain_text('korunur')
    page.click('#access-cancel')
    enter()
    page.select_option('#move-target','next')
    page.select_option('#move-timing','now')
    page.click('#access-submit')
    page.click('#submit-action')
    pw.expect(page.locator('#access-dialog')).to_be_hidden()
    assert calls == [calls[0], calls[0], dict(calls[0],preview=False,preview_token='c'*72)]
