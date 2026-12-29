"""Offline server assignment through real helper locks, panel APIs and two node agents."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_gateway_guard35 import BASE, HEADERS, admin
from test_node_isolation import fleet, installed, load_module
from test_session_admission import gated, hook
from test_tunnel_policy import ONE, TWO, IP, MAIN, call, hub, customer, assign, policy, ref

URL = '/api/server-access'


def plan(h, *, node=None, paths=(), names=('alice',)):
    return dict(revision=policy(h)['revision'], node_revision=call(h, 'node_access')['revision'],
                mode='node' if node else 'tunnels', nodes=[node] if node else [], tunnels=list(paths),
                members=[ref(h, name) for name in names], preview=True)


def review(h, body):
    before = h.META.read_bytes()
    preview = call(h, 'set_server_access', **body)
    assert h.META.read_bytes() == before and preview['disconnect_count'] == 0
    assert len(preview['preview_token']) == 72
    for member in body['members']:
        assert member['expected_profile'] not in json.dumps(preview)
    return preview, dict(body, preview=False, preview_token=preview['preview_token'])


def commit(h, **opts):
    preview, confirmed = review(h, plan(h, **opts))
    result = call(h, 'set_server_access', **confirmed)
    assert result['applied'] == len(preview['changes']) and result['disconnect_count'] == 0
    return result


def with_inventory(h):
    traffic = load_module('server_access_traffic', 'helper/panel-traffic')
    traffic.live_sessions = Mock(return_value=[])
    traffic.DB = h.META.with_name('traffic.db')
    h.runpy = SimpleNamespace(run_path=lambda _: vars(traffic))
    h.close_tunnel_sessions = Mock(side_effect=AssertionError('bulk move cannot disconnect a worker'))
    return traffic.live_sessions


@pytest.fixture
def prepared(hub):
    h = hub
    call(h, 'add_user', username='bob', password='synthetic')
    assign(h, ONE)
    assign(h, TWO)
    h.inventory = with_inventory(h)
    return h


@pytest.fixture
def nodes(gated):
    h, local, agents, web = gated
    h.VPN_DOMAIN.write_text(MAIN)
    h.CONFIG.write_text(f'tcp-port = 443\nconnect-script = {h.TRAFFIC}\n')
    assert h.tunnel_hook_ready()
    h.run = lambda *a, **k: SimpleNamespace(returncode=0, stdout='[]')
    h.snapshot(h.load_meta())
    h.inventory = with_inventory(h)
    for agent in agents:
        agent.agent.synchronize()
    return h, local, agents


def test_node_only_needs_no_tunnel_and_rejects_unsynchronized_old_profile(nodes):
    h, local, (east, west) = nodes
    assert not h.TUNNEL.exists()
    unchanged = h.load_meta()['users']['bob']
    commit(h, node=east.id)
    assert h.load_meta()['users']['bob'] == unchanged
    assert not hook(local, 10)
    assert 'alice' in west.agent.PASSWD.read_text()
    assert not hook(west.traffic, 20)
    assert hook(east.traffic, 21)
    assert hook(east.traffic, 21, event='disconnect')
    for n in east, west:
        n.agent.synchronize()
    assert 'alice' not in west.agent.PASSWD.read_text() and 'alice' in east.agent.PASSWD.read_text()
    assert 'bob' in east.agent.PASSWD.read_text() and 'bob' in west.agent.PASSWD.read_text()


def test_exclusive_targets_remove_other_grants_without_touching_unselected_profiles(nodes):
    h, local, (east, west) = nodes
    passwd = h.PASSWD.read_bytes()
    hub.__wrapped__(h)
    h.PASSWD.write_bytes(passwd)
    with patch.object(h, "close_tunnel_sessions"):
        assign(h, ONE)
        assign(h, TWO)
    initial = h.load_meta()
    row = initial['users']['alice']
    row.update(node_all=True, tunnel_all=True, tunnel='*', note='retained', web_login_codes=[{}])
    h.save_meta(initial)
    for n in east, west:
        n.agent.synchronize()
        n.agent.synchronize()
    preview, payload = review(h, plan(h, node=east.id))
    change, = preview['changes']
    assert change['before_node_all'] and change['before_tunnel_all']
    assert call(h, 'set_server_access', **payload)['applied'] == 1
    selected = h.load_meta()
    assert selected['users']['bob'] == initial['users']['bob']
    expected = {k: v for k, v in row.items() if k not in ('node_all', 'tunnel_all', 'tunnel', 'web_login_codes')}
    assert selected['users']['alice'] == dict(expected, nodes=[east.id])
    for n in east, west:
        n.agent.synchronize()
        n.agent.synchronize()
    for via in MAIN, ONE, TWO:
        assert not h.tunnel_allows(selected, 'local', dict(username='alice', ingress_ip=IP[via], vhost=via))
    assert h.tunnel_allows(selected, east.id, dict(username='alice'))
    assert not h.tunnel_allows(selected, west.id, dict(username='alice'))
    commit(h, paths=[TWO, ONE])
    selected = h.load_meta()
    assert selected['users']['alice'] == dict(expected, tunnel=TWO, tunnels=[TWO, ONE])
    for n in east, west:
        assert not h.tunnel_allows(selected, n.id, dict(username='alice'))
        n.agent.synchronize()
        n.agent.synchronize()
    for via in MAIN, ONE, TWO:
        assert h.tunnel_allows(selected, 'local', dict(username='alice', ingress_ip=IP[via], vhost=via)) == (via != MAIN)
    commit(h, paths=[ONE])
    selected = h.load_meta()
    assert selected['users']['alice'] == dict(expected, tunnel=ONE)
    assert selected['users']['bob'] == initial['users']['bob']
    assert selected['tunnel_policy'] == initial['tunnel_policy']
    assert h.PASSWD.read_bytes() == passwd


def test_new_session_between_preview_and_commit_or_stale_name_prevents_write(prepared):
    h = prepared
    request = plan(h, paths=[ONE], names=['alice', 'bob'])
    preview, confirmed = review(h, request)
    assert not preview['blocked'] and len(preview['changes']) == 2
    before = h.META.read_bytes()
    h.inventory.return_value = [dict(Username='alice', State='connected', ID=33, raw_connected_at=int(time.time()) - 10)]
    with pytest.raises(ValueError, match='node_changed'):
        call(h, 'set_server_access', **confirmed)
    assert before == h.META.read_bytes()
    preview, confirmed = review(h, request)
    assert not preview['blocked']
    assert [(x['username'], x['sessions']) for x in preview['pending']] == [('alice', 1)]
    assert preview['online_count'] == 1 and len(preview['changes']) == 1
    assert preview['changes'][0]['username'] == 'bob'
    result = call(h, 'set_server_access', **confirmed)
    assert result['applied'] == result['queued'] == 1 and result['blocked'] == preview['blocked']
    alice = h.load_meta()['users']['alice']
    assert alice.pop('pending_move')['grant'] == {'tunnel': ONE}
    assert alice == json.loads(before)['users']['alice']
    assert h.load_meta()['users']['bob']['tunnel'] == ONE
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('bad', [
    {'nodes':['local'], 'mode':'node', 'tunnels':[]}, {'mode':'both'}, {'nodes':['f'*24]},
    {'tunnels':[]}, {'tunnels':[ONE, ONE]}, {'tunnels':['*']}, {'tunnels':[None]},
    {'preview':1}, {'preview_token':'a'*72}, {'preview':False}, {'node_revision':False},
    {'members':[]}, {'members':[{'username':'alice'}]}, {'op':'delete_user'},
])
def test_bad_admin_requests_cannot_issue_grants(admin, prepared, bad):
    body = dict(plan(prepared, paths=[ONE]), **bad)
    assert admin.post(URL, base_url=BASE, headers=HEADERS, json=body).status_code == 400
    assert 'tunnel' not in prepared.load_meta()['users']['alice']


def test_review_authentication_integrity_and_replay(admin, prepared):
    h = prepared
    base = plan(h, paths=[ONE], names=['alice', 'bob'])
    assert admin.post(URL, base_url=BASE, json=base).status_code == 400
    assert admin.post(URL, base_url='http://panel.example.test', headers=HEADERS, json=base).status_code != 200
    post = lambda body: admin.post(URL, base_url=BASE, headers=HEADERS, json=body)
    assert post(dict(base, members=base['members'][:1]*2)).status_code == 400
    fake_member = dict(base['members'][0], expected_profile='X'*43)
    assert post(dict(base, members=[fake_member])).status_code == 409
    raw = json.dumps(base)[:-1] + ', "mode":"node"}'
    assert admin.post(URL, base_url=BASE, headers=HEADERS, content_type='application/json', data=raw).status_code == 400
    response = post(base)
    assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
    assert base['members'][0]['expected_profile'] not in response.text
    request = dict(base, preview=False, preview_token=response.json['preview_token'])
    before = h.META.read_bytes()
    for change in (dict(tunnels=[TWO]), dict(members=base['members'][:1]), dict(node_revision='x'),
                   dict(revision='x'), dict(preview_token='0'*72)):
        assert post(dict(request, **change)).status_code == 409
    assert h.META.read_bytes() == before
    assert post(request).json['applied'] == 2
    assert post(request).status_code == 409
    assert call(h, 'set_server_access', **plan(h, paths=[ONE]))['changes'] == []


def test_offline_unmanaged_targets_and_write_failures(prepared):
    h = prepared
    body = plan(h, paths=[ONE, TWO], names=['alice', 'bob'])
    _, request = review(h, body)
    before = h.META.read_bytes()
    with patch.object(h, 'save_meta', side_effect=OSError('disk full')):
        with pytest.raises(OSError):
            call(h, 'set_server_access', **request)
    assert before == h.META.read_bytes()
    gateways = h.load_tunnels()
    gateways['gateways'][TWO]['last_seen'] = 1
    h.save_tunnels(gateways)
    with pytest.raises(ValueError, match='tunnel_unavailable'):
        call(h, 'set_server_access', **request)
    assert before == h.META.read_bytes()
    h.close_tunnel_sessions = Mock()
    assign(h, ONE, managed=False)
    with pytest.raises(ValueError, match='tunnel_manage_first'):
        call(h, 'set_server_access', **plan(h, paths=[ONE]))


def test_missing_inventory_no_commit(prepared):
    h = prepared
    h.inventory.return_value = [{}]
    preview, payload = review(h, plan(h, paths=[ONE]))
    assert not preview['changes'] and preview['blocked'] == [dict(username='alice', reason='unknown', sessions=None)]
    with pytest.raises(ValueError, match='node_changed'):
        call(h, 'set_server_access', **payload)
    assert 'tunnel' not in h.load_meta()['users']['alice']


def test_remote_login_reservations_then_live_reports_block_moves(nodes):
    h, _, (east, west) = nodes
    body = plan(h, node=east.id)
    _, confirmed = review(h, body)
    assert hook(west.traffic, 211)
    with pytest.raises(ValueError, match='node_changed'):
        call(h, 'set_server_access', **confirmed)
    preview, _ = review(h, body)
    assert not preview['changes']
    assert preview['blocked'] == [dict(username='alice', reason='unknown', sessions=None)]
    west.traffic.live_sessions = lambda: [
        dict(Username='alice', State='connected', ID=211, raw_connected_at=int(time.time()) - 10)]
    west.agent.synchronize()
    preview, _ = review(h, body)
    assert not preview['blocked']
    assert [(x['username'], x['sessions']) for x in preview['pending']] == [('alice', 1)]
    assert not preview['changes'] and preview['online_count'] == 1
    registry = h.load_nodes()
    registry['nodes'][west.id]['last_seen'] = 1
    h.save_nodes(registry)
    preview, _ = review(h, body)
    assert preview['blocked'] == [dict(username='alice', reason='unknown', sessions=None)]
    assert not preview['changes']
    with pytest.raises(ValueError, match='node_unavailable'):
        call(h, 'set_server_access', **plan(h, node=west.id))


def test_expired_review_and_reused_username_cannot_apply(prepared):
    h = prepared
    preview, confirmed = review(h, plan(h, paths=[ONE]))
    with patch.object(h, 'tunnel_policy_view', return_value=policy(h)), \
            patch.object(h, 'time', SimpleNamespace(time=lambda: preview['expires_at'])):
        with pytest.raises(ValueError, match='node_changed'):
            call(h, 'set_server_access', **confirmed)
    meta = h.load_meta()
    meta['users']['alice']['profile_token'] = 'Z' * 43
    h.save_meta(meta)
    before = h.META.read_bytes()
    with pytest.raises(ValueError, match='tunnel_changed'):
        call(h, 'set_server_access', **confirmed)
    assert h.META.read_bytes() == before


def test_stale_hook_fails_closed_even_for_node_only(nodes):
    h, _, (east, _) = nodes
    body = plan(h, node=east.id)
    _, confirmed = review(h, body)
    h.CONFIG.write_text('tcp-port = 443\n')
    with pytest.raises(ValueError, match='tunnel_hook'):
        call(h, 'set_server_access', **confirmed)
    assert 'nodes' not in h.load_meta()['users']['alice']


def test_simultaneous_bulk_requests_apply_only_one_complete_plan(prepared):
    h = prepared
    bodies = [review(h, plan(h, paths=[key], names=['alice', 'bob']))[1] for key in (ONE, TWO)]

    def attempt(body):
        try:
            return call(h, 'set_server_access', **body)['applied']
        except ValueError as exc:
            assert str(exc) == 'tunnel_changed'
            return 0

    with ThreadPoolExecutor(max_workers=2) as pool:
        counts = list(pool.map(attempt, bodies))
    assert sorted(counts) == [0, 2]
    users = h.load_meta()['users']
    assert users['alice']['tunnel'] == users['bob']['tunnel'] == (ONE, TWO)[counts.index(2)]
    h.close_tunnel_sessions.assert_not_called()
