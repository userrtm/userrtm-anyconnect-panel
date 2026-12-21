"""Race real connect hook callbacks, Flask routes, node sync and local flock on temporary files."""
import fcntl
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from test_node_isolation import fleet, installed, load_module, panel, record, submit


@pytest.fixture
def gated(fleet, monkeypatch, tmp_path):
    h, nodes = fleet
    monkeypatch.setenv('PANEL_SECRET_KEY', 'fixture')
    monkeypatch.setenv('PANEL_DB', str(tmp_path / 'panel.db'))
    web = load_module('gate_fixture', 'app.py')
    web.helper = h.locked_action
    local = load_module('local_hook', 'helper/panel-traffic')
    local.NODE_CONFIG = tmp_path / 'no-node'
    local.NODE_REGISTRY = h.NODES
    local.GRANTS = tmp_path / 'local-grants'
    local.runpy = SimpleNamespace(run_path=lambda _: vars(h))
    h.runpy = SimpleNamespace(run_path=lambda _: {'live_sessions': lambda: []})
    meta = h.load_meta()
    meta['users']['alice']['max_same_clients'] = 1
    h.save_meta(meta)

    def send(config, report, *, action='sync'):
        with web.app.test_client() as client:
            response = client.post('/api/nodes/' + action, base_url='https://panel.example.test',
                                   headers={'Authorization': 'Bearer ' + config['key']}, json=report)
            assert response.status_code == 200
            return response.get_json()

    for n in nodes:
        n.agent.fetch = send
        n.agent.has_admission_hooks = lambda: True
        n.traffic.NODE_CONFIG = n.agent.CONFIG
        n.traffic.GRANTS = n.agent.RUNTIME / 'grants'
        n.traffic.runpy = SimpleNamespace(run_path=lambda _, agent=n.agent: vars(agent))
        n.agent.synchronize()
        assert json.loads(n.agent.CONFIG.read_bytes())['admission'] is True
    return h, local, nodes, web


def hook(server, worker, *, event='connect', name='alice'):
    return server.admit_session({'USERNAME': name, 'ID': str(worker), 'REASON': event})


@pytest.mark.parametrize('limit,attempts', [(1, 3), (10, 15)])
def test_concurrent_main_and_two_nodes_cannot_overbook(gated, limit, attempts):
    h, local, nodes, web = gated
    meta = h.load_meta()
    meta['users']['alice']['max_same_clients'] = limit
    h.save_meta(meta)
    servers = [local, *(n.traffic for n in nodes)]
    barrier = threading.Barrier(attempts)

    def connect(i):
        barrier.wait(timeout=5)
        return hook(servers[i % 3], 500 + i)

    with ThreadPoolExecutor(max_workers=attempts) as pool:
        results = list(pool.map(connect, range(attempts)))
    assert results.count(True) == limit
    winner = results.index(True)
    # Identical ID on another server cannot release this reservation.
    assert hook(servers[(winner + 1) % 3], 500 + winner, event='disconnect')
    assert not hook(local, 1000)
    assert hook(servers[winner % 3], 500 + winner, event='disconnect')
    assert hook(servers[(winner + 1) % 3], 1001)
    assert not hook(local, 1002)
    assert hook(local, 2000, name='bob')


def test_disconnected_worker_replay_and_account_generation(gated):
    h, local, (first, second), web = gated
    assert hook(first.traffic, 88)
    grant = (first.traffic.GRANTS / 'alice.88').read_text().split()[0]
    assert hook(first.traffic, 88, event='disconnect')
    assert hook(first.traffic, 88)
    old = {'username': 'alice', 'event': 'disconnect', 'worker': '88', 'grant': grant}
    assert first.agent.request_admission(old)
    assert not hook(second.traffic, 99)
    h.reset_node_customer_usage('alice')
    assert not hook(first.traffic, 100)  # Its old credential and epoch have not been synchronized.
    assert hook(local, 101)
    assert not hook(local, 102)


@pytest.mark.parametrize('digest', ['replacement', 'accountOne'], ids=['new-credential', 'identical-credential'])
def test_delete_and_recreate_while_node_offline_isolates_credentials_usage_and_slots(gated, digest):
    h, local, (east, west), _ = gated
    local.live_sessions = lambda: []
    h.runpy = SimpleNamespace(run_path=lambda _: vars(local))
    h.run = lambda *a, **kw: SimpleNamespace(stdout='[]', returncode=0)

    def set_password(username, password):
        assert (username, password) == ('alice', 'new password')
        assert 'alice' not in h.users_list()
        with h.PASSWD.open('a') as f:
            f.write(f'alice:*:$6$example${digest}\n')

    h.set_password = set_password
    for node in (east, west):
        record(node, 'alice', 600, 'Old phone')
        record(node, 'bob', 13, 'Other phone')
        node.agent.synchronize()
    assert hook(west.traffic, 10)
    assert not hook(local, 11)
    ticket = panel(h, 'sync_node', key=west.key)['usage_ticket']
    panel(h, 'delete_user', username='alice')
    east.agent.synchronize()
    assert 'alice' not in east.agent.PASSWD.read_text()
    assert not hook(west.traffic, 12)
    panel(h, 'add_user', username='alice', password='new password', max_same_clients=1)
    assert 'accountOne' in west.agent.PASSWD.read_text()  # West missed both changes.
    assert not hook(west.traffic, 13)  # Even an identical hash must require a new generation.
    assert not submit(h, west, ticket)
    assert hook(local, 14)  # The old reservation must no longer consume a slot.
    assert hook(west.traffic, 10, event='disconnect')
    for node in (east, west):
        node.agent.synchronize()
        node.agent.synchronize()
        assert node.agent.PASSWD.read_text().splitlines() == [
            f'alice:*:$6$example${digest}', 'bob:*:$6$example$accountTwo']
        users = h.read_node_usage(node.id)['users']
        assert set(users) == {'bob'} and users['bob']['upload'] == 13
        assert not hook(node.traffic, 15)  # The late release did not free the new slot.
    assert hook(local, 14, event='disconnect')
    assert hook(west.traffic, 16)
    assert not hook(east.traffic, 17)
    record(west, 'alice', 7, 'New phone')
    west.agent.synchronize()
    row = h.read_node_usage(west.id)['users']['alice']
    assert (row['upload'], row['download']) == (7, 14)
    assert [entry['model'] for entry in row['device_history']] == ['New phone']


def test_lost_release_requires_a_complete_fresh_inventory(gated):
    h, local, (first, second), web = gated
    assert hook(first.traffic, 55)
    registry = h.load_nodes()
    slot = registry['admission']['slots'][first.id]['alice']['55']
    slot['at'] -= 120
    h.save_nodes(registry)
    assert not hook(local, 60)  # Never recycle a slot solely because a node is quiet.
    first.traffic.live_sessions = lambda: None
    first.agent.synchronize()
    assert not hook(local, 61)
    first.traffic.live_sessions = lambda: []
    first.agent.synchronize()
    assert hook(second.traffic, 62)


def test_lock_contention_and_stale_node_lease_deny_new_sessions(gated, monkeypatch):
    h, local, (first, second), web = gated
    with h.CUSTOMER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        started = time.monotonic()
        assert not hook(local, 71)
        assert 1.8 < time.monotonic() - started < 4
    first.agent.boot_seconds = lambda: 10**12
    assert not hook(first.traffic, 72)
    assert hook(second.traffic, 73)
    with web.app.test_client() as client:
        for origin, auth in [('http://panel.example.test', first.key),
                             ('https://panel.example.test', 'invalid')]:
            response = client.post('/api/nodes/admission', base_url=origin, json={'op': 'state'},
                                   headers={'Authorization': 'Bearer ' + auth})
            assert response.status_code == 401


def test_standalone_hook_keeps_native_policy(tmp_path):
    local = load_module('single_server_hook', 'helper/panel-traffic')
    local.NODE_CONFIG = tmp_path / 'absent'
    local.NODE_REGISTRY = tmp_path / 'absent-registry'
    local.runpy = SimpleNamespace(run_path=lambda _: pytest.fail('must not need a remote authority'))
    assert hook(local, 41)


def test_timeout_denies_new_node_login_and_late_release_is_reconciled(gated):
    h, local, (first, second), web = gated
    fetch = first.agent.fetch

    def timeout(*args, **kwargs):
        raise TimeoutError('temporary panel outage')

    first.agent.fetch = timeout
    env = {'REASON': 'connect', 'ID': '61', 'USERNAME': 'alice'}
    assert not first.traffic.check_admission(env)
    assert not (first.traffic.GRANTS / 'alice.61').exists()
    first.agent.fetch = fetch
    assert first.traffic.check_admission(env)
    assert not hook(local, 62)
    first.agent.fetch = timeout
    assert not first.traffic.check_admission({**env, 'REASON': 'disconnect'})
    assert not hook(second.traffic, 63)


def test_upgrade_seeds_existing_local_and_node_workers_without_kicking_them(gated):
    h, local, (first, second), web = gated
    registry = h.load_nodes()
    registry.pop('admission')
    h.save_nodes(registry)
    config = first.agent.read_json(first.agent.CONFIG, {})
    config.pop('admission')
    first.agent.write_json(first.agent.CONFIG, config)
    meta = h.load_meta()
    meta['users']['alice']['max_same_clients'] = 2
    h.save_meta(meta)
    h.runpy = SimpleNamespace(run_path=lambda _: {'live_sessions': lambda: [
        {'Username': 'alice', 'ID': '90', 'State': 'connected'}]})
    first.traffic.live_sessions = lambda: [
        {'Username': 'alice', 'ID': '91', 'State': 'connected', 'Connected at': '2025-01-01 10:11'}]
    first.agent.synchronize()
    slots = h.load_nodes()['admission']['slots']
    assert '90' in slots['local']['alice'] and '91' in slots[first.id]['alice']
    assert not hook(second.traffic, 92)


def test_restored_panel_can_admit_on_two_nodes_while_its_vpn_stays_off(gated, tmp_path):
    h, local, (first, second), web = gated
    (h.USER_CONFIG_DIR / 'alice').write_text('max-same-clients = 1\n')
    _, archive = h.create_backup(tmp_path / 'restore.zip')

    def command(args, **kw):
        if args[:2] == ['systemctl', 'is-active']:
            return SimpleNamespace(returncode=3, stdout='inactive\n')
        assert args[0] == 'ocserv'  # Configuration check only. No service starts.
        return SimpleNamespace(returncode=0)

    h.run = command
    h.runpy = SimpleNamespace(run_path=lambda _: {'live_sessions': lambda: None})
    assert h.apply_backup_archive(archive)['restored']
    first.agent.synchronize()
    second.agent.synchronize()
    assert hook(first.traffic, 101)
    assert not hook(second.traffic, 102)
    assert hook(first.traffic, 101, event='disconnect')
    assert hook(second.traffic, 103)
    # Bringing the local service back online must honor remote reservations.
    h.runpy = SimpleNamespace(run_path=lambda _: {'live_sessions': lambda: []})
    assert not hook(local, 104)


def test_reenrollment_counts_sessions_established_in_standalone_mode(gated):
    h, local, (first, second), web = gated
    for node in (first, second):
        assert panel(h, 'remove_node', id=node.id)['removed']
    assert hook(local, 301)
    h.runpy = SimpleNamespace(run_path=lambda _: {'live_sessions': lambda: [
        {'Username': 'alice', 'ID': '301', 'State': 'connected'}]})
    reg = panel(h, 'add_node', name='new', host='new.example.test', port=443)
    first.agent.write_json(first.agent.CONFIG, {'key': reg['key'], 'host': 'new.example.test', 'port': 443})
    first.agent.synchronize()
    assert not hook(first.traffic, 302)
    assert hook(first.traffic, 303, name='bob')


@pytest.mark.parametrize('status,code', [('active', 0), ('activating', 3), ('deactivating', 3),
                                         ('failed', 3), ('unknown', 4), ('', 3)])
def test_unavailable_local_inventory_keeps_slots_until_confirmed_stopped(gated, status, code):
    h, local, (first, second), web = gated
    assert hook(local, 201)
    registry = h.load_nodes()
    registry['admission']['slots']['local']['alice']['201']['at'] -= 120
    h.save_nodes(registry)
    h.runpy = SimpleNamespace(run_path=lambda _: {'live_sessions': lambda: None})
    h.run = lambda args, **kw: SimpleNamespace(returncode=code, stdout=status)
    h.enforce_shared_limits()
    assert not hook(first.traffic, 202)
    h.run = lambda args, **kw: SimpleNamespace(returncode=3, stdout='inactive')
    h.enforce_shared_limits()
    assert hook(second.traffic, 203)


def test_invalid_or_expired_account_is_rejected_at_admission_even_between_syncs(gated):
    h, local, (first, second), web = gated
    meta = h.load_meta()
    meta['users']['alice']['expires_at'] = 1
    h.save_meta(meta)
    assert not hook(local, 20)
    assert not hook(first.traffic, 20)
    meta['users']['alice'] = {'status': 'disabled'}
    h.save_meta(meta)
    assert not hook(second.traffic, 21)


@pytest.mark.parametrize('clock,started', [
    ({'Connected at': '2025-01-01 10:11'}, 1735726260),
    ({'Last connected at': '2025-01-01 10:11', 'raw_connected_at': '1735726275'}, 1735726260),
    ({'Last connected at': '2025-01-01 10:11'}, 1735726260),
    ({'raw_connected_at': 1735726275}, 1735726275),
    ({'raw_connected_at': '1735726275'}, 1735726275),
    ({}, None),
    ({'raw_connected_at': 10**12}, None),
    ({'Connected at': '2025-01-01 10:11', 'raw_connected_at': '1735726975'}, None),
])
def test_upgrade_seeds_complete_pid_inventory_without_inventing_session_times(gated, clock, started):
    h, local, (first, second), _ = gated
    registry = h.load_nodes()
    registry.pop('admission')
    h.save_nodes(registry)
    config = first.agent.read_json(first.agent.CONFIG, {})
    config.pop('admission')
    first.agent.write_json(first.agent.CONFIG, config)
    row = {'Username': 'alice', 'ID': 91, 'State': 'connected', **clock}
    first.traffic.live_sessions = lambda: [row]
    first.agent.synchronize()
    assert first.agent.read_json(first.agent.CONFIG, {})['admission'] is True
    assert '91' in h.load_nodes()['admission']['slots'][first.id]['alice']
    assert not hook(second.traffic, 92)
    assert not hook(local, 93)
    usage = h.read_node_usage(first.id)['users']['alice']
    if started is None:
        assert first.traffic.session_key(row) is None
        assert first.traffic.disconnect_sessions({'alice': None}) == 0
        assert 'session_keys' not in usage
    else:
        assert first.traffic.session_key(row) == f'91:{started}'
        assert usage['session_keys'] == [f'91:{started}']
        assert usage['connected_at'] == started
        row.update({'Connected at': '2025-01-01 10:12', 'raw_connected_at': '1735726325'})
        assert first.traffic.disconnect_sessions({'alice': usage['session_keys']}) == 0


@pytest.mark.parametrize('rows', [
    [{'Username': 'alice', 'State': 'connected', 'ID': 0}],
    [{'Username': 'alice', 'State': 'connected', 'ID': 77}] * 2,
    [{'ID': 77, 'State': 'connected'}],
    [None],
    None,
])
def test_upgrade_waits_for_complete_worker_inventory(gated, rows):
    h, _, (first, second), _ = gated
    # The panel may still remember a positive reply from before the local reset.
    assert h.load_nodes()['nodes'][first.id]['admission']
    config = first.agent.read_json(first.agent.CONFIG, {})
    config.pop('admission')
    first.agent.write_json(first.agent.CONFIG, config)
    first.traffic.live_sessions = lambda: rows
    first.agent.synchronize()
    assert not first.agent.read_json(first.agent.CONFIG, {}).get('admission')
    first.traffic.live_sessions = lambda: [{'ID': 77, 'State': 'connected', 'Username': 'alice'}]
    first.agent.synchronize()
    assert first.agent.read_json(first.agent.CONFIG, {})['admission']
    assert not hook(second.traffic, 92)


def test_lost_release_not_blocked_by_another_customers_missing_start(gated):
    h, local, (first, second), _ = gated
    assert hook(first.traffic, 55)
    assert hook(first.traffic, 56, name='bob')
    registry = h.load_nodes()
    slots = registry['admission']['slots'][first.id]
    slots['alice']['55']['at'] -= 120
    slots['bob']['56']['at'] -= 120
    h.save_nodes(registry)
    # An unidentifiable worker makes the whole list unsafe.
    first.traffic.live_sessions = lambda: [{'ID': 57, 'State': 'connected'}]
    first.agent.synchronize()
    assert not hook(local, 65)
    # With Bob identified, only his grants remain frozen until a full sample.
    first.traffic.live_sessions = lambda: [{'ID': 57, 'State': 'connected', 'Username': 'bob'}]
    first.agent.synchronize()
    assert not hook(second.traffic, 66, name='bob')
    assert hook(second.traffic, 67)
    assert not hook(local, 68)
    first.traffic.live_sessions = lambda: []
    first.agent.synchronize()
    assert hook(local, 69, name='bob')


@pytest.mark.parametrize('row', [None, {}, {'sessions': -1}, {'sessions': True}, {'sessions': 1025}])
def test_invalid_usage_count_cannot_release_an_occupied_slot(gated, row):
    h, local, (first, second), _ = gated
    assert hook(first.traffic, 55)
    registry = h.load_nodes()
    registry['admission']['slots'][first.id]['alice']['55']['at'] -= 120
    h.save_nodes(registry)
    ticket = panel(h, 'sync_node', key=first.key)['usage_ticket']
    report = {'usage_ticket': ticket, 'sample_time': 1, 'sampled_at': int(time.time()),
              'available': True, 'session_control': True, 'users': {'alice': row}}
    assert panel(h, 'node_usage', key=first.key, usage=report)['received']
    assert not hook(local, 66)


def test_partial_local_worker_never_seeds_or_frees_that_account(gated):
    h, local, (first, second), _ = gated
    assert hook(local, 55)
    assert hook(local, 56, name='bob')
    registry = h.load_nodes()
    slots = registry['admission']['slots']['local']
    slots['alice']['55']['at'] -= 120
    slots['bob']['56']['at'] -= 120
    h.save_nodes(registry)
    h.runpy = SimpleNamespace(run_path=lambda _: {'live_sessions': lambda: [
        {'Username': 'bob', 'ID': 0, 'State': 'connected'}]})
    empty = {}
    h.reconcile_local_admissions(empty, bootstrap=True)
    assert not empty
    h.enforce_shared_limits()
    assert not hook(first.traffic, 62, name='bob')
    assert hook(second.traffic, 63)
