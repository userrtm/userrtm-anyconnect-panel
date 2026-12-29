"""Remote waiting moves with real Flask reports, slot release and two agent snapshots."""
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_node_access74 import details
from test_pending87 import commit, connected, fleet, gated, hook, installed, nodes


@pytest.fixture
def remote_move(nodes):
    h, _, (target, source) = nodes
    assert commit(h, node=source.id)['applied'] == 1
    for _ in range(2):
        for node in target, source:
            node.agent.synchronize()
    assert hook(source.traffic, 211)
    assert hook(source.traffic, 212, name='bob')
    active = [connected(worker=211), connected(name='bob', worker=212)]
    source.traffic.live_sessions = lambda: active
    source.agent.synchronize()
    before = h.load_meta()['users']
    assert commit(h, node=target.id)['queued'] == 1
    move = h.load_meta()['users']['alice']['pending_move']
    assert move['sources'] == [source.id]
    start = move['queued_at']
    assert details(h)['tunnel_domain'] == 'west.example.test'

    def command(*args, **kwargs):
        assert args[:2] != ('occtl', 'disconnect')
        assert args[:3] != ('occtl', 'terminate', 'user') or args[3] != 'bob'
        return SimpleNamespace(returncode=0, stdout=json.dumps(active))

    source.agent.command = command

    def stop(at, worker):
        # The authenticated hook releases the grant but there is no journal reason.
        with patch.object(time, 'time', return_value=start + at):
            assert hook(source.traffic, worker, event='disconnect')
            active.remove(next(row for row in active if row['ID'] == worker))

    def poll(at, *, report=True):
        with patch.object(time, 'time', return_value=start + at):
            target.agent.synchronize()
            if report:
                source.agent.synchronize()
            h.sweep_server_moves()

    def queued():
        users = h.load_meta()['users']
        current = users['alice'].pop('pending_move')
        assert current['id'] == move['id'] and users == before

    def arrived(at):
        expected = dict(before['alice'], nodes=[target.id])
        assert h.load_meta()['users'] == {**before, 'alice':expected}
        assert details(h)['tunnel_domain'] == 'east.example.test'
        # Let both agents apply and acknowledge the new credentials.
        poll(at + 15)
        poll(at + 30)
        assert 'alice:' in target.agent.PASSWD.read_text()
        assert 'alice:' not in source.agent.PASSWD.read_text()
        assert 'bob:' in source.agent.PASSWD.read_text()
        assert [(row['Username'], row['ID']) for row in active] == [('bob', 212)]
        assert h.read_node_usage(source.id)['users']['bob']['sessions'] == 1
        h.close_tunnel_sessions.assert_not_called()

    stop(3, 211)
    return SimpleNamespace(h=h, source=source, active=active, start=start,
                           poll=poll, stop=stop, queued=queued, arrived=arrived)


@pytest.mark.parametrize('old_queue', [False, True])
def test_idle_node_releases_missing_journal_move_and_preserves_live_neighbor(remote_move, old_queue):
    case = remote_move
    if old_queue:
        # Simulate a persisted request from before the update, older than the log window.
        meta = case.h.load_meta()
        move = meta['users']['alice']['pending_move']
        move.update(queued_at=case.start-1200, waiting={case.source.id:case.start-1200},
                    status='unavailable', stops={})
        case.h.save_meta(meta)
    intervals = (15, 45) if old_queue else (15, 30, 45, 60)
    for seconds in intervals:
        case.poll(seconds)
        case.queued()
    report = case.h.read_node_usage(case.source.id)
    assert report['available'] and report['session_control']
    assert not report['users'].get('alice', {}).get('move_stop')
    case.poll(75)
    case.arrived(75)


@pytest.mark.parametrize('visible', [True, False], ids=['worker', 'admission-before-worker'])
def test_reconnect_resets_idle_even_before_worker_becomes_visible(remote_move, visible):
    case = remote_move
    for seconds in (15, 30, 45):
        case.poll(seconds)
    with patch.object(time, 'time', return_value=case.start+55):
        assert hook(case.source.traffic, 213)
        row = connected(worker=213)
        case.active.append(row)
        if not visible:
            case.source.traffic.live_sessions = lambda: case.active[:1]
    for seconds in (60, 75):
        case.poll(seconds)
        case.queued()
    case.stop(79, 213)
    case.source.traffic.live_sessions = lambda: case.active
    for seconds in (90, 105, 120, 135):
        case.poll(seconds)
        case.queued()
    case.poll(150)
    case.arrived(150)


def test_same_source_report_and_later_stale_data_never_prove_sustained_idle(remote_move):
    case = remote_move
    case.poll(15)
    case.poll(30)
    # The target keeps checking in. At 75s the source sample is still valid but
    # only two distinct source samples were ever taken. At 90s it has expired.
    for seconds in (45, 60, 75, 90):
        case.poll(seconds, report=False)
        case.queued()
    for seconds in (105, 120, 135, 150):
        case.poll(seconds)
        case.queued()
    case.poll(165)
    case.arrived(165)


def test_missing_inventory_restarts_remote_quiet_period(remote_move):
    case = remote_move
    for seconds in (15, 30, 45):
        case.poll(seconds)
    with patch.object(case.source.traffic, 'live_sessions', return_value=None):
        case.poll(60)
        assert not case.h.read_node_usage(case.source.id)['available']
    for seconds in (75, 90, 105, 120):
        case.poll(seconds)
        case.queued()
    case.poll(135)
    case.arrived(135)


def test_released_slot_between_two_idle_reports_restarts_verification(remote_move):
    case = remote_move
    for seconds in (15, 30, 45):
        case.poll(seconds)
    # This entire reconnect fits between two reports. Neither inventory shows
    # a worker; only the panel's authenticated admission and release survive.
    with patch.object(time, 'time', return_value=case.start+49):
        assert hook(case.source.traffic, 213)
    with patch.object(time, 'time', return_value=case.start+52):
        assert hook(case.source.traffic, 213, event='disconnect')
    for seconds in (60, 75, 90, 105):
        case.poll(seconds)
        case.queued()
    case.poll(120)
    case.arrived(120)
