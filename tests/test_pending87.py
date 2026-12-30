"""Lifecycle of a confirmed transfer across hook, storage, timer and control-plane boundaries."""
import fcntl
import json
import time
from unittest.mock import patch

import pytest

from test_server_access86 import (ONE, TWO, BASE, HEADERS, admin, assign, call, commit, customer, fleet,
                                  gated, hook, hub, installed, nodes, plan, prepared, review)


def connected(name='alice', worker=11):
    return dict(Username=name, State='connected', ID=worker, raw_connected_at=int(time.time()) - 25)


def schedule(h, sessions=None, paths=(ONE,)):
    h.inventory.return_value = sessions if sessions is not None else [connected()]
    result = commit(h, paths=list(paths))
    assert result['applied'] == 0 and result['queued'] == 1
    return h.load_meta()['users']['alice']['pending_move']


def evidence(h, stops, starts=None):
    traffic = h.runpy.run_path(h.TRAFFIC)
    traffic['move_stops'] = lambda names, now: stops
    traffic['move_connections'] = lambda names: starts or {}
    traffic['watch_move_stops'] = lambda: None


def tick(h, stamp):
    with patch.object(h.time, 'time', return_value=stamp):
        return h.sweep_server_moves()


def test_distinct_offline_immediate_and_reconnect_idle_cancel_pending(prepared):
    h = prepared
    h.inventory.return_value = [connected()]
    original = h.load_meta()['users']
    result = commit(h, paths=[TWO, ONE], names=['alice', 'bob'])
    assert (result['queued'], result['applied']) == (1, 1)
    saved = h.load_meta()['users']
    assert saved['bob']['tunnels'] == [TWO, ONE]
    pending = saved['alice'].pop('pending_move')
    assert pending['grant']['tunnels'] == [TWO, ONE]
    assert saved['alice'] == original['alice']
    assert pending['sources'] == ['local']
    now = pending['queued_at']
    h.inventory.return_value = []
    evidence(h, {})
    assert tick(h, now+1) == tick(h, now+500) == 0
    evidence(h, {'alice':dict(reason='other', at=now+501)})
    assert tick(h, now+502) == tick(h, now+600) == 0
    assert h.load_meta()['users']['alice']['pending_move']['status'] == 'unavailable'
    # Keep both targets healthy while advancing the simulated clock.
    registry = h.load_tunnels()
    for gate in registry['gateways'].values():
        gate['last_seen'] = now + 605
    h.save_tunnels(registry)
    event = {'alice':dict(reason='user', at=now+605)}
    evidence(h, event)
    assert tick(h, now+606) == 0
    assert h.load_meta()['users']['alice']['pending_move']['status'] == 'waiting'
    h.inventory.return_value = [connected(worker=25)]
    evidence(h, event, {'alice':now+607})
    assert tick(h, now+608) == 0
    h.inventory.return_value = []
    assert tick(h, now+630) == 0
    assert 'tunnel' not in h.load_meta()['users']['alice']
    event['alice']['at'] = now+632
    assert tick(h, now+633) == tick(h, now+639) == 0
    assert tick(h, now+641) == 1
    assert tick(h, now+642) == 0
    final = h.load_meta()['users']
    assert final['alice']['tunnels'] == [TWO, ONE] and 'pending_move' not in final['alice']
    assert final['bob'] == saved['bob']
    h.close_tunnel_sessions.assert_not_called()


def test_single_cancel_requires_original_admin_profile_and_intent(prepared, admin):
    h = prepared
    original = h.load_meta()['users']['alice']
    item = schedule(h)
    pending = next(x for x in h.snapshot(h.load_meta()) if x['username']=='alice')['pending_move']
    assert pending['id'] == item['id'] and ONE in pending['target']
    assert not {'sources','grant','waiting','identity','stops'} & set(pending)
    endpoint = '/api/server-access/cancel'
    body = dict(username='alice',expected_profile=original['profile_token'],move_id=item['id'])
    assert admin.post(endpoint,base_url=BASE,json=body).status_code == 400
    post = lambda data: admin.post(endpoint,base_url=BASE,json=data,headers=HEADERS)
    assert post(dict(body, extra=True)).status_code == 400
    assert post(dict(body,move_id='-')).status_code == 400
    assert post(dict(body,move_id='e'*32)).status_code == 409
    assert post(dict(body,expected_profile='X'*43)).status_code == 409
    with pytest.raises(ValueError,match='move_pending'):
        commit(h,paths=[TWO])
    assert post(body).json == {'cancelled':True}
    assert h.load_meta()['users']['alice'] == original
    second = schedule(h,paths=(TWO,))
    assert post(body).status_code == 409
    assert h.load_meta()['users']['alice']['pending_move'] == second
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('bad', ['changed_profile', 'changed_registration', 'changed_grants', 'disabled', 'expired'])
def test_changes_never_replay_an_old_grant(prepared, bad):
    h = prepared
    pending = schedule(h)
    now = pending['queued_at']
    h.inventory.return_value = []
    evidence(h,{'alice':dict(reason='user',at=now+1)})
    assert tick(h,now+2) == 0
    meta = h.load_meta()
    row = meta['users']['alice']
    if bad == 'changed_profile':
        row['profile_token'] = 'X'*43
    elif bad == 'changed_registration':
        gates = h.load_tunnels()
        gates['gateways'][ONE]['key_hash'] = '0'*64
        h.save_tunnels(gates)
    elif bad == 'changed_grants':
        row['tunnel'] = TWO
    elif bad == 'disabled':
        row['status']='disabled'
    else:
        row['expires_at']=now+3
    h.save_meta(meta)
    assert tick(h,now+15) == 0
    row = h.load_meta()['users']['alice']
    assert row.get('tunnel') != ONE
    if bad in ('disabled','expired'):
        assert 'pending_move' not in row
    else:
        assert row['pending_move']['status'] == 'changed'


def test_multiple_devices_and_busy_lock_recheck(prepared):
    h = prepared
    move = schedule(h,[connected(worker=11),connected(worker=12)])
    now = move['queued_at']
    events = {'alice':dict(reason='user',at=now+1)}
    evidence(h,events)
    h.inventory.return_value = [connected(worker=12)]
    assert tick(h,now+3) == 0
    h.inventory.return_value = []
    assert tick(h,now+13) == tick(h,now+26) == 0
    events['alice']['at'] = now+27
    assert tick(h,now+30)==0
    for target in (h.CUSTOMER_LOCK, h.CONFIG_LOCK):
        with target.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            assert tick(h, now+40) == 0
    h.inventory.return_value = [{}]
    assert tick(h,now+41)==0
    h.inventory.return_value = []
    assert tick(h,now+42)==0
    assert tick(h,now+45)==1
    h.close_tunnel_sessions.assert_not_called()


def test_two_sources_each_need_explicit_end_and_idle_verification(prepared):
    h = prepared
    move = dict(queued_at=100,waiting={'local':100,'remote':100})
    state = {'local':{'a':(dict(reason='user',at=110),80,0)}}
    assert h.move_stop_status(move,'a',['remote'],state,111) == 'online'
    assert h.move_stop_status(move,'a',[],state,130) == 'unavailable'
    state['remote']={'a':(dict(reason='other',at=128),75,129)}
    assert h.move_stop_status(move,'a',[],state,140) == 'unavailable'
    state['remote']={'a':(dict(reason='user',at=145),141,146)}
    assert h.move_stop_status(move,'a',[],state,146)=='waiting'
    assert h.move_stop_status(move,'a',[],state,155)=='waiting'
    state['remote']={'a':(dict(reason='user',at=145),141,155)}
    assert h.move_stop_status(move,'a',[],state,155)==''


def test_new_agent_observes_report_only_while_queue_exists(nodes):
    h, _, (east, west) = nodes
    assert hook(west.traffic, 211)
    west.traffic.live_sessions = lambda: [connected(worker=211)]
    west.agent.synchronize()
    outcome = commit(h,node=east.id)
    assert outcome['queued'] == 1 and not outcome['applied']
    pending = h.load_meta()['users']['alice']['pending_move']
    assert pending['sources']==[west.id]
    assert 'move_evidence' not in call(h,'sync_node',key=east.key)
    east.agent.synchronize()
    assert call(h,'sync_node',key=west.key)['move_evidence'] is True
    assert hook(west.traffic,211,event='disconnect')
    west.traffic.live_sessions = lambda: []
    west.agent.synchronize()
    assert h.sweep_server_moves()==0
    assert 'pending_move' in h.load_meta()['users']['alice']
    now=int(time.time())
    report = h.read_node_usage(west.id)
    user = report['users'].setdefault('alice',dict(sessions=0,session_keys=[],upload=0,download=0))
    user.update(disconnected_at=now, move_stop=dict(reason='user',at=now))
    h.node_usage_path(west.id).write_text(json.dumps(report))
    assert tick(h,now+1)==0
    assert tick(h,now+10)==0  # Re-reading the same empty inventory is not a second check.
    with patch.object(time, 'time', return_value=now+10), patch.object(h, 'sweep_server_moves', return_value=0):
        west.agent.synchronize()
    assert h.read_node_usage(west.id)['sampled_at'] == now+10
    assert tick(h,now+10)==1
    assert h.load_meta()['users']['alice']['nodes']==[east.id]
    assert 'move_evidence' not in call(h,'sync_node',key=west.key)
    h.close_tunnel_sessions.assert_not_called()
