"""A wider grant never requires a live customer to give up an existing session."""
from unittest.mock import patch

import pytest

from test_multi_tunnel51 import access as bulk
from test_server_access90 import (MAIN, ONE, TWO, access, admin, call, commit_access, customer,
                                  enroll, evidence, fleet, gated, hook, hub, installed, local_worker,
                                  nodes, plan, post, prepared, review, sync, tick)


def test_second_node_preserves_all_tunnels_and_other_accounts(prepared, admin):
    h = prepared
    a, b = [enroll(h, key, private=True, report=True) for key in ('east', 'west')]
    commit_access(h, selected=[a['id']], tunnel_all=True)
    assert 'alice' in sync(h, a) and 'alice' not in sync(h, b)
    h.inventory.return_value = [local_worker(19, ONE), local_worker(27, MAIN, 'bob')]
    before = h.load_meta()['users']
    ids = [a['id'], b['id']]
    body = access(h, selected=ids, tunnel_all=True)
    with patch.object(h, 'server_access_counts', side_effect=AssertionError('no session check needed')):
        preview = post(admin, body).json
        assert not preview['pending'] and not preview['blocked'] and preview['disconnect_count'] == 0
        assert preview['online_count'] is None and preview['changes'][0]['expanded'] is True
        assert h.load_meta()['users'] == before
        confirmed = dict(body, preview=False, preview_token=preview['preview_token'])
        assert post(admin, dict(confirmed, nodes=[], node_all=True)).status_code == 409
        assert post(admin, dict(confirmed, expanded=True)).status_code != 200
        assert h.load_meta()['users'] == before
        result = post(admin, confirmed).json
        assert result['applied'] == 1 and result['queued'] == result['disconnect_count'] == 0
    assert h.load_meta()['users'] == {**before, 'alice':dict(before['alice'], nodes=ids)}
    assert 'alice' in sync(h, a) and 'alice' in sync(h, b)
    assert post(admin, confirmed).status_code == 409
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('target', ['tunnel', 'all', 'both'])
def test_tunnel_and_combined_additions_with_missing_inventory(prepared, target):
    h = prepared
    east = enroll(h, 'east', private=True, report=True)
    commit_access(h, tunnels=[ONE])
    h.inventory.return_value = None
    h.node_usage_path(east['id']).unlink()
    opts = {'all':dict(tunnel_all=True), 'tunnel':dict(tunnels=[TWO, ONE]),
            'both':dict(tunnels=[ONE, TWO], selected=[east['id']])}[target]
    preview, confirmed = review(h, access(h, **opts))
    assert not preview['blocked'] and not preview['pending'] and preview['changes'][0]['expanded']
    result = call(h, 'set_server_access', **confirmed)
    assert result['applied'] == 1 and result['queued'] == result['disconnect_count'] == 0
    row = h.load_meta()['users']['alice']
    assert row.get('tunnel_all') if target == 'all' else set(h.selected_tunnels(row)) == {ONE, TWO}
    assert ('alice' in sync(h, east)) == (target == 'both')
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('all_nodes', [True, False])
def test_agent_sync_keeps_live_worker_and_shared_device_limit(nodes, all_nodes):
    h, _, (east, west) = nodes
    commit_access(h, selected=[east.id])
    for n in east, west:
        n.agent.synchronize()
        n.agent.synchronize()
    assert 'alice' not in west.agent.PASSWD.read_text()
    assert hook(east.traffic, 211) and hook(east.traffic, 212, name='bob')
    active = [local_worker(211, MAIN), local_worker(212, MAIN, 'bob')]
    east.traffic.live_sessions = lambda: active
    east.agent.synchronize()
    credentials = east.agent.PASSWD.read_bytes()
    options = dict(node_all=True) if all_nodes else dict(selected=[east.id, west.id])
    result = commit_access(h, **options)
    assert result['applied'] == 1 and result['queued'] == result['disconnect_count'] == 0
    for n in east, west:
        with patch.object(n.agent, 'command', wraps=n.agent.command) as cmd:
            n.agent.synchronize()
            assert not any(c.args[:2] == ('occtl', 'disconnect') for c in cmd.call_args_list)
    assert east.agent.PASSWD.read_bytes() == credentials
    assert 'alice' in west.agent.PASSWD.read_text()
    assert not hook(west.traffic, 213)
    assert hook(east.traffic, 211, event='disconnect')
    active.pop(0)
    east.agent.synchronize()
    assert hook(west.traffic, 214)


@pytest.mark.parametrize('initial,after', [
    ({'tunnel_all':True}, {'tunnels':[ONE, TWO]}),
    ({'tunnels':[ONE, TWO]}, {'tunnels':[TWO]}),
    ({'tunnels':[ONE]}, {'general':True}),
    ({'tunnels':[ONE]}, {'tunnels':[TWO]}),
])
def test_reductions_and_replacements_still_wait(prepared, initial, after):
    h = prepared
    commit_access(h, **initial)
    h.inventory.return_value = [local_worker(19, ONE)]
    before = h.load_meta()['users']['alice']
    result = commit_access(h, **after)
    row = h.load_meta()['users']['alice']
    assert result['queued'] == 1 and not result['applied']
    assert row.pop('pending_move') and row == before
    h.close_tunnel_sessions.assert_not_called()


def test_dynamic_nodes_cannot_silently_drop_local_or_future_nodes(prepared):
    h = prepared
    key = enroll(h, 'east', private=True, report=True)['id']
    assert not h.expands_server_access({'nodes':['local']}, {'node_all':True}, {key}, set())
    assert not h.expands_server_access({'node_all':True}, {'nodes':[key], 'tunnel_all':True}, {key}, {ONE})


def test_retained_stale_route_ok_but_new_stale_route_rejected(prepared):
    h = prepared
    commit_access(h, tunnels=[ONE])
    h.inventory.return_value = [local_worker(19, ONE)]
    routes = h.load_tunnels()
    ready = routes['gateways'][TWO]['last_seen']
    routes['gateways'][TWO]['last_seen'] = 1
    h.save_tunnels(routes)
    before = h.META.read_bytes()
    with pytest.raises(ValueError, match='tunnel_unavailable'):
        commit_access(h, tunnels=[ONE, TWO])
    assert h.META.read_bytes() == before
    routes['gateways'][TWO]['last_seen'] = ready
    routes['gateways'][ONE]['last_seen'] = 1
    h.save_tunnels(routes)
    assert commit_access(h, tunnels=[ONE, TWO])['applied'] == 1
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('mode,targets', [('add',[TWO]), ('selected',[ONE,TWO]), ('all',[])])
def test_bulk_additions_do_not_queue_connected_users(prepared, mode, targets):
    h = prepared
    commit_access(h, tunnels=[ONE])
    h.inventory.return_value = [local_worker(19, ONE)]
    old = h.load_meta()['users']['bob']
    preview = bulk(h, mode, targets, preview=True)
    assert not preview['pending'] and preview['changes'][0]['username'] == 'alice'
    bulk(h, mode, targets)
    users = h.load_meta()['users']
    assert users['bob'] == old and 'pending_move' not in users['alice']
    assert users['alice'].get('tunnel_all') or set(h.selected_tunnels(users['alice'])) == {ONE, TWO}
    h.close_tunnel_sessions.assert_not_called()


def test_mixed_move_queued_once_then_committed_after_disconnect(prepared, admin):
    h = prepared
    east = enroll(h, 'east', private=True, report=True)
    h.inventory.return_value = [local_worker(19, MAIN)]
    body = dict(plan(h, node=east['id'], paths=[TWO]), mode='servers')
    for bad in (dict(nodes=[]), dict(tunnels=[]), dict(nodes=['local']), dict(mode='node'),
                dict(nodes=[east['id']]*2), dict(timing='invalid')):
        assert post(admin, dict(body, **bad)).status_code != 200
    preview = post(admin, body).json
    assert preview['pending'][0]['sessions'] == 1 and not preview['changes']
    approved = dict(body, preview=False, preview_token=preview['preview_token'])
    assert post(admin, dict(approved, tunnels=[ONE])).status_code == 409
    assert post(admin, approved).json['queued'] == 1
    row = h.load_meta()['users']['alice']
    start = row['pending_move']['queued_at']
    with pytest.raises(ValueError, match='move_pending'):
        commit_access(h, tunnels=[ONE,TWO])
    assert h.load_meta()['users']['alice'] == row
    h.inventory.return_value = []
    evidence(h, {'alice':dict(reason='user', at=start)})
    assert tick(h, start+1) == 0 and tick(h, start+9) == 1
    current = h.load_meta()['users']['alice']
    assert current['nodes'] == [east['id']] and current['tunnel'] == TWO
    assert 'pending_move' not in current
    h.close_tunnel_sessions.assert_not_called()


def test_mixed_immediate_move_preserves_compatible_ingress(prepared, admin):
    h = prepared
    east, west = [enroll(h, key, private=True, report=True) for key in ('east', 'west')]
    commit_access(h, selected=[east['id']], tunnels=[ONE, TWO])
    for n in east, west:
        sync(h, n)
    h.inventory.return_value = [local_worker(19, ONE), local_worker(21, MAIN, 'bob')]
    body = dict(plan(h, node=west['id'], paths=[ONE]), mode='servers', timing='now')
    preview = post(admin, body).json
    assert preview['online_count'] == 1 and preview['disconnect_count'] == 0
    assert not preview['pending'] and not preview['remote_pending']
    with patch.dict(h.runpy.run_path(h.TRAFFIC), disconnect_sessions=None):
        result = post(admin, dict(body, preview=False, preview_token=preview['preview_token'])).json
    assert result['applied'] == 1 and result['disconnect_count'] == result['queued'] == 0
    row = h.load_meta()['users']['alice']
    assert row['nodes'] == [west['id']] and row['tunnel'] == ONE and 'tunnels' not in row
    assert 'alice' in sync(h, west) and 'alice' not in sync(h, east)
    h.close_tunnel_sessions.assert_not_called()
