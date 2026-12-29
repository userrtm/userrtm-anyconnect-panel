"""Pending tunnel moves must neither hang on missing log lines nor use stale samples."""
import time
from unittest.mock import patch

import pytest

from test_pending87 import (ONE, TWO, call, commit, connected, customer, evidence, fleet,
                            gated, hub, installed, nodes, prepared, schedule, tick)
from test_offline_move_nodes import remote_move


def poll(h, now, *, ready=True):
    gates = h.load_tunnels()
    for gate in gates['gateways'].values():
        gate['last_seen'] = now if ready else now - 120
    h.save_tunnels(gates)
    return tick(h, now)


def queued(h):
    return h.load_meta()['users']['alice']['pending_move']


@pytest.mark.parametrize('unknown_reason', [False, True])
def test_local_missing_or_ambiguous_journal_finishes_once(prepared, unknown_reason):
    h = prepared
    neighbor = connected(name='bob', worker=12)
    start = schedule(h, [connected(), neighbor], [TWO])['queued_at']
    original = h.load_meta()['users']['bob']
    h.inventory.return_value = [neighbor]
    evidence(h, {'alice':dict(reason='other', at=start+1)} if unknown_reason else {})
    for delay in (2, 2, 15, 20, 40, 61):
        assert poll(h, start+delay) == 0
        public = h.public_pending_move(h.load_meta()['users']['alice'])['pending_move']
        assert public['reason'] == 'checking_offline'
        assert 'offline_check' not in public and 'waiting' not in public
    assert poll(h, start+62) == 1
    assert poll(h, start+63) == 0
    users = h.load_meta()['users']
    assert users['alice']['tunnel'] == TWO and 'pending_move' not in users['alice']
    assert users['bob'] == original
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('break_check', ['lost_report', 'target', 'gap', 'reconnected', 'brief_session'])
def test_local_empty_series_is_continuous_and_restarts_after_interruption(prepared, break_check):
    h = prepared
    start = schedule(h)['queued_at']
    h.inventory.return_value = []
    evidence(h, {})
    for delay in (5, 25, 45):
        assert poll(h, start+delay) == 0
    if break_check == 'lost_report':
        h.inventory.return_value = [{}]
        assert poll(h, start+50) == 0 and queued(h)['reason'] == 'inventory'
    elif break_check == 'target':
        assert poll(h, start+50, ready=False) == 0 and queued(h)['reason'] == 'target'
    elif break_check == 'reconnected':
        h.inventory.return_value = [connected(worker=34)]
        assert poll(h, start+50) == 0 and queued(h)['reason'] == 'online'
    elif break_check == 'brief_session':
        evidence(h, {}, {'alice':start+55})
    h.inventory.return_value = []
    restart = start + (100 if break_check == 'gap' else 65)
    assert poll(h, restart) == poll(h, restart+30) == poll(h, restart+59) == 0
    assert poll(h, restart+60) == 1
    assert h.load_meta()['users']['alice']['tunnel'] == ONE
    h.close_tunnel_sessions.assert_not_called()


def test_cancel_invalidates_fallback_even_at_final_check(prepared):
    h = prepared
    move = schedule(h)
    h.inventory.return_value = []
    evidence(h, {})
    for delay in (1, 21, 41):
        assert poll(h, move['queued_at']+delay) == 0
    row = h.load_meta()['users']['alice']
    assert call(h, 'cancel_server_move', username='alice', expected_profile=row['profile_token'],
                move_id=move['id'])['cancelled']
    assert poll(h, move['queued_at']+61) == 0
    row = h.load_meta()['users']['alice']
    assert 'pending_move' not in row and 'tunnel' not in row


def test_overlapping_agent_uploads_never_count_incomplete_polls(remote_move):
    case = remote_move
    h = case.h
    for delay in (15, 30, 45, 60, 75):
        # The source has fetched its settings but hasn't posted the new session inventory.
        with patch.object(h.time, 'time', return_value=case.start+delay):
            case.source.agent.synchronize()
            registry = h.load_nodes()
            registry['nodes'][case.source.id]['usage_ticket'] = 'a'*32
            h.save_nodes(registry)
            assert h.sweep_server_moves() == 0
            case.queued()
        case.poll(delay)
        if delay < 75:
            case.queued()
    case.arrived(75)


def test_local_session_predating_node_enrollment_reconciles_only_its_old_slot(nodes):
    # No release hook exists for a local worker already present when the
    # first node registers. The unrelated slot must never be reconciled here.
    h, _, (target, other) = nodes
    h.inventory.return_value = [connected()]
    registry = h.load_nodes()
    when = int(time.time())
    neighbor = {'17':dict(grant='b'*32, at=when)}
    registry['admission']['slots']['local'] = {'alice':{'11':dict(grant='', at=when)}, 'bob':neighbor}
    h.save_nodes(registry)
    assert commit(h, node=target.id)['queued'] == 1
    evidence(h, {})
    h.inventory.return_value = []

    def step(delay):
        with patch.object(h.time, 'time', return_value=when+delay):
            for node in target, other:
                node.agent.synchronize()
            h.sweep_server_moves()

    for delay in (15, 30, 45, 65):
        step(delay)
        assert queued(h)['reason'] == 'inventory'
        assert '11' in h.load_nodes()['admission']['slots']['local']['alice']
    h.inventory.return_value = [{}]
    step(70)
    assert '11' in h.load_nodes()['admission']['slots']['local']['alice']
    h.inventory.return_value = []
    step(75)
    assert queued(h)['reason'] == 'checking_offline'
    assert h.load_nodes()['admission']['slots']['local'] == {'bob':neighbor}
    step(105)
    step(135)
    row = h.load_meta()['users']['alice']
    assert row['nodes'] == [target.id] and 'pending_move' not in row
    assert h.load_nodes()['admission']['slots']['local'] == {'bob':neighbor}
    h.close_tunnel_sessions.assert_not_called()
