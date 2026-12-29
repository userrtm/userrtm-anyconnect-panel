"""Network-isolated node dialogs in Chromium with temporary panel accounts."""

import pytest

from test_node_access74 import enroll, sync
from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import ONE, call, customer, hub, installed
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


@pytest.fixture
def nodes(dashboard15):
    page, h = dashboard15.page, dashboard15.h
    before = {path: path.read_bytes() for path in (h.META, h.NODES)}
    try:
        east = enroll(h, 'east', private=True, report=True)
        west = enroll(h, 'west', report=True)
        page.click('#refresh-nodes')
        pw.expect(page.locator('.node-card')).to_have_count(2)
        pw.expect(page.locator('.access-card')).to_be_visible()
        yield page, h, east, west
    finally:
        for path, contents in before.items():
            path.write_bytes(contents)


def review(page):
    page.click('#node-submit')
    pw.expect(page.locator('#node-review')).to_be_visible()
    assert page.locator('#node-access-edit').evaluate('el => el.inert')
    pw.expect(page.locator('#node-impact')).to_contain_text('Son geçerlilik')
    pw.expect(page.locator('#action-title')).to_have_text('Bu işlemi onaylıyor musun?')
    pw.expect(page.locator('#submit-action')).to_have_text('Onaylıyorum')
    assert page.locator('#action-dialog').evaluate('d => d.scrollWidth <= d.clientWidth')
    assert page.locator('#node-access').evaluate('d => d.scrollWidth <= d.clientWidth')


def commit(page):
    page.click('#submit-action')
    pw.expect(page.locator('#node-access')).to_be_hidden()


def test_enroll_and_address_preparation_do_not_change_sessions(nodes):
    page, h, east, west = nodes
    original = h.META.read_bytes()
    page.click('#add-server')
    page.click('#add-node')
    page.fill('#node-add-form [name=name]', 'Node 6')
    page.fill('#node-add-form [name=host]', 'six.example.test')
    assert page.is_checked('#node-add-form [name=private]')
    page.click('#node-add-form [type=submit]')
    page.click('#node-install-submit')
    page.click('#node-copy-command')
    command = page.evaluate('window.copied')
    assert "--node '" + BASE + "'" in command and 'N1-' not in command
    page.click('#node-copy-code')
    code = page.evaluate('window.copied')
    assert code.startswith('N1-') and code not in page.content()
    assert call(h,'node_enroll',key=code[3:],preflight=True)['host'] == 'six.example.test'
    exchanged = call(h, 'node_enroll', key=code[3:])
    page.evaluate('loadNodes()')
    pw.expect(page.locator('#node-copy-code')).to_be_hidden()
    pw.expect(page.locator('#node-install-submit')).to_be_hidden()
    pw.expect(page.locator('#node-install-status')).to_contain_text('Kurulum sürüyor')
    call(h,'sync_node',key=exchanged['key'],checks={'admission':True},certificate_expires=0,vpn_ready=False)
    page.evaluate('loadNodes()')
    pw.expect(page.locator('#node-install-help')).to_contain_text('sudo any-node certificate')
    pw.expect(page.locator('#node-install-guide')).to_be_visible()
    page.click('#node-install [data-close]')
    pw.expect(page.locator('#node-install')).to_be_hidden()
    assert code not in page.content()
    pw.expect(page.locator('.node-card').filter(has_text='six.example.test')).to_contain_text('sudo any-node certificate')
    assert any(node.get('private') and node['host'] == 'six.example.test' for node in h.load_nodes()['nodes'].values())
    registry = h.load_nodes()
    registry['nodes'][east['id']]['version'] = '1.8.74'
    h.save_nodes(registry)
    card = page.locator(f'[data-node="{east["id"]}"]')
    card.locator('summary').click()
    card.locator('[data-node-setup]').click()
    page.select_option('#node-install [name=operation]', 'replace')
    pw.expect(page.locator('#node-same-host')).to_be_visible()
    page.fill('#node-install [name=host]', 'other.example.test')
    pw.expect(page.locator('#node-same-host')).to_be_hidden()
    page.select_option('#node-install [name=operation]', 'address')
    page.fill('#node-install [name=ip]', '9.9.9.9')
    page.click('#node-install-submit')
    page.click('#node-copy-command')
    change = h.load_nodes()['nodes'][east['id']]['change']
    assert page.evaluate('window.copied') == "sudo any-node add-domain 'other.example.test' --change-id '%s'" % change['id']
    assert h.load_nodes()['nodes'][east['id']]['host'] == 'east.example.test'
    page.click('#node-install-cancel')
    page.click('#submit-action')
    pw.expect(page.locator('#node-install')).to_be_hidden()
    assert not h.load_nodes()['nodes'][east['id']].get('change')
    assert h.META.read_bytes() == original
    fits(page)


def test_customer_preview_filter_transfer_and_detach(nodes):
    page, h, east, west = nodes
    before = h.load_meta()['users']
    card = page.locator(f'[data-node="{east["id"]}"]')
    card.locator('.server-tools > summary').click()
    card.locator('[data-node-scope=add]').click()
    page.fill('#node-search', 'paid0')
    pw.expect(page.locator('#node-members input')).to_have_count(9)
    page.click('#node-select')
    page.fill('#node-search', '')
    assert page.locator('#node-members input:checked').count() == 9
    review(page)
    assert h.load_meta()['users'] == before
    assert page.locator('#node-changes li').count() == 9
    page.click('#cancel-action')
    pw.expect(page.locator('#node-submit')).to_be_enabled()
    assert page.locator('#node-members input:checked').count() == 9
    assert h.load_meta()['users'] == before
    page.click('#node-clear')
    page.fill('#node-search', 'paid02')
    page.click('#node-select')
    review(page)
    commit(page)
    assert h.load_meta()['users']['paid02'] == dict(before['paid02'], nodes=[east['id']])
    pw.expect(card.locator('[data-remove-node]')).to_have_count(0)
    sync(h, east)
    card.locator('[data-node-scope=transfer]').click()
    page.select_option('#node-destination', west['id'])
    page.click('#node-select')
    review(page)
    commit(page)
    assert h.load_meta()['users']['paid02'] == dict(before['paid02'], nodes=[west['id']])
    page.click(f'[data-node="{west["id"]}"] .server-tools > summary')
    page.click(f'[data-node="{west["id"]}"] .node-main-actions [data-node-scope=assigned]')
    pw.expect(page.locator('#node-members')).to_contain_text(ONE)
    page.select_option('#node-mode','remove')
    page.click('#node-select')
    review(page)
    commit(page)
    assert h.load_meta()['users'] == before
    fits(page)


def test_node_settings_and_no_user_private_switch(nodes):
    page, h, east, west = nodes
    name = 'West <test>'
    original = h.META.read_bytes()
    card = page.locator(f'[data-node="{west["id"]}"]')
    card.locator('[data-node-options]').click()
    page.fill('#node-options [name=name]', name)
    page.check('#node-options [name=pinned]')
    page.check('#node-options [name=maintenance]')
    page.click('#node-options [type=submit]')
    pw.expect(page.locator('#node-options')).to_be_hidden()
    pw.expect(page.locator('.node-card').first).to_contain_text(name)
    assert h.load_nodes()['nodes'][west['id']]['maintenance']
    card.locator('.server-tools > summary').click()
    card.locator('[data-node-scope=private]').click()
    review(page)
    commit(page)
    assert h.load_nodes()['nodes'][west['id']]['private']
    assert h.META.read_bytes() == original
    fits(page)


def test_new_account_nodes_and_selected_agent_update(panel):
    page, calls = panel
    rows = [dict(id=str(n)*24,name='Endpoint '+str(n),host='node'+str(n)+'.example.test',version='1.8.73',
                 ready=True,status='ready',port=443,count=1,online=1,dtls=1,tls=2,daily=1200,monthly=5000,
                 down_bps=125000,up_bps=5000,telemetry={'sessions':3}) for n in (1,2)]
    page.route('**/api/nodes',lambda r: r.fulfill(json={'nodes':rows,'active':rows[0]['id'],'standby':rows[1]['id']}))
    page.route('**/api/nodes/access',lambda r: r.fulfill(json={'nodes':rows,'customers':[],'revision':'d'*64}))
    page.route('**/api/update*',lambda r: r.fulfill(json={'latest':'1.8.74','current':'1.8.74'}))
    dashboard(page)
    page.click('#show-add')
    page.fill('#add-form [name=username]','newcustomer')
    page.fill('#add-form [name=password]','temporary')
    page.select_option('#new-tunnel','@node:' + rows[1]['id'])
    page.click('#add-form [type=submit]')
    pw.expect(page.locator('#add-form')).to_be_hidden()
    assert [payload['nodes'] for path,_,payload in calls if path == '/api/users'] == [[rows[1]['id']]]
    page.evaluate("showView('nodes')")
    page.evaluate("refreshUpdate(true,false)")
    page.locator('.node-tools summary').first.click()
    for lang in LABELS:
        page.evaluate("code=>{language=code;applyLanguage()}",lang)
        fits(page)
        assert page.locator('.node-card').first.evaluate('el=>el.scrollWidth<=el.clientWidth')
    assert '1 Mbps' in page.locator('.node-metrics').first.inner_text()
    page.click('#general-access > summary')
    page.click('#node-auto')
    # The dialog closes before the asynchronous POST reaches the offline route.
    with page.expect_response('**/api/nodes/failover'):
        page.click('#submit-action')
    pw.expect(page.locator('#action-dialog')).to_be_hidden()
    assert [payload for path,method,payload in calls if path == '/api/nodes/failover'] == [{'enabled':True}]
    page.click('#node-batch-open')
    page.locator('#node-batch-list input').first.check()
    page.click('#node-batch [type=submit]')
    page.click('#submit-action')
    pw.expect(page.locator('#node-batch-result')).to_contain_text('1 / 1')
    assert [path for path,method,_ in calls if method == 'POST' and path.endswith('/update')] == [
        '/api/nodes/' + rows[0]['id'] + '/update']
