"""Server cards, target selection and explicit confirmation through Flask and the panel helper."""
import time

import pytest

from test_node_access74 import sync
from test_node_browser74 import nodes
from test_server_access86 import with_inventory
from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import ONE, TWO, assign, call, customer, hub, installed, publish
from test_ui_browser import BASE, browser, fits, panel, pw


def choose(page, *users):
    for name in users:
        page.fill('#access-search', name)
        page.click('#access-select')


@pytest.mark.parametrize('width', [360, 1440])
def test_exclusive_node_target_and_queue_in_use(nodes, width):
    page, h, east, west = nodes
    page.set_viewport_size(dict(width=width, height=800))
    pw.expect(page.locator('#nodes [role=tablist]')).to_have_count(0)
    pw.expect(page.locator('#server-count')).to_have_text('3')
    pw.expect(page.locator('#tunnel-access-list .node-card')).to_have_count(2)
    pw.expect(page.locator('#tunnel-access-list .access-card')).to_be_visible()
    box = lambda item: page.locator('#' + item).bounding_box()
    panel = box('server-groups')
    assert box('general-access')['y'] >= panel['y'] + panel['height'] - 1
    assert page.inner_text('#general-summary').strip()
    fits(page)
    page.click(f'[data-node="{east["id"]}"] .server-tools > summary')
    page.click(f'[data-move-node="{east["id"]}"]')
    pw.expect(page.locator('#access-mode')).to_have_value('move-server')
    pw.expect(page.locator('#move-target')).to_have_value('@node:' + east['id'])
    pw.expect(page.locator('#move-target-field span')).to_have_text('Hedef sunucu')
    pw.expect(page.locator('#move-target option').first).to_have_text('Sunucu seç')
    assert page.locator('#move-target option').evaluate_all('xs => xs.map(x=>x.value).sort()') == sorted(['', ONE, '@node:' + east['id'], '@node:' + west['id']])
    for server, label in ((east, 'east'), (west, 'west')):
        option = page.locator(f'#move-target option[value="@node:{server["id"]}"]')
        pw.expect(option).to_contain_text('Node · ' + label + ' · ' + label + '.example.test')
    pw.expect(page.locator(f'#move-target option[value="{ONE}"]')).to_contain_text('Tünel · ')
    page.select_option('#move-target', ONE)
    page.select_option('#move-target', '@node:' + east['id'])
    choose(page, 'alice', 'paid02')
    before = h.load_meta()['users']
    # A missing report from the remote node must block the move.
    h.node_usage_path(east['id']).unlink()
    inventory = with_inventory(h)
    page.click('#access-submit')
    pw.expect(page.locator('#access-error')).to_contain_text('Oturum doğrulanamadı')
    assert not page.is_visible('#action-dialog')
    # Supply a fresh remote inventory with no sessions. Keep real local session parsing.
    sync(h, east)
    sync(h, west)
    inventory.return_value = [dict(Username='alice', State='connected', ID=33, raw_connected_at=int(time.time()) - 10)]
    page.click('#access-submit')
    pw.expect(page.locator('#access-change-list .move-pending')).to_contain_text('alice')
    pw.expect(page.locator('#access-change-list li:not(.move-pending)')).to_contain_text('paid02')
    pw.expect(page.locator('#access-change-list')).to_contain_text('east')
    assert page.locator('#action-dialog').evaluate('d => d.scrollWidth <= d.clientWidth')
    page.click('#cancel-action')
    assert h.load_meta()['users'] == before
    page.click('#access-submit')
    page.click('#submit-action')
    pw.expect(page.locator('#access-dialog')).to_be_hidden()
    after = h.load_meta()['users']
    move = after['alice']['pending_move']
    assert after['alice'] == dict(before['alice'],pending_move=move)
    assert move['grant'] == {'nodes':[east['id']]}
    assert after['paid03'] == before['paid03']
    assert after['paid02']['nodes'] == [east['id']] and not after['paid02'].get('tunnel')
    h.close_tunnel_sessions.assert_not_called()
    page.click('#panel-menu > summary')
    page.click('a[href="#customers"]')
    page.select_option('#customer-filter','moving')
    row = page.locator('details[data-user=alice]')
    pw.expect(row.locator('.pending-move-summary')).to_contain_text('Taşıma bekliyor → east')
    pw.expect(page.locator('.customer-detail')).to_have_count(1)
    row.locator('summary').click()
    row.locator('[data-menu-toggle]').click()
    row.locator('.customer-more-menu [data-action=cancel-move]').click()
    pw.expect(page.locator('#action-message')).to_contain_text('alice → east')
    with page.expect_response('**/api/server-access/cancel') as response:
        page.click('#submit-action')
    assert response.value.json()['cancelled']
    pw.expect(row).to_have_count(0)
    assert h.load_meta()['users']['alice'] == before['alice']
    assert h.load_meta()['users']['paid02'] == after['paid02']
    h.close_tunnel_sessions.assert_not_called()


def test_single_node_editor_shows_only_pending_assignment(nodes):
    page, h, east, west = nodes
    # Replace an existing grant. Merely adding east now applies immediately.
    meta = h.load_meta()
    before = meta['users']
    before['alice']['nodes'] = [west['id']]
    h.save_meta(meta)
    sync(h, west)
    page.evaluate("openNodeAccess({username:'alice'})")
    page.locator(f'#node-access-targets input[value="{west["id"]}"]').uncheck()
    page.locator(f'#node-access-targets input[value="{east["id"]}"]').check()
    page.click('#node-submit')
    pw.expect(page.locator('#node-changes .move-pending')).to_contain_text('alice')
    pw.expect(page.locator('#node-impact')).to_contain_text('Bekleyecek 1')
    page.click('#submit-action')
    pw.expect(page.locator('#node-access')).to_be_hidden()
    after = h.load_meta()['users']
    move = after['alice']['pending_move']
    assert move['grant']['nodes'] == [east['id']]
    assert after == {**before, 'alice':dict(before['alice'],pending_move=move)}


def test_tunnel_card_and_bulk_entry_multiple_destinations(dashboard15):
    page, h = dashboard15.page, dashboard15.h
    before = {path: path.read_bytes() for path in (h.META, h.TUNNEL)}
    try:
        enrollment = call(h, 'tunnel_enroll', domain=TWO, public_ip='1.1.1.1', automatic=True)
        call(h, 'tunnel_sync', key=enrollment['key'], wireguard_key='B' * 43 + '=',
             forwarding_ready=True, checks={'wg_handshake': True, 'wg_handshake_at': int(time.time())})
        publish(h, TWO)
        assign(h, TWO)
        with_inventory(h)
        page.click('#refresh-nodes')
        page.click(f'[data-server-key="tunnel:{TWO}"] .server-tools > summary')
        page.click(f'[data-move-tunnel="{TWO}"]')
        pw.expect(page.locator('#access-mode')).to_have_value('move-server')
        pw.expect(page.locator('#move-target')).to_have_value(TWO)
        choose(page, 'paid02')
        page.click('#access-submit')
        page.click('#submit-action')
        pw.expect(page.locator('#access-dialog')).to_be_hidden()
        page.wait_for_function('id => cachedState.users.find(u => u.username==="paid02").tunnel === id', arg=TWO)
        page.click('#panel-menu > summary')
        page.click('a[href="#customers"]')
        page.click('#customer-bulk-access')
        choose(page, 'paid03')
        page.select_option('#access-mode', 'move-permitted')
        for gateway in (ONE, TWO):
            page.check(f'#access-tunnels input[value="{gateway}"]')
        page.click('#access-submit')
        pw.expect(page.locator('#access-change-list')).to_contain_text(TWO)
        page.click('#submit-action')
        pw.expect(page.locator('#access-dialog')).to_be_hidden()
        assert set(h.load_meta()['users']['paid03']['tunnels']) == {ONE, TWO}
        h.close_tunnel_sessions.assert_not_called()
    finally:
        for path, data in before.items():
            path.write_bytes(data)
