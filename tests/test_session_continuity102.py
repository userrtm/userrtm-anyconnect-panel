"""Panel read contention and delayed Node samples must not evict healthy workers."""
import fcntl
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed, seed


POLL = ['node_intent', 'sync_node', 'node_usage', 'tunnel_sync', 'nodes', 'server_presence',
        'tunnel_metrics', 'tunnel_policy', 'tunnel_status', 'node_access', 'state', 'customers']


@pytest.mark.parametrize('operation', POLL)
@pytest.mark.parametrize('recovery', [False, True])
def test_busy_helper_returns_before_writing_or_recovering(installed, operation, recovery):
    h = installed
    seed(h, 'alice')
    if recovery:
        h.conversion_dir().mkdir()
        (h.conversion_dir() / 'transaction.json').write_text('{}')
    h.conversion_recover = Mock()
    h.action = Mock()
    original = h.META.read_bytes()
    # Real advisory lock with a simulated two-second wait. Guard against
    # accidentally testing a blocking call that would hang the suite.
    def bounded(file, mode):
        assert mode & fcntl.LOCK_NB
        fcntl.flock(file, mode)

    h.fcntl = SimpleNamespace(LOCK_SH=fcntl.LOCK_SH, LOCK_EX=fcntl.LOCK_EX,
                              LOCK_NB=fcntl.LOCK_NB, flock=bounded)
    h.time = Mock(wraps=time)
    h.time.monotonic.side_effect = [10., 10.1, 12.1]
    h.time.sleep = Mock()
    with h.CUSTOMER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(RuntimeError, match='temporarily busy'):
            h.locked_action({'op': operation})
    h.time.sleep.assert_called_once_with(0.02)
    h.conversion_recover.assert_not_called()
    h.action.assert_not_called()
    assert h.META.read_bytes() == original


@pytest.mark.parametrize('count', [1, 4])
def test_fleet_recovers_after_temporary_lock_without_losing_grants(installed, count):
    h = installed
    seed(h, 'alice')
    members = [h.locked_action(dict(op='add_node', name=f'node{i}', host=f'n{i}.example.test'))
               for i in range(count)]
    h.runpy = SimpleNamespace(run_path=lambda _: {'live_sessions': lambda: []})
    for node in members:
        h.locked_action(dict(op='sync_node', checks={'admission': True}, key=node['key']))
    admission = dict(event='connect', username='alice', worker='22', grant='a' * 32)
    assert h.locked_action(dict(op='session_admission', admission=admission))['allowed']
    previous = h.load_nodes()['admission']
    original = [path.read_bytes() for path in (h.PASSWD, h.CONFIG, h.META)]
    with h.CUSTOMER_LOCK.open('a') as busy:
        fcntl.flock(busy, fcntl.LOCK_EX)
        h.time = Mock(wraps=time)
        h.time.sleep.side_effect = lambda _: fcntl.flock(busy, fcntl.LOCK_UN)
        h.fcntl = SimpleNamespace(**vars(fcntl))

        def bounded(file, mode):
            assert mode & fcntl.LOCK_NB
            fcntl.flock(file, mode)
        h.fcntl.flock = bounded
        for node in members:
            reply = h.locked_action(dict(op='sync_node', key=node['key']))
            assert not reply['disconnect_sessions']
            usage = dict(usage_ticket=reply['usage_ticket'], sample_time=1, sampled_at=int(time.time()),
                         available=True, users={}, session_control=True)
            assert h.locked_action(dict(op='node_usage', key=node['key'], usage=usage))['received']
        h.time.sleep.assert_called_once_with(0.02)
    assert h.load_nodes()['admission']['slots']['local'] == previous['slots']['local']
    assert [path.read_bytes() for path in (h.PASSWD, h.CONFIG, h.META)] == original


def _limit_case(h, count, *, oldest, remote_target=False):
    seed(h, 'alice')
    h.PASSWD.write_text('alice:*:$6$example$accountOne\n')
    now = 1_800_000_000
    h.time = Mock(wraps=time)
    h.time.time.return_value = now
    members = [h.locked_action(dict(op='add_node', name=f'node{i}', host=f'n{i}.example.test'))
               for i in range(count)]
    remote = members[0]['id']
    local_start, remote_start = now - 240, now - 360
    if oldest == 'local':
        local_start, remote_start = remote_start, local_start
    # A legitimate limit reduction creates two previously permitted sessions.
    # Older telemetry can arrive after one has already released its reservation.
    row = dict(Username='alice', State='connected', ID=52, raw_connected_at=local_start)
    disconnect = Mock()
    traffic = dict(live_sessions=lambda: [] if remote_target else [row],
                   session_key=lambda r: f"52:{r['raw_connected_at']}", disconnect_sessions=disconnect)
    h.runpy = SimpleNamespace(run_path=lambda _: traffic)
    meta = h.load_meta()
    meta['users']['alice']['max_same_clients'] = 1
    h.save_meta(meta)
    registry = h.load_nodes()
    registry['admission'] = dict(epoch='', slots={
        'local': {'alice': {'52': dict(at=local_start, grant='a' * 32)}},
        remote: {'alice': {'53': dict(at=remote_start, grant='b' * 32)}},
    })
    if remote_target:
        del registry['admission']['slots']['local']
        registry['admission']['slots'][members[1]['id']] = {
            'alice': {'52': dict(at=local_start, grant='a' * 32)}
        }
    h.save_nodes(registry)
    for i, node in enumerate(members):
        reply = h.locked_action(dict(op='sync_node', key=node['key'], revision=h.node_accounts(node['id'])[1],
                                     checks={'admission': True}))
        usage = dict(usage_ticket=reply['usage_ticket'], sample_time=1, sampled_at=now - 3,
                     available=True, session_control=True,
                     users={} if i else {'alice': dict(sessions=1, session_keys=[f'53:{remote_start}'])})
        if remote_target and i == 1:
            usage['users'] = {'alice': dict(sessions=1, session_keys=[f'52:{local_start}'])}
        assert h.locked_action(dict(op='node_usage', key=node['key'], usage=usage))['received']

    def release():
        local = oldest == 'local'
        request = dict(op='session_admission') if local else dict(op='node_admission', key=members[0]['key'])
        request['admission'] = dict(event='disconnect', username='alice',
                                    worker='52' if local else '53', grant=('a' if local else 'b') * 32)
        assert h.locked_action(request)['allowed']
    return release, disconnect, members, local_start, remote_start


@pytest.mark.parametrize('count', [1, 4])
@pytest.mark.parametrize('drop_source', ['remote', 'local', 'neither'])
def test_delayed_release_cannot_make_live_session_look_excess(installed, count, drop_source):
    h = installed
    release, disconnect, _, local_start, _ = _limit_case(h, count, oldest=drop_source)
    meta = h.load_meta()
    if drop_source != 'neither':
        release()
    h.enforce_shared_limits()
    after = h.load_nodes()
    assert not any(node.get('pending_disconnects') for node in after['nodes'].values())
    if drop_source == 'neither':
        disconnect.assert_called_once_with({'alice': [f'52:{local_start}']})
    else:
        disconnect.assert_not_called()
        assert 'limit_check_until' not in after
    assert h.load_meta() == meta
    assert not h.locked_action(dict(op='session_admission', admission=dict(
        event='connect', username='alice', worker='77', grant='c' * 32)))['allowed']


@pytest.mark.parametrize('oldest', ['local', 'remote'])
@pytest.mark.parametrize('state', ['released', 'still_active', 'reused', 'same_second'])
def test_recheck_retained_worker_before_node_delivery(installed, oldest, state):
    h = installed
    release, disconnect, members, local_start, remote_start = _limit_case(
        h, 4, oldest=oldest, remote_target=oldest == 'remote')
    h.enforce_shared_limits()
    target = members[0 if oldest == 'local' else 1]
    expected = [f'53:{remote_start}' if oldest == 'local' else f'52:{local_start}']
    job = h.load_nodes()['nodes'][target['id']]['pending_disconnects']['alice']
    assert job['keys'] == expected
    assert 'a' * 32 not in repr(job) and 'b' * 32 not in repr(job)
    if state == 'released':
        release()
    elif state in ('reused', 'same_second'):
        registry = h.load_nodes()
        source, worker = ('local', '52') if oldest == 'local' else (members[0]['id'], '53')
        slot = registry['admission']['slots'][source]['alice'][worker]
        slot['grant'] = 'd' * 32
        if state == 'reused':
            slot['at'] = int(h.time.time())
        h.save_nodes(registry)
    request = dict(op='sync_node', key=target['key'], revision=h.node_accounts(target['id'])[1])
    reply = h.locked_action(request)
    assert reply['disconnect_sessions'] == ({'alice': expected} if state == 'still_active' else {})
    assert not h.locked_action(request)['disconnect_sessions']
    disconnect.assert_not_called()


@pytest.mark.parametrize('operation', ['node_admission', 'sync_node', 'node_usage', 'tunnel_sync', 'node_intent'])
def test_recovery_and_poll_share_one_lock_wait_budget(installed, operation):
    h = installed
    h.conversion_dir().mkdir()
    (h.conversion_dir() / 'transaction.json').write_text('{}')
    h.conversion_recover = Mock()
    h.action = Mock()
    h.time = Mock(wraps=time)
    h.time.sleep = Mock()
    h.time.monotonic.side_effect = [10., 11.9, 12.1]
    h.fcntl = SimpleNamespace(**vars(fcntl))
    # Contention once at journal recovery, then once at the real operation.
    h.fcntl.flock = Mock(side_effect=[BlockingIOError(), None, BlockingIOError()])
    if operation == 'node_admission':
        assert h.locked_action({'op': operation}) == {'allowed': False}
    else:
        with pytest.raises(RuntimeError, match='temporarily busy'):
            h.locked_action({'op': operation})
    h.time.sleep.assert_called_once_with(0.02)
    h.conversion_recover.assert_called_once_with()
    h.action.assert_not_called()
