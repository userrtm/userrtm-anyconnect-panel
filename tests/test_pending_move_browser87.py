"""Network-isolated Chromium checks for individual moves and delayed confirmation."""
import time

from test_ui_browser import BASE, LABELS, browser, fits, panel, pw, show_customer_info, tunnel_dashboard


def customers(page):
    page.add_init_script("localStorage.setItem('oc-customer-refresh', '0')")
    policy = tunnel_dashboard(page)
    page.evaluate("() => { language='tr'; applyLanguage(); }")
    page.fill('#customer-search', 'member00')
    return policy, page.locator('details[data-user=member00]')


def test_single_picker_submits_only_this_account_and_waits_for_confirmation(panel):
    page, _ = panel
    policy, row = customers(page)
    node = {'id': 'e'*24, 'name': 'East', 'host': 'east.example.test', 'ready': True, 'port': 443}
    page.route(BASE + '/api/nodes/access', lambda r: r.fulfill(json={'revision':'node-rev', 'nodes':[node]}))
    calls = []

    def review(route):
        calls.append(route.request.post_data_json)
        request = calls[-1]
        if request['preview']:
            return route.fulfill(json={
                'preview_token':'a'*72, 'expires_at':int(time.time())+120, 'online_count':2,
                'disconnect_count':0, 'changes':[], 'blocked':[],
                'pending':[dict(username='member00', sessions=2, before_nodes=[], after_nodes=[node['id']],
                                before_tunnels=['old'], after_tunnels=[])]})
        route.fulfill(status=409,json={'code':'move_pending'})

    page.route(BASE + '/api/server-access', review)
    row.locator('summary').click()
    row.locator('[data-menu-toggle]').click()
    row.locator('[data-action=server-move]').click()
    pw.expect(page.locator('#access-group')).to_be_hidden()
    pw.expect(page.locator('#access-title')).to_contain_text('member00')
    assert page.locator('#access-mode option').evaluate_all(
        'opts=>opts.filter(o=>!o.hidden).map(o=>o.value)') == ['move-server','move-permitted']
    pw.expect(page.locator('#access-mode')).to_have_value('move-server')
    pw.expect(page.locator('#move-target option').last).to_contain_text('East · east.example.test')
    page.select_option('#move-target','@node:' + node['id'])
    page.click('#access-submit')
    pw.expect(page.locator('#access-impact')).to_contain_text('Bekleyecek 1')
    pw.expect(page.locator('#access-change-list .move-pending')).to_contain_text('East')
    pw.expect(page.locator('#access-change-list .move-pending')).to_contain_text('Taşıma bekliyor')
    pw.expect(page.locator('#access-change-list .move-pending')).to_contain_text('2')
    assert calls == [dict(members=[dict(username='member00',expected_profile='0'*43)],mode='node',
                          nodes=[node['id']],tunnels=[],revision=policy['revision'],node_revision='node-rev',
                          preview=True)]
    page.click('#cancel-action')
    pw.expect(page.locator('#move-target')).to_have_value('@node:' + node['id'])
    page.click('#access-submit')
    page.click('#submit-action')
    pw.expect(page.locator('#access-error')).to_have_text(page.evaluate("t('move_pending')"))
    assert calls[1] == calls[0] and calls[2] == dict(calls[0],preview=False,preview_token='a'*72)
    fits(page)
    page.click('#access-cancel')
    page.click('#customer-bulk-access')
    pw.expect(page.locator('#access-group')).to_be_visible()
    assert page.locator('#access-mode option[value=add]').evaluate('o=>!o.hidden && !o.disabled')


def test_pending_status_target_and_stale_cancel_do_not_expose_or_overwrite_identifiers(panel):
    page, _ = panel
    _, row = customers(page)
    target = '<img src=x>' + 'very-long.'*10 + 'example.test'
    move = dict(id='b'*32,target=target, status='online',queued_at=int(time.time()),ready_after=0)
    page.evaluate("""move => {
        cachedState.users[0].pending_move = move;
        renderUsers(cachedState.users);
    }""", move)
    page.fill('#customer-search','')
    page.select_option('#customer-filter','moving')
    pw.expect(page.locator('.customer-detail')).to_have_count(1)
    if page.viewport_size['width'] < 650:
        page.set_viewport_size(dict(width=320,height=700))
    row.locator('summary').click()
    show_customer_info(row)
    for lang in LABELS:
        page.evaluate("lang=>{ language=lang; applyLanguage(); }",lang)
        text = page.evaluate("t('movePending87')")
        assert text != 'movePending87'
        summary = row.locator('.pending-move-summary')
        pw.expect(summary).to_be_visible()
        pw.expect(summary).to_contain_text(text + ' → ' + target)
        assert summary.evaluate("""el => {
            const range = document.createRange();
            range.setStart(el.firstChild,0);
            range.setEnd(el.firstChild,t('movePending87').length);
            return range.getBoundingClientRect().right <= el.getBoundingClientRect().right;
        }""")
        assert page.evaluate("activityLabel('Müşterilerin sunucu erişimi kaydedildi') === t('moveAccessEvent87')")
        assert page.evaluate("activityLabel('Bekleyen müşteri taşıması iptal edildi') === t('moveCancelled87')")
        pw.expect(row.locator('.pending-move-info')).to_contain_text(target)
        assert not row.locator('img').count() and move['id'] not in row.inner_html()
        fits(page)
    for state,key in [('waiting','moveCheck87'),('unavailable','moveUnavailable87'),('changed','moveChanged87')]:
        page.evaluate("""s => {
            cachedState.users[0].pending_move.status = s;
            renderUsers(cachedState.users);
        }""",state)
        pw.expect(row.locator('.pending-move-info')).to_contain_text(page.evaluate("key=>t(key)",key))
    assert page.evaluate("pendingDestination({general:true}) === t('generalRouteHeading')")
    assert page.evaluate("pendingDestination({node_all:true}) === t('nodeAll')")
    assert page.evaluate("pendingDestination({tunnel_all:true}) === t('accessAll')")
    calls = []

    def cancel(route):
        calls.append(route.request.post_data_json)
        route.fulfill(status=409,json=dict(code='move_changed'))

    page.route(BASE + '/api/server-access/cancel',cancel)
    row.locator('.pending-move-info button').click()
    pw.expect(page.locator('#action-message')).to_contain_text(target)
    page.click('#cancel-action')
    assert not calls
    row.locator('.pending-move-info button').click()
    page.click('#submit-action')
    # The refreshed fixture no longer lists a pending move.
    pw.expect(row).to_have_count(0)
    assert calls == [dict(username='member00', expected_profile='0'*43, move_id=move['id'])]


def test_legacy_tunnel_review_includes_pending_only_changes(panel):
    page, _ = panel
    _, row = customers(page)
    seen = []

    def tunnel(route):
        seen.append(route.request.post_data_json)
        if seen[-1].get('preview'):
            return route.fulfill(json=dict(preview_token='c'*72, expires_at=int(time.time())+120,
                changes=[], pending=[dict(username='member00',before=['old'],after=['next'],sessions=1)],
                disconnect_count=0))
        route.fulfill(json={'queued':1})

    page.route(BASE + '/api/users/member00/tunnel',tunnel)
    row.locator('summary').click()
    # Exercise the legacy tunnel-only path independently of the mixed editor.
    page.evaluate("openTunnelAccess(undefined,'member00')")
    page.select_option('#access-target','next')
    page.click('#access-submit')
    pw.expect(page.locator('#access-change-list .move-pending')).to_contain_text('next.example.test')
    pw.expect(page.locator('#access-impact')).to_contain_text('Bekleyecek 1')
    assert 'kesilebilir' not in page.inner_text('#action-form')
    pw.expect(page.locator('#action-form')).to_contain_text(page.evaluate("t('moveQueue87')"))
    page.click('#submit-action')
    pw.expect(page.locator('#access-dialog')).to_be_hidden()
    assert len(seen)==2 and seen[1]['preview_token']=='c'*72
    # A separate security revocation can cancel a pending request.
    page.evaluate("""() => renderAccessChanges({
        changes:[{username:'member00',before:['old'],after:[],cancel_pending:true}],
        expires_at:Math.trunc(Date.now()/1000)+90, disconnect_count:1
    },cachedState.tunnel_policy)""")
    pw.expect(page.locator('#access-change-list b')).to_have_text(page.evaluate("t('moveRevoke87')"))
