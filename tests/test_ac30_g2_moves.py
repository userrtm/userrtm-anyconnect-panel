"""AC30 G2: a lost path is not consent to switch VPN servers."""
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_offline_move_nodes import remote_move
from test_offline_move_tunnels import poll, queued
from test_pending87 import (ONE, connected, customer, evidence, fleet, gated, hook, hub, installed,
                            nodes, prepared, schedule, tick)
from test_server_access90 import commit_access


@pytest.mark.parametrize('gap', [10, 20])
def test_transport_gap_and_ip_change_preserve_assignment(prepared, gap):
    h = prepared
    phone = dict(connected(), **{'Remote IP': '192.0.2.1'})
    move = schedule(h, [phone])
    start = move['queued_at']
    h.inventory.return_value = []
    evidence(h, {'alice': dict(reason='other', at=start + 1)})
    for elapsed in (1, 9, gap):
        assert poll(h, start + elapsed) == 0
    restored = dict(connected(worker=22), **{'Remote IP': '192.0.2.2',
                                            'raw_connected_at': start + gap + 1})
    h.inventory.return_value = [restored]
    evidence(h, {}, {'alice': start + gap + 1})
    assert poll(h, start + gap + 1) == poll(h, start + 75) == 0
    assert queued(h)['status'] == 'online' and queued(h)['id'] == move['id']
    assert 'offline_check' not in queued(h)
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('sequence', ['same-second', 'late-proof', 'both-absent'])
def test_one_stop_for_two_devices_does_not_authorize_a_fast_move(prepared, sequence):
    h = prepared
    second = connected(worker=12)
    start = schedule(h, [connected(), second])['queued_at']
    first_exit = {'alice': dict(reason='user', at=start + 2)}
    if sequence != 'both-absent':
        h.inventory.return_value = [second]
        evidence(h, first_exit if sequence == 'same-second' else {})
        assert poll(h, start + (2 if sequence == 'same-second' else 3)) == 0
    # The second path vanishes, but only the first device's user exit is known.
    h.inventory.return_value = []
    evidence(h, first_exit)
    for elapsed in (5, 11, 35, 64):
        assert poll(h, start + elapsed) == 0
    assert poll(h, start + 65) == 1
    assert h.load_meta()['users']['alice']['tunnel'] == ONE
    h.close_tunnel_sessions.assert_not_called()


def test_explicit_stop_waits_eight_seconds_and_fresh_second_check(prepared):
    h = prepared
    start = schedule(h)['queued_at']
    h.inventory.return_value = []
    evidence(h, {'alice': dict(reason='user', at=start + 1)})
    assert poll(h, start + 2) == poll(h, start + 8) == 0
    assert poll(h, start + 9) == 1
    h.close_tunnel_sessions.assert_not_called()


def test_replacement_stop_needs_its_own_second_check(prepared):
    h = prepared
    start = schedule(h)['queued_at']
    h.inventory.return_value = []
    evidence(h, {'alice': dict(reason='user', at=start + 1)})
    assert poll(h, start + 2) == 0
    # A new session started and ended before the next timer tick.
    evidence(h, {'alice': dict(reason='user', at=start + 7)}, {'alice': start + 5})
    assert poll(h, start + 17) == 0
    assert poll(h, start + 18) == 1
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('activity', ['release', 'newer-close'])
def test_fast_path_rejects_stale_node_exit_after_new_activity(remote_move, activity):
    case = remote_move
    h = case.h
    case.poll(5)
    path = h.node_usage_path(case.source.id)
    data = h.read_node_usage(case.source.id)
    user = data['users'].setdefault('alice', dict(sessions=0, session_keys=[], upload=0, download=0))
    user.update(disconnected_at=case.start + 3, move_stop=dict(reason='user', at=case.start + 3))
    path.write_text(json.dumps(data))
    assert tick(h, case.start + 6) == 0
    assert queued(h)['status'] == 'waiting'
    if activity == 'release':
        with patch.object(time, 'time', return_value=case.start + 7):
            assert hook(case.source.traffic, 219)
        with patch.object(time, 'time', return_value=case.start + 10):
            assert hook(case.source.traffic, 219, event='disconnect')
        # The authoritative release was recorded after the last agent sample.
    else:
        user.pop('move_stop')
        user['disconnected_at'] = case.start + 10
        data.update(sampled_at=case.start + 11, received_at=case.start + 11)
        path.write_text(json.dumps(data))
    assert tick(h, case.start + 12) == tick(h, case.start + 13) == 0
    case.queued()
    for elapsed in (15, 45):
        case.poll(elapsed)
        case.queued()
    case.poll(75)
    case.arrived(75)


@pytest.mark.parametrize('gap', [45, 46])
def test_sample_gap_is_measured_before_network_delay(prepared, gap):
    h = prepared
    move = dict(queued_at=100)
    assert not h.move_confirmed_offline(move, 100, 100, 0)
    # A late observation (15 s transport delay) must not conceal a 46 s gap.
    assert not h.move_confirmed_offline(move, 130, 115, 0)
    assert not h.move_confirmed_offline(move, 145, 115, 0)
    assert move['offline_check']['count'] == 2
    when = 115 + gap
    assert h.move_confirmed_offline(move, when, when, 0) is (gap == 45)
    if gap > 45:
        assert move['offline_check']['count'] == 1
        assert not h.move_confirmed_offline(move, when + 30, when + 30, 0)
        assert h.move_confirmed_offline(move, when + 60, when + 60, 0)


def test_general_target_disappears_before_apply(prepared):
    h = prepared
    assert commit_access(h, tunnels=[ONE])['applied'] == 1
    h.inventory.return_value = [connected()]
    assert commit_access(h, general=True)['queued'] == 1
    start = queued(h)['queued_at']
    h.inventory.return_value = []
    evidence(h, {'alice': dict(reason='user', at=start + 1)})
    assert poll(h, start + 2) == 0
    domain = h.VPN_DOMAIN.read_text()
    h.VPN_DOMAIN.unlink()
    assert not h.profile_endpoints()
    assert poll(h, start + 9) == 0
    assert queued(h)['reason'] == 'target'
    assert h.load_meta()['users']['alice']['tunnel'] == ONE
    h.VPN_DOMAIN.write_text(domain)
    assert poll(h, start + 10) == 1
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('state', ['pre-auth', 'auth'])
def test_local_login_in_progress_is_not_an_empty_inventory(prepared, state):
    h = prepared
    start = schedule(h)['queued_at']
    h.inventory.return_value = []
    evidence(h, {'alice': dict(reason='user', at=start + 1)})
    assert poll(h, start + 2) == 0
    h.inventory.return_value = [dict(Username='alice', State=state, ID=28)]
    assert poll(h, start + 9) == 0
    assert queued(h)['reason'] == 'inventory'
    # A different customer's login cannot delay this move.
    h.inventory.return_value = [dict(Username='bob', State=state, ID=29)]
    assert poll(h, start + 10) == 0
    for elapsed in (40, 69):
        assert poll(h, start + elapsed) == 0
    assert poll(h, start + 70) == 1
    h.close_tunnel_sessions.assert_not_called()


def test_missing_admission_ledger_cannot_prove_idle(remote_move):
    case = remote_move
    for elapsed in (15, 45):
        case.poll(elapsed)
        case.queued()
    # Read a real third inventory, hold the sweep until the lookup can
    # reproduce losing the shared admission ledger during a transition.
    with patch.object(case.h, 'sweep_server_moves', return_value=0):
        case.poll(75)
    registry = case.h.load_nodes()
    registry.pop('admission')
    case.h.save_nodes(registry)
    with pytest.raises(ValueError, match='tunnel_update_nodes'):
        tick(case.h, case.start + 75)
    case.queued()


def test_repeated_or_early_source_sample_cannot_complete_fast_path(remote_move):
    case = remote_move
    h = case.h
    case.poll(5)
    path = h.node_usage_path(case.source.id)
    data = h.read_node_usage(case.source.id)
    user = data['users'].setdefault('alice', dict(sessions=0, session_keys=[], upload=0, download=0))
    user.update(disconnected_at=case.start + 3, move_stop=dict(reason='user', at=case.start + 3))
    path.write_text(json.dumps(data))
    assert tick(h, case.start + 6) == 0
    assert queued(h)['status'] == 'waiting'
    for elapsed in (7, 11, 12):
        assert tick(h, case.start + elapsed) == 0
    # Even a new report sampled before the eight-second deadline is early.
    data.update(sampled_at=case.start + 10, received_at=case.start + 13)
    path.write_text(json.dumps(data))
    assert tick(h, case.start + 13) == 0
    case.queued()
    case.poll(15)
    case.arrived(15)


def test_restore_never_replays_persisted_offline_observations(prepared, tmp_path):
    h = prepared
    start = schedule(h, [connected(), connected(worker=12)])['queued_at']
    h.inventory.return_value = []
    evidence(h, {})
    assert poll(h, start + 1) == poll(h, start + 31) == 0
    assert queued(h)['offline_check']['count'] == 2
    _, payload = h.create_backup(tmp_path / 'queued.zip')
    bundle, manifest = h.validate_backup_archive(payload)
    with bundle:
        assert h.validate_backup_payload(bundle, manifest)['users']['alice']['pending_move'] == queued(h)

    def inactive(args, **kw):
        if args[:3] == ['ocserv', '-t', '-c']:
            return SimpleNamespace(returncode=0)
        assert args[:2] == ['systemctl', 'is-active']
        return SimpleNamespace(returncode=3, stdout='inactive')

    h.run = inactive
    assert h.apply_backup_archive(payload)['restored']
    restored = h.load_meta()['users']['alice']
    assert 'pending_move' not in restored and 'tunnel' not in restored
    assert poll(h, start + 61) == 0


def test_legacy_queue_without_worker_counts_requires_sustained_idle(prepared):
    h = prepared
    start = schedule(h, [connected(), connected(worker=12)])['queued_at']
    meta = h.load_meta()
    meta['users']['alice']['pending_move'].pop('multiple', None)
    h.save_meta(meta)
    h.inventory.return_value = []
    evidence(h, {'alice': dict(reason='user', at=start + 1)})
    assert poll(h, start + 2) == poll(h, start + 10) == 0
    assert poll(h, start + 32) == 0
    assert poll(h, start + 62) == 1
    h.close_tunnel_sessions.assert_not_called()


def test_old_node_same_second_login_invalidates_previous_stop(prepared):
    move = dict(queued_at=100, waiting={'remote': 100}, multiple=[])
    state = {'remote': {'alice': (dict(reason='user', at=110), 90, 111)}}
    assert prepared.move_stop_status(move, 'alice', [], state, 111) == 'waiting'
    state['remote']['alice'] = (dict(reason='user', at=110), 110, 125)
    assert prepared.move_stop_status(move, 'alice', [], state, 125) == 'unavailable'
