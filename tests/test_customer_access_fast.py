"""Instant customer picker, isolated Chromium and a disposable authenticated hub."""
from unittest.mock import patch

import pytest

from test_customer_access_browser90 import open_editor, sample
from test_gateway_guard35 import BASE, admin
from test_node_access74 import acl, apply, sync
from test_tunnel_policy import call, customer, hub, installed
from test_ui_browser import browser, panel, pw


def test_single_access_checks_current_grants_without_presence_or_other_accounts(acl, admin):
    h, east, west = acl
    h.service_status = h.maintenance_state = h.service_logs = lambda: {}
    meta = h.load_meta()
    meta['users']['unrelated'] = dict(meta['users']['alice'], profile_token='B' * 43, setup_token='C' * 43)
    h.save_meta(meta)
    apply(h, 'selected', [east['id']])
    sync(h, east)
    path = '/api/nodes/access'
    bulk = admin.get(path, base_url=BASE).json
    assert len(bulk['customers']) == 2
    account = next(row for row in bulk['customers'] if row['username'] == 'alice')
    ref = account['favorite_id']
    for endpoint in ('/api/state', '/api/customers'):
        response = admin.get(endpoint, base_url=BASE)
        assert response.status_code == 200
        directory = response.json['node_directory']
        assert {n['id'] for n in directory} == {east['id'], west['id']}
        assert all(set(n) == {'id', 'host', 'name', 'registered_at', 'eligible'} for n in directory)

    def read(key):
        return admin.get(path, base_url=BASE, headers={'X-Customer-Ref': key})

    with patch.object(h, 'read_tunnel_sessions', side_effect=AssertionError('unexpected occtl')), \
            patch.object(h, 'node_presence', side_effect=AssertionError('unexpected node inventory')):
        response = read(ref)
        assert response.status_code == 200
        assert response.json['revision'] == bulk['revision']
        assert response.json['customers'] == [{k: v for k, v in account.items() if k != 'online'}]
        assert response.json['customers'][0]['nodes'] == [east['id']]
        assert 'no-store' in response.headers['Cache-Control']
        assert 'unrelated' not in response.text and meta['users']['alice']['profile_token'] not in response.text
        assert read('bad').status_code == 400
        assert read('d' * 64).status_code == 409
        with pytest.raises(ValueError, match='node_invalid'):
            call(h, 'set_node_access', favorite_id=ref)
        meta = h.load_meta()
        meta['users']['alice']['profile_token'] = 'Z' * 43
        h.save_meta(meta)
        assert read(ref).status_code == 409


@pytest.mark.parametrize('cached', [True, False], ids=['directory', 'tunnels-only'])
def test_slow_verification_keeps_list_visible_and_searchable_without_saving(panel, cached):
    page, calls = panel
    view = sample(page)
    initial, current = [node['id'] for node in view['nodes'][:2]]
    view['customers'][0]['nodes'] = [current]
    page.evaluate("""({nodes, first}) => {
        if (nodes) cachedState.node_directory = nodes;
        cachedState.users[0].nodes = [first];
        renderUsers(cachedState.users);
        const previous = api;
        api = (path, ...args) => path === '/api/nodes/access'
          ? new Promise(resolve => {window.releaseAccess = resolve; window.opts = args[2];})
          : previous(path,...args);
    }""", {'nodes':view['nodes'] if cached else None, 'first':initial})
    editor = open_editor(page,'member00')
    assert page.evaluate('opts.customerRef') == 'a' * 64
    pw.expect(editor).to_have_attribute('aria-busy','true')
    pw.expect(page.locator('[data-user=member00][data-action=server-access] small')).to_have_text(
        page.evaluate("fill('accessCount90',{count:2})"))
    pw.expect(editor.locator('input[value=old]')).to_be_checked()
    pw.expect(editor.locator('input[value=old]')).to_be_disabled()
    if cached:
        pw.expect(editor.locator(f'input[value="{initial}"]')).to_be_checked()
        pw.expect(editor.locator('input[value=local]')).to_have_count(0)
    else:
        pw.expect(editor.locator('input[data-kind=node]')).to_have_count(0)
    save = editor.locator('[data-access-save]')
    pw.expect(save).to_be_disabled()
    mask = editor.locator('input[type=search]')
    mask.fill('zenvigo')
    editor.locator('select').select_option('name')
    pw.expect(editor.locator('.customer-access-list label')).to_have_count(1)
    page.evaluate('view => releaseAccess(view)',view)
    pw.expect(editor).to_have_attribute('aria-busy','false')
    pw.expect(mask).to_have_value('zenvigo')
    pw.expect(editor.locator('select')).to_have_value('name')
    pw.expect(editor.locator('.customer-access-list label')).to_have_count(1)
    mask.fill('')
    pw.expect(editor.locator(f'input[value="{initial}"]')).not_to_be_checked()
    pw.expect(editor.locator(f'input[value="{current}"]')).to_be_checked()
    pw.expect(save).to_be_enabled()
    assert not [path for path, method, _ in calls if method == 'POST']


def test_failure_never_unlocks_cached_permissions(panel):
    page, calls = panel
    sample(page)
    page.evaluate("""() => {
        const previous = api;
        api = (path, ...args) => path === '/api/nodes/access'
          ? new Promise((resolve,reject) => window.failAccess = reject) : previous(path,...args);
    }""")
    editor = open_editor(page,'member00')
    pw.expect(editor.locator('[data-access-save]')).to_be_disabled()
    page.evaluate("failAccess(new Error('Unavailable'))")
    pw.expect(editor).to_have_text('Unavailable')
    pw.expect(editor.locator('[data-access-save]')).to_have_count(0)
    assert not [path for path, method, _ in calls if method == 'POST']
