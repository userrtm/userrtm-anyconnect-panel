"""One compact per-customer editor. No live customers, network or VPN services."""
import time

from test_node_access74 import apply, sync
from test_node_browser74 import nodes
from test_server_access86 import with_inventory
from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import ONE, customer, hub, installed
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw, tunnel_dashboard


def open_editor(page, name):
    page.fill('#customer-search', name)
    row = page.locator(f'details[data-user="{name}"]')
    if not row.evaluate('row => row.open'):
        row.locator('summary').click()
    row.locator('[data-menu-toggle]').click()
    pw.expect(row.locator('[data-action=nodes], [data-action=tunnel]')).to_have_count(0)
    pw.expect(row.locator('[data-action=server-move]')).to_be_visible()
    row.locator('[data-action=server-access]').click()
    editor = row.locator('.customer-access')
    pw.expect(editor.locator('[data-access-save]')).to_be_visible()
    pw.expect(row.locator('[data-action=server-access]')).to_have_attribute('aria-expanded','true')
    return editor


def commit(page, editor):
    with page.expect_response('**/api/server-access') as preview:
        editor.locator('[data-access-save]').click()
    assert preview.value.ok, preview.value.text()
    pw.expect(page.locator('#access-change-list')).to_be_visible()
    with page.expect_response('**/api/server-access') as response:
        page.click('#submit-action')
    assert response.value.ok, response.value.text()
    pw.expect(editor).to_have_count(0)
    page.evaluate('async () => { if (customerSyncRequest) await customerSyncRequest; }')
    return preview.value.request.post_data_json


def test_one_account_can_use_tunnel_and_node_then_all_then_a_single_tunnel(nodes):
    page, h, east, west = nodes
    with_inventory(h)
    before = h.load_meta()['users']
    page.evaluate("showView('customers')")
    editor = open_editor(page, 'paid02')
    pw.expect(editor.locator('.customer-access-list input:checked')).to_have_count(1)
    editor.locator(f'input[value="{east["id"]}"]').check()
    pw.expect(editor.locator('input[value=local]')).to_have_count(0)
    for value in (ONE, 'east.example.test', 'west.example.test'):
        pw.expect(editor.locator('.customer-access-list')).to_contain_text(value)
    mask = editor.locator('input[type=search]')
    mask.fill('EaSt.ExAmple')
    pw.expect(editor.locator('.customer-access-list label')).to_have_count(1)
    # A filtered-out grant must still be submitted. Dismissing a preview keeps the draft.
    editor.locator('[data-access-save]').click()
    pw.expect(page.locator('#access-change-list')).to_contain_text(ONE)
    pw.expect(page.locator('#access-change-list')).to_contain_text('east.example.test')
    page.click('#cancel-action')
    pw.expect(mask).to_have_value('EaSt.ExAmple')
    assert h.load_meta()['users'] == before
    body = commit(page, editor)
    assert body['mode'] == 'access' and not body['general'] and body['nodes'] == [east['id']]
    assert body['tunnels'] == [ONE] and 'timing' not in body
    assert h.load_meta()['users'] == {**before, 'paid02':dict(before['paid02'], nodes=[east['id']])}
    sync(h,east)
    sync(h,west)

    editor = open_editor(page, 'paid02')
    editor.locator('input[name=node_all]').check()
    editor.locator('input[name=tunnel_all]').check()
    assert editor.locator('.customer-access-list input:checked').count() == 3
    body = commit(page, editor)
    assert body['node_all'] and body['tunnel_all'] and body['nodes'] == body['tunnels'] == []
    user = h.load_meta()['users']['paid02']
    assert user['tunnel_all'] and user['node_all'] and 'nodes' not in user
    sync(h,east)
    sync(h,west)

    editor = open_editor(page, 'paid02')
    editor.locator('input[name=node_all]').uncheck()
    editor.locator('input[name=tunnel_all]').uncheck()
    pw.expect(editor.locator('[data-access-save]')).to_be_disabled()
    pw.expect(editor.locator('input[name=general]')).not_to_be_checked()
    editor.locator(f'input[value="{ONE}"]').check()
    body = commit(page, editor)
    assert body['tunnels'] == [ONE] and not any(body[k] for k in ('node_all','tunnel_all','general','nodes'))
    assert h.load_meta()['users'] == before
    h.close_tunnel_sessions.assert_not_called()


def test_explicit_legacy_local_grant_is_preserved_in_order_without_becoming_a_target(nodes):
    page, h, east, west = nodes
    with_inventory(h)
    apply(h, 'selected', [east['id'],'local'], users=['paid02'])
    sync(h,east)
    page.evaluate("showView('customers')")
    editor = open_editor(page, 'paid02')
    pw.expect(editor.locator('input[value=local]')).to_have_count(0)
    pw.expect(editor.locator('.customer-access-hint')).to_have_text(page.evaluate("t('accessLocal90')"))
    editor.locator(f'input[value="{east["id"]}"]').uncheck()
    editor.locator(f'input[value="{west["id"]}"]').check()
    body = commit(page, editor)
    assert body['nodes'] == [west['id'],'local'] and body['tunnels'] == [ONE]
    assert h.load_meta()['users']['paid02']['nodes'] == [west['id'],'local']


def test_add_all_tunnels_then_a_second_node_while_connected(nodes):
    page, h, east, west = nodes
    registry = h.load_nodes()
    registry['nodes'][east['id']]['name'] = '7'
    registry['nodes'][west['id']]['name'] = '2'
    h.save_nodes(registry)
    meta = h.load_meta()
    meta['users']['alice']['nodes'] = [east['id']]
    h.save_meta(meta)
    assert 'alice' in sync(h, east) and 'alice' not in sync(h, west)
    sessions = h.read_tunnel_sessions()
    assert any(row['Username'] == 'alice' for row in sessions)
    inventory = with_inventory(h)
    inventory.return_value = [dict(row, raw_connected_at=int(time.time())) for row in sessions]
    page.route(BASE + '/api/telemetry', lambda route: route.fulfill(json=dict(
        server_time=int(time.time()), available=True, recording=True,
        users={'alice': {'sessions': sum(row['Username'] == 'alice' for row in sessions)}})))
    page.evaluate("load()")
    page.evaluate("showView('customers')")
    page.evaluate("refreshTelemetry()")
    row = page.locator('details[data-user="alice"] summary')

    def add(selector, adding_node):
        editor = open_editor(page, 'alice')
        pw.expect(row).to_contain_text('Çevrimiçi')
        pw.expect(editor.locator(f'input[value="{east["id"]}"]')).to_be_checked()
        if adding_node:
            pw.expect(editor.locator('input[name=tunnel_all]')).to_be_checked()
        editor.locator(selector).check()
        with page.expect_response('**/api/server-access') as preview:
            editor.locator('[data-access-save]').click()
        assert preview.value.ok and preview.value.json()['changes'][0]['expanded']
        assert preview.value.json()['online_count'] is None
        pw.expect(page.locator('#action-title')).to_have_text('Erişim eklensin mi?')
        pw.expect(page.locator('#access-impact')).to_have_text('İzinler hemen kaydedilecek')
        pw.expect(page.locator('#submit-action')).to_have_text('Erişim ekle')
        message = page.inner_text('#action-message')
        assert 'açık VPN bağlantıları korunur' in message
        assert ('eşitleme' in message) == adding_node
        review = page.inner_text('#access-changes')
        assert 'Tüm tüneller' in review and '7 · east.example.test' in review
        assert ('2 · west.example.test' in review) == adding_node
        assert not any(word in message + review for word in ('Taşıma', 'Bekleyecek', 'kapatınca', 'null'))
        fits(page)
        with page.expect_response('**/api/server-access') as result:
            page.click('#submit-action')
        assert result.value.ok and result.value.json()['applied'] == 1 and not result.value.json()['queued']
        pw.expect(page.locator('#toast')).to_have_text('Erişim eklendi.')
        page.evaluate('async () => { if (customerSyncRequest) await customerSyncRequest; }')
        assert 'pending_move' not in h.load_meta()['users']['alice']
        assert h.read_tunnel_sessions() == sessions
        pw.expect(row).to_contain_text('Çevrimiçi')

    add('input[name=tunnel_all]', False)
    sync(h, east)
    sync(h, west)
    add(f'input[value="{west["id"]}"]', True)
    user = h.load_meta()['users']['alice']
    assert user['tunnel_all'] and user['nodes'] == [east['id'], west['id']]
    assert 'alice' in sync(h, east) and 'alice' in sync(h, west)
    h.close_tunnel_sessions.assert_not_called()


def sample(page):
    page.add_init_script("localStorage.setItem('oc-customer-refresh','0')")
    policy = tunnel_dashboard(page)
    policy['gateways'][0].update(alias='Zenvigo 1',registered_at=200,eligible=True)
    policy['gateways'][1].update(alias='Last tunnel',eligible=True)
    page.evaluate("""p => {
        cachedState.tunnel_policy=p;
        cachedState.users[0].favorite_id='a'.repeat(64);
        renderUsers(cachedState.users);
    }""", policy)
    view = dict(revision='c'*64, customers=[dict(
        username='member00',favorite_id='a'*64, nodes=[], tunnels=['old'], general=False)],
        nodes=[
            dict(id='b'*24,name='Amsterdam 7',host='seven.example.test',ready=True,registered_at=100),
            dict(id='c'*24,name='İstanbul 8',host='eight.example.test',ready=True,registered_at=300),
            dict(id='d'*24,name='<img src=x>',host='n.'*80+'example.test',ready=False),
            dict(id='local',name='local',host='private.example.test',ready=True)
        ])
    page.route(BASE + '/api/nodes/access',lambda route:route.fulfill(json=view))
    return view


def test_unified_inline_menu_sort_search_and_cancel_in_every_language(panel):
    page, calls = panel
    sample(page)
    if page.viewport_size['width'] < 500:
        page.set_viewport_size(dict(width=320,height=700))
    for language in LABELS:
        page.evaluate("lang=>{ language=lang; applyLanguage(); }",language)
        editor = open_editor(page,'member00')
        # This fixture initially has tunnels only. Verify the combined order
        # after the scoped response has populated the missing node directory.
        pw.expect(editor).to_have_attribute('aria-busy', 'false')
        assert page.evaluate("t('accessTitle90')") != 'accessTitle90'
        assert not editor.locator('img, input[value=local]').count()
        assert editor.locator('.customer-access-list strong').all_text_contents()[:3] == [
            'İstanbul 8','Zenvigo 1','Amsterdam 7']
        assert editor.evaluate('e=>e.closest(".customer-more-menu").scrollWidth<=e.closest(".customer-more-menu").clientWidth')
        pw.expect(editor.locator('input[value=down]')).to_be_disabled()
        pw.expect(editor.locator('input[value=old]')).to_be_checked()
        mask = editor.locator('input[type=search]')
        mask.fill('istanbul')
        pw.expect(editor.locator('.customer-access-list strong')).to_have_text('İstanbul 8')
        mask.fill('')
        editor.locator('select').select_option('name')
        fits(page)
        editor.locator('[data-access-cancel]').click()
        pw.expect(editor).to_have_count(0)
        page.keyboard.press('Escape')
    assert all(method != 'POST' for _,method,_ in calls)


def test_preview_pending_escape_explicit_general_and_expired_confirmation(panel):
    page, _ = panel
    sample(page)
    seen = []

    def preview(route):
        seen.append(route.request.post_data_json)
        if not seen[-1]['preview']:
            return route.fulfill(status=409,json={'code':'node_changed'})
        route.fulfill(json=dict(preview_token='c'*72, expires_at=int(time.time())+120,changes=[],
            pending=[dict(username='member00',before_nodes=[],before_tunnels=['old'],after_nodes=[],
                          after_tunnels=[],after_general=True,sessions=1)],
            blocked=[], online_count=1, disconnect_count=0))

    page.route(BASE + '/api/server-access',preview)
    editor = open_editor(page,'member00')
    editor.locator('input[value=old]').uncheck()
    save = editor.locator('[data-access-save]')
    pw.expect(save).to_be_disabled()
    editor.locator('[name=general]').check()
    save.click()
    pw.expect(page.locator('#access-change-list .move-pending')).to_contain_text(page.evaluate("t('generalRouteHeading')"))
    page.keyboard.press('Escape')
    pw.expect(save).to_be_enabled()
    assert len(seen)==1 and seen[0]['general'] and seen[0]['preview']
    save.click()
    page.click('#submit-action')
    pw.expect(editor.locator('[role=alert]')).to_have_text(page.evaluate("t('node_changed')"))
    assert seen[2] == dict(seen[0],preview=False,preview_token='c'*72)


def test_stale_policy_and_cancelled_editor_cannot_replace_the_next_draft(panel):
    page, calls = panel
    view = sample(page)
    page.select_option('#customer-page-size','25')
    page.evaluate("""() => {
        const previous = api;
        window.replies90 = [];
        api = (path, ...args) => path === '/api/nodes/access'
            ? new Promise(resolve => replies90.push(resolve)) : previous(path,...args);
    }""")
    row = page.locator('details[data-user="member00"]')
    row.locator('summary').click()
    row.locator('[data-menu-toggle]').click()
    toggle = row.locator('[data-action=server-access]')
    toggle.click()
    toggle.click()
    pw.expect(row.locator('.customer-access')).to_have_count(0)
    if page.viewport_size['width'] > 650:
        # Chromium may scroll to the focused toggle after the editor folds.
        page.evaluate("window.scrollBy(0, 75)")
        page.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
        pw.expect(toggle).to_be_visible()
    toggle.click()
    page.evaluate('view => replies90[1](view)',view)
    editor = row.locator('.customer-access')
    editor.locator('input[name=tunnel_all]').check()
    page.evaluate('replies90[0]({})')
    pw.expect(editor.locator('input[name=tunnel_all]')).to_be_checked()
    page.evaluate("cachedState.tunnel_policy.revision='updated'")
    editor.locator('[data-access-save]').click()
    pw.expect(editor.locator('[role=alert]')).to_have_text(page.evaluate("t('node_changed')"))
    assert not [path for path, method, _ in calls if method == 'POST']
    if page.viewport_size['width'] > 650:
        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        pw.expect(row.locator('.customer-more-menu')).to_be_hidden()
