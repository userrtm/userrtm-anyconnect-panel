"""Refresh read-only node membership without touching an administrator's edits."""
import time

from test_node_browser74 import nodes
from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import customer, hub, installed
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def test_assignment_and_pending_destination_share_one_snapshot(nodes):
    page, h, east, west = nodes
    page.clock.install()
    before = h.META.read_bytes()
    try:
        meta = h.load_meta()
        row = meta['users']['paid02']
        row['nodes'] = [east['id']]
        h.queue_server_move(row, {'nodes':[west['id']]}, int(time.time()), h.load_nodes(),
                            h.load_tunnels()['gateways'], sources=[east['id']])
        h.save_meta(meta)
        # The cached customer page deliberately has an obsolete destination.
        page.evaluate("""cachedState.users.find(u => u.username === 'paid02').pending_move =
            {target:'old.example.test',status:'changed'}""")
        page.click(f'[data-node="{east["id"]}"] .server-tools > summary')
        page.click(f'[data-node="{east["id"]}"] .node-main-actions [data-node-scope=assigned]')
        queue = page.locator('#node-members .move-flag')
        pw.expect(queue).to_contain_text('west.example.test')
        pw.expect(queue).not_to_contain_text('old.example.test')
        page.fill('#node-search', 'paid02')
        h.apply_server_grant(row, row['pending_move']['grant'])
        h.save_meta(meta)
        page.clock.fast_forward(15500)
        pw.expect(page.locator('#node-member-count')).to_have_text('Atanan müşteriler · 0')
        pw.expect(page.locator('#node-search')).to_have_value('paid02')
        pw.expect(queue).to_have_count(0)
        page.click('#node-access [data-close]')
        pw.expect(page.locator('#node-access')).to_be_hidden()
        page.click(f'[data-node="{west["id"]}"] .server-tools > summary')
        page.click(f'[data-node="{west["id"]}"] .node-main-actions [data-node-scope=assigned]')
        pw.expect(page.locator('#node-members')).to_contain_text('paid02')
        pw.expect(queue).to_have_count(0)
        fits(page)
    finally:
        h.META.write_bytes(before)


def node_list(page):
    page.clock.install()
    dashboard(page)
    view = dict(revision='a'*64, nodes=[
        dict(name=name, host=name+'.example.test', id=name, ready=True, online=0)
        for name in ('east','west')], customers=[
        dict(username=f'member{i:02d}', nodes=['east'], online=[], status='active') for i in range(25)])
    page.route(BASE + '/api/nodes/access', lambda route: route.fulfill(json=view))
    page.evaluate("openNodeAccess({id:'east',start:'assigned'})")
    return view


def test_read_only_refresh_preserves_filter_scroll_and_explains_wait(panel):
    page, calls = panel
    view = node_list(page)
    page.fill('#node-search','member0')
    members = page.locator('#node-members')
    top = members.evaluate('el => el.scrollTop = 55')
    for i, reason in enumerate(('checking_offline','inventory','target','confirming','changed','online')):
        view['customers'][i]['pending_move'] = dict(reason=reason, target='west.example.test')
    view['nodes'][0]['online'] = None
    page.clock.fast_forward(15500)
    pw.expect(members.locator('.move-flag')).to_have_count(6)
    pw.expect(members).to_contain_text('Oturum doğrulanamadı')
    pw.expect(members).not_to_contain_text('Bu node’da oturum yok')
    pw.expect(page.locator('#node-search')).to_have_value('member0')
    assert members.evaluate('el => el.scrollTop') == top
    page.route(BASE + '/api/nodes/access', lambda route: route.fulfill(status=503, json={}), times=1)
    page.clock.fast_forward(15500)
    pw.expect(page.locator('#node-member-count')).to_contain_text('Liste yenilenemedi')
    pw.expect(members.locator('.move-flag')).to_have_count(6)
    for text in ('Çevrimdışı durumu', 'Güncel oturum bilgisi', 'Hedef sunucunun', 'kapandığı',
                 'Kayıt değişti', 'Oturumların kapanması'):
        pw.expect(members).to_contain_text(text)
    for lang in LABELS:
        page.evaluate('lang=>{ language=lang; }',lang)
        labels = page.evaluate('moves=>moves.map(move=>pendingMoveReason(move,true))',
                               [user['pending_move'] for user in view['customers'][:6]])
        assert len(set(labels)) == 6 and all(label and not label.startswith('move') for label in labels)
    page.evaluate("language='tr'")
    view['nodes'][0]['online'] = 1
    view['customers'][0]['online'] = ['east']
    page.clock.fast_forward(15500)
    pw.expect(members.locator('.node-online')).to_have_count(1)
    pw.expect(page.locator('#node-member-count')).not_to_contain_text('Liste yenilenemedi')
    pw.expect(members).to_contain_text('Bu node’da oturum yok')
    page.select_option('#node-mode','online')
    pw.expect(members.locator('.access-check')).to_have_count(1)
    view['nodes'][0]['online'] = 0
    view['customers'][0]['online'] = []
    page.clock.fast_forward(15500)
    pw.expect(members.locator('.access-check')).to_have_count(0)
    assert not [path for path,method,_ in calls if method == 'POST']
    fits(page)


def test_refresh_in_flight_cannot_reset_an_edit_or_resume_after_close(panel):
    page, _ = panel
    node_list(page)
    page.evaluate("""() => {
        const send = window.fetch;
        window.reads = 0;
        window.fetch = (path,options) => {
            if (path !== '/api/nodes/access') return send(path, options);
            ++window.reads;
            return new Promise(resolve => {
                window.release = () => resolve(Response.json({revision:'new',nodes:[],customers:[]}));
            });
        };
    }""")
    page.clock.fast_forward(15500)
    assert page.evaluate('window.reads') == 1
    page.select_option('#node-mode','transfer')
    page.select_option('#node-destination','west')
    page.fill('#node-search','member04')
    page.click('#node-select')
    page.evaluate('window.release()')
    page.clock.fast_forward(31000)
    pw.expect(page.locator('#node-mode')).to_have_value('transfer')
    pw.expect(page.locator('#node-destination')).to_have_value('west')
    pw.expect(page.locator('#node-search')).to_have_value('member04')
    pw.expect(page.locator('#node-members input:checked')).to_have_count(1)
    pw.expect(page.locator('#node-access .modal-error')).to_be_hidden()
    assert page.evaluate('window.reads') == 1
    page.select_option('#node-mode','assigned')
    page.click('#node-access [data-close]')
    pw.expect(page.locator('#node-access')).to_be_hidden()
    page.clock.fast_forward(31000)
    assert page.evaluate('window.reads') == 1
